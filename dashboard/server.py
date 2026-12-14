#!/usr/bin/env python3
"""
Lab Workstation Management Dashboard & Read-Only Status Server
- Zero third-party Python dependencies (pure Python 3 stdlib)
- Admin UI & control endpoints restricted strictly to localhost (127.0.0.1 / ::1)
- Read-only /status, /api/status, /api/motd exposed to Tailscale peers & containers
"""

import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
SETUP_DIR = BASE_DIR.parent
STATE_FILE = BASE_DIR / "state.json"
HOST = "0.0.0.0"
PORT = int(os.environ.get("LAB_DASHBOARD_PORT", "8080"))
POLL_INTERVAL = 3.0
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ---------- Windows System Metrics via kernel32 ----------

class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]


_prev_cpu_times = None


def _ft_to_int(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def get_host_cpu_percent():
    global _prev_cpu_times
    if os.name != "nt":
        return 0.0
    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return 0.0
    cur = (_ft_to_int(idle), _ft_to_int(kernel), _ft_to_int(user))
    if _prev_cpu_times is None:
        _prev_cpu_times = cur
        return 0.0
    d_idle = cur[0] - _prev_cpu_times[0]
    d_kernel = cur[1] - _prev_cpu_times[1]
    d_user = cur[2] - _prev_cpu_times[2]
    _prev_cpu_times = cur
    total = d_kernel + d_user
    if total <= 0:
        return 0.0
    busy = total - d_idle
    return round(max(0.0, min(100.0, (busy / total) * 100.0)), 1)


def get_host_memory():
    if os.name != "nt":
        return {"total_gb": 0, "used_gb": 0, "free_gb": 0, "percent": 0}
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    total_gb = round(m.ullTotalPhys / (1024**3), 2)
    free_gb = round(m.ullAvailPhys / (1024**3), 2)
    used_gb = round(total_gb - free_gb, 2)
    pct = round((used_gb / total_gb) * 100, 1) if total_gb > 0 else 0.0
    return {
        "total_gb": total_gb,
        "used_gb": used_gb,
        "free_gb": free_gb,
        "percent": pct,
    }


def get_host_disk():
    usage = shutil.disk_usage("C:\\" if os.name == "nt" else "/")
    total_gb = round(usage.total / (1024**3), 1)
    used_gb = round(usage.used / (1024**3), 1)
    free_gb = round(usage.free / (1024**3), 1)
    pct = round((used_gb / total_gb) * 100, 1) if total_gb > 0 else 0.0
    return {
        "mount": "C:\\",
        "total_gb": total_gb,
        "used_gb": used_gb,
        "free_gb": free_gb,
        "percent": pct,
    }


# ---------- Subprocess Helper ----------

def run_cmd(args, timeout=8):
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except Exception as e:
        return -1, "", str(e)


# ---------- State Persistence (Host Drain Mode) ----------

state_lock = threading.Lock()


def load_state():
    default = {
        "host_drain": False,
        "drain_note": "",
        "drain_updated_at": "",
        "workstation_name": socket.gethostname(),
    }
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            default.update(data)
        except Exception:
            pass
    return default


def save_state(st):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


app_state = load_state()


# ---------- Telemetry Collector ----------

snapshot_lock = threading.Lock()
latest_snapshot = {
    "ready": False,
    "updated_at": "",
    "workstation_name": app_state["workstation_name"],
    "tailscale_ip": "",
    "overall_status": "LOADING",
    "overall_label": "初始化采集状态中...",
    "overall_detail": "",
    "host_drain": app_state["host_drain"],
    "drain_note": app_state["drain_note"],
    "gpu": {},
    "host": {},
    "containers": [],
    "docker_ok": False,
}


def get_tailscale_ip():
    rc, out, _ = run_cmd(["tailscale", "ip", "-4"], timeout=4)
    if rc == 0 and out:
        return out.splitlines()[0].strip()
    return ""


def get_gpu_info():
    rc, out, _ = run_cmd(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw",
            "--format=csv,noheader,nounits",
        ],
        timeout=5,
    )
    if rc != 0 or not out:
        return {"available": False, "error": "nvidia-smi unavailable"}

    parts = [p.strip() for p in out.splitlines()[0].split(",")]
    try:
        name = parts[0]
        mem_used = float(parts[1])
        mem_total = float(parts[2])
        util = float(parts[3])
        temp = float(parts[4])
        power = parts[5] if len(parts) > 5 else "N/A"
    except Exception:
        return {"available": False, "error": f"parse error: {out}"}

    mem_free = max(0.0, mem_total - mem_used)
    return {
        "available": True,
        "name": name,
        "memory_used_mb": round(mem_used),
        "memory_total_mb": round(mem_total),
        "memory_free_mb": round(mem_free),
        "memory_used_gb": round(mem_used / 1024.0, 2),
        "memory_total_gb": round(mem_total / 1024.0, 2),
        "memory_free_gb": round(mem_free / 1024.0, 2),
        "memory_percent": round((mem_used / mem_total) * 100, 1) if mem_total > 0 else 0.0,
        "utilization_percent": round(util, 1),
        "temperature_c": round(temp, 1),
        "power_w": power,
    }


def _parse_ports(ports_str):
    ssh_port = None
    jupyter_port = None
    m_ssh = re.search(r":(\d+)->22/tcp", ports_str or "")
    if m_ssh:
        ssh_port = int(m_ssh.group(1))
    m_jup = re.search(r":(\d+)->8888/tcp", ports_str or "")
    if m_jup:
        jupyter_port = int(m_jup.group(1))
    return ssh_port, jupyter_port


def _inspect_running_container(cname):
    info = {
        "ssh_sessions": 0,
        "gpu_processes": [],
        "disk_used_gb": None,
        "disk_total_gb": None,
        "disk_avail_gb": None,
        "disk_percent": None,
    }
    # Combined single docker exec for speed and low overhead
    probe_cmd = (
        "echo '---SSH---'; "
        "ps -eo args 2>/dev/null | grep -E 'sshd: root(@| \\[priv\\])' | grep -v grep | wc -l; "
        "echo '---GPU---'; "
        "nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader 2>/dev/null || true; "
        "echo '---DISK---'; "
        "df -BG --output=size,used,avail,pcent /workspace 2>/dev/null | tail -n 1"
    )
    rc, out, _ = run_cmd(["docker", "exec", cname, "sh", "-c", probe_cmd], timeout=6)
    if rc != 0:
        return info

    section = None
    for line in out.splitlines():
        line = line.strip()
        if line in ("---SSH---", "---GPU---", "---DISK---"):
            section = line
            continue
        if not line:
            continue
        if section == "---SSH---":
            try:
                info["ssh_sessions"] = int(line)
            except ValueError:
                pass
        elif section == "---GPU---":
            if "No running processes" in line or "not found" in line.lower():
                continue
            parts = [p.strip() for p in line.split(",", 1)]
            if len(parts) == 2 and parts[0].isdigit():
                proc = os.path.basename(parts[1].replace("//", "/"))
                info["gpu_processes"].append({"pid": int(parts[0]), "process": proc})
        elif section == "---DISK---":
            cols = line.split()
            if len(cols) >= 4:
                try:
                    info["disk_total_gb"] = int(cols[0].rstrip("G"))
                    info["disk_used_gb"] = int(cols[1].rstrip("G"))
                    info["disk_avail_gb"] = int(cols[2].rstrip("G"))
                    info["disk_percent"] = int(cols[3].rstrip("%"))
                except ValueError:
                    pass
    return info


def get_containers_info():
    rc, out, _ = run_cmd(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            "name=^/lab-",
            "--format",
            "{{.Names}}\t{{.State}}\t{{.Status}}\t{{.Ports}}\t{{.Image}}",
        ],
        timeout=6,
    )
    if rc != 0:
        return False, []

    containers = []
    running_names = []
    for line in out.splitlines():
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) < 5:
            continue
        cname, cstate, cstatus, cports, cimage = cols[:5]
        ssh_port, jup_port = _parse_ports(cports)
        user = cname[4:] if cname.startswith("lab-") else cname
        c = {
            "name": cname,
            "user": user,
            "state": cstate,
            "status_text": cstatus,
            "image": cimage,
            "ssh_port": ssh_port,
            "jupyter_port": jup_port,
            "cpu_percent": "0%",
            "mem_usage": "0B / 0B",
            "mem_percent": "0%",
            "ssh_sessions": 0,
            "gpu_processes": [],
            "using_gpu": False,
            "disk_used_gb": None,
            "disk_total_gb": None,
            "disk_avail_gb": None,
            "disk_percent": None,
        }
        containers.append(c)
        if cstate == "running":
            running_names.append(cname)

    # Fetch docker stats for running containers
    if running_names:
        rc_s, out_s, _ = run_cmd(
            [
                "docker",
                "stats",
                "--no-stream",
                "--format",
                "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}",
            ]
            + running_names,
            timeout=8,
        )
        stats_map = {}
        if rc_s == 0:
            for line in out_s.splitlines():
                cols = line.split("\t")
                if len(cols) >= 4:
                    stats_map[cols[0]] = (cols[1], cols[2], cols[3])

        # Parallel probe SSH, GPU apps, and /workspace disk quota per running container
        with ThreadPoolExecutor(max_workers=min(8, len(running_names))) as ex:
            futures = {name: ex.submit(_inspect_running_container, name) for name in running_names}
            probes = {name: fut.result() for name, fut in futures.items()}

        for c in containers:
            if c["name"] in stats_map:
                c["cpu_percent"], c["mem_usage"], c["mem_percent"] = stats_map[c["name"]]
            if c["name"] in probes:
                p = probes[c["name"]]
                c.update(p)
                c["using_gpu"] = len(p["gpu_processes"]) > 0

    containers.sort(key=lambda x: (x["ssh_port"] or 9999, x["name"]))
    return True, containers


def compute_overall_status(host_drain, drain_note, gpu, containers):
    gpu_users = [c["user"] for c in containers if c["using_gpu"]]
    ssh_users = [c["user"] for c in containers if c["ssh_sessions"] > 0]

    if host_drain:
        detail = drain_note or "服务暂不可用，请联系主机管理员"
        return "HOST_DRAIN", "服务暂不可用", detail

    if gpu_users:
        who = ", ".join(gpu_users)
        return "CONTAINER_GPU", f"GPU 计算中 ({who})", f"检测到容器 {who} 正在运行 GPU 计算进程"

    # Detect heavy Windows host GPU load when no container is running GPU compute
    if gpu.get("available"):
        if gpu.get("utilization_percent", 0) >= 25 or gpu.get("memory_used_mb", 0) >= 3500:
            return (
                "HOST_BUSY",
                "服务暂不可用",
                f"当前 GPU 负载较高（已用 {gpu['memory_used_gb']} GB / {gpu['utilization_percent']}%），请联系主机管理员",
            )

    if ssh_users:
        who = ", ".join(ssh_users)
        return "SSH_ONLY", f"GPU 空闲 ({who} SSH 在线)", f"{who} 正在容器内写代码/传数据，当前未占用 GPU"

    return "FREE", "GPU 完全空闲", "当前无人运行 GPU 任务，可直接使用"


def poll_loop():
    ts_ip = ""
    ts_check_counter = 0
    while True:
        try:
            if not ts_ip or ts_check_counter % 20 == 0:
                ts_ip = get_tailscale_ip() or ts_ip
            ts_check_counter += 1

            gpu = get_gpu_info()
            host = {
                "cpu_percent": get_host_cpu_percent(),
                "memory": get_host_memory(),
                "disk": get_host_disk(),
            }
            docker_ok, containers = get_containers_info()

            with state_lock:
                host_drain = app_state["host_drain"]
                drain_note = app_state["drain_note"]
                ws_name = app_state["workstation_name"]

            status_code, status_label, status_detail = compute_overall_status(
                host_drain, drain_note, gpu, containers
            )

            snap = {
                "ready": True,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "workstation_name": ws_name,
                "tailscale_ip": ts_ip,
                "overall_status": status_code,
                "overall_label": status_label,
                "overall_detail": status_detail,
                "host_drain": host_drain,
                "drain_note": drain_note,
                "gpu": gpu,
                "host": host,
                "containers": containers,
                "docker_ok": docker_ok,
            }
            with snapshot_lock:
                latest_snapshot.clear()
                latest_snapshot.update(snap)
        except Exception:
            pass
        time.sleep(POLL_INTERVAL)


def startup_mount_quotas():
    """On boot, wait briefly for Docker Desktop then ensure all hard-quota ext4 disks are mounted."""
    mount_script = SETUP_DIR / "mount-quotas.ps1"
    if not mount_script.exists():
        return
    for _ in range(30):
        rc, _, _ = run_cmd(["docker", "info"], timeout=5)
        if rc == 0:
            run_cmd(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(mount_script)],
                timeout=60,
            )
            return
        time.sleep(3)


def format_motd(snap):
    st = snap.get("overall_status", "UNKNOWN")
    label = snap.get("overall_label", "")
    detail = snap.get("overall_detail", "")
    gpu = snap.get("gpu", {})
    mem = snap.get("host", {}).get("memory", {})
    ts_ip = snap.get("tailscale_ip") or "<Tailscale_IP>"

    # ANSI colors
    RED = "\033[1;31m"
    YELLOW = "\033[1;33m"
    GREEN = "\033[1;32m"
    CYAN = "\033[1;36m"
    RESET = "\033[0m"

    tag = st
    color = GREEN
    if st in ("HOST_DRAIN", "HOST_BUSY"):
        color = RED
        tag = "UNAVAILABLE"
    elif st == "CONTAINER_GPU":
        color = YELLOW
        tag = "BUSY"
    elif st == "SSH_ONLY":
        color = CYAN
        tag = "FREE"

    lines = [
        f"  Workstation : {snap.get('workstation_name', 'Lab-Workstation')} ({gpu.get('name', 'GPU')})",
        f"  Status      : {color}[{tag}] {label}{RESET}",
    ]
    if detail:
        lines.append(f"  Notice      : {detail}")
    if gpu.get("available"):
        lines.append(
            f"  GPU VRAM    : {gpu['memory_used_gb']} / {gpu['memory_total_gb']} GB "
            f"(Free: {gpu['memory_free_gb']} GB) | Util: {gpu['utilization_percent']}% | Temp: {gpu['temperature_c']}C"
        )
    if mem:
        lines.append(
            f"  Host RAM    : {mem['used_gb']} / {mem['total_gb']} GB "
            f"(Free: {mem['free_gb']} GB)"
        )

    active = []
    for c in snap.get("containers", []):
        tags = []
        if c["using_gpu"]:
            tags.append("GPU")
        if c["ssh_sessions"] > 0:
            tags.append(f"{c['ssh_sessions']} SSH")
        if tags:
            active.append(f"{c['user']}({'+'.join(tags)})")
    lines.append(f"  Active Now  : {', '.join(active) if active else 'None'}")
    lines.append(f"  Status Page : http://{ts_ip}:{PORT}/status")
    return "\n".join(lines)


# ---------- HTTP Request Handler ----------

class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Quiet console logging
        pass

    def _is_local_admin(self):
        return self.client_address[0] in ("127.0.0.1", "::1")

    def _send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, code, text):
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type="text/html; charset=utf-8"):
        if not path.exists():
            self._send_text(404, "Not Found")
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw)

    def do_GET(self):
        path = urlparse(self.path).path

        if path in ("/", "/admin"):
            if self._is_local_admin():
                self._send_file(BASE_DIR / "admin.html")
            else:
                self.send_response(302)
                self.send_header("Location", "/status")
                self.end_headers()
            return

        if path == "/status":
            self._send_file(BASE_DIR / "status.html")
            return

        if path == "/api/status":
            with snapshot_lock:
                snap = dict(latest_snapshot)
            # For non-local callers, omit any internal-only details if desired (currently all fields are safe)
            snap["is_admin"] = self._is_local_admin()
            self._send_json(200, snap)
            return

        if path == "/api/motd":
            with snapshot_lock:
                snap = dict(latest_snapshot)
            self._send_text(200, format_motd(snap))
            return

        self._send_text(404, "Not Found")

    def do_POST(self):
        path = urlparse(self.path).path
        if not path.startswith("/api/admin/"):
            self._send_json(404, {"ok": False, "error": "Not Found"})
            return

        if not self._is_local_admin():
            self._send_json(403, {"ok": False, "error": "Admin API is restricted to localhost (127.0.0.1)"})
            return

        try:
            body = self._read_json_body()
        except Exception as e:
            self._send_json(400, {"ok": False, "error": f"Invalid JSON: {e}"})
            return

        if path == "/api/admin/drain":
            enabled = bool(body.get("enabled", False))
            note = str(body.get("note", "")).strip()
            with state_lock:
                app_state["host_drain"] = enabled
                app_state["drain_note"] = note
                app_state["drain_updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                save_state(app_state)
            with snapshot_lock:
                latest_snapshot["host_drain"] = enabled
                latest_snapshot["drain_note"] = note
            self._send_json(200, {"ok": True, "host_drain": enabled, "drain_note": note})
            return

        if path == "/api/admin/container":
            name = str(body.get("name", "")).strip()
            action = str(body.get("action", "")).strip()
            if not re.match(r"^lab-[a-z0-9_-]+$", name):
                self._send_json(400, {"ok": False, "error": "Invalid container name"})
                return
            if action not in ("start", "stop", "pause", "unpause", "restart"):
                self._send_json(400, {"ok": False, "error": "Invalid action"})
                return
            rc, out, err = run_cmd(["docker", action, name], timeout=30)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "output": out, "error": err})
            return

        if path == "/api/admin/batch":
            action = str(body.get("action", "")).strip()
            if action not in ("stop", "pause", "unpause", "start"):
                self._send_json(400, {"ok": False, "error": "Invalid batch action"})
                return
            with snapshot_lock:
                cnames = [c["name"] for c in latest_snapshot.get("containers", [])]
            results = {}
            for cn in cnames:
                rc, out, err = run_cmd(["docker", action, cn], timeout=25)
                results[cn] = {"ok": rc == 0, "error": err}
            self._send_json(200, {"ok": True, "results": results})
            return

        if path == "/api/admin/create-user":
            name = str(body.get("name", "")).strip().lower()
            ssh_port = int(body.get("ssh_port", 0))
            disk_gb = int(body.get("disk_gb", 200))
            memory = str(body.get("memory", "16g")).strip()
            cpus = str(body.get("cpus", "8")).strip()
            password = str(body.get("password", "")).strip()

            if not re.match(r"^[a-z0-9_-]+$", name):
                self._send_json(400, {"ok": False, "error": "用户名只能包含小写字母、数字、下划线或短横线"})
                return
            if not (2201 <= ssh_port <= 2220):
                self._send_json(400, {"ok": False, "error": "SSH 端口必须在 2201-2220 之间"})
                return
            if not (10 <= disk_gb <= 1000):
                self._send_json(400, {"ok": False, "error": "磁盘配额必须在 10-1000 GB 之间"})
                return

            cmd = [
                "powershell",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(SETUP_DIR / "add-user.ps1"),
                "-Name",
                name,
                "-SshPort",
                str(ssh_port),
                "-DiskQuotaGB",
                str(disk_gb),
                "-Memory",
                memory,
                "-Cpus",
                cpus,
            ]
            if password:
                cmd += ["-Password", password]

            rc, out, err = run_cmd(cmd, timeout=90)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "output": out, "error": err})
            return

        if path == "/api/admin/remove-user":
            name = str(body.get("name", "")).strip().lower()
            delete_data = bool(body.get("delete_data", False))
            if not re.match(r"^[a-z0-9_-]+$", name):
                self._send_json(400, {"ok": False, "error": "Invalid user name"})
                return
            cmd = [
                "powershell",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(SETUP_DIR / "remove-user.ps1"),
                "-Name",
                name,
            ]
            if delete_data:
                cmd.append("-DeleteData")
            rc, out, err = run_cmd(cmd, timeout=60)
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "output": out, "error": err})
            return

        if path == "/api/admin/mount-quotas":
            rc, out, err = run_cmd(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(SETUP_DIR / "mount-quotas.ps1")],
                timeout=60,
            )
            self._send_json(200 if rc == 0 else 500, {"ok": rc == 0, "output": out, "error": err})
            return

        self._send_json(404, {"ok": False, "error": "Unknown admin endpoint"})


def main():
    threading.Thread(target=startup_mount_quotas, daemon=True).start()
    threading.Thread(target=poll_loop, daemon=True).start()

    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    print(f"Lab Workstation Dashboard running on http://127.0.0.1:{PORT} (Admin) and /status (Tailscale)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
