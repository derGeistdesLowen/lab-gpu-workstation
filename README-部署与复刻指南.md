# 实验室工作站“类 AutoDL”公网 SSH 计算平台部署与复刻指南

本目录包含完整的 **Windows 11 + WSL2 + Docker Desktop + Tailscale + 本地图形化管理端 + 200 GB 原生 ext4 硬配额盘** 自动化脚本，可快速在组内其他工作站（如师兄的工作站）上一键复刻。

*(提示：如果另一台工作站完全不需要当 Windows 日常办公机，也可直接装原生 Ubuntu + Docker + Tailscale，复用同一份 `Dockerfile` 与 `dashboard/server.py` 架构。)*

---

## 目录说明

- `Dockerfile` / `entrypoint.sh` / `lab-motd.sh`：类 AutoDL 计算镜像（PyTorch 2.7 + CUDA 12.8，适配 RTX 50 系显卡，内置 OpenSSH、JupyterLab、非交互式 PATH 修复、登录实时状态看板、清华镜像源）。
- `add-user.ps1`：一键开通同学容器，**自动在 WSL2 内部创建并挂载 200 GB 原生 ext4 稀疏硬配额盘**（高速 NVMe 读写、系统级硬上限、与宿主机 `C:\private` 100% 物理隔离）。
- `remove-user.ps1`：删除容器（默认保留 200 GB 数据盘，加 `-DeleteData` 同步清理）。
- `mount-quotas.ps1`：幂等检查并挂载所有已创建的硬配额 ext4 磁盘（重启开机由管理端自动执行）。
- `list-users.ps1`：命令行快速查看当前容器与 GPU 状态。
- `dashboard/`：零第三方依赖的 Python 本地管理端与对外只读状态页：
  - **本地管理端（仅 `http://127.0.0.1:8080` 可访问）**：实时监控 GPU 显存/算力/温度、宿主机 RAM/CPU/硬盘、自动识别哪个容器正在跑 GPU 及谁 SSH 在线、一键开启 **Node Drain（宿主机独占）**、一键启停/暂停/创建/删除容器。
  - **同学只读状态页（Tailscale 内网 `http://<Tailscale_IP>:8080/status`）**：仅展示可用性与当前占用人，无任何管理控制接口。
- `setup-firewall-and-power.ps1`：关闭 Windows 休眠 + 防火墙严格收口到 Tailscale 网段（`2201-2220`、`8801-8820`、`8080`）+ WSL2 Hyper-V 防火墙 + Tailscale 端口转发 + 注册管理端开机自启。
- `harden-private.ps1`：加固宿主机 `C:\private` 的 NTFS 权限（防本机其他标准用户查看）。
- `组内同学远程使用手册.md`：直接发给组内同学的一站式连接文档。

---

## 新机器复刻步骤（约 15 分钟）

### 1. 配置 `.wslconfig`（在 `C:\Users\<用户名>\.wslconfig`）
为宿主机日常使用留出保底内存与 CPU（以 32 GB 内存、18 线程机器为例，按实际硬件调整）：
```ini
[wsl2]
networkingMode=mirrored
memory=16GB
processors=12
swap=24GB
```

### 2. 安装基础软件（管理员 PowerShell）
```powershell
wsl --install -d Ubuntu --no-launch
winget install -e --id Docker.DockerDesktop --source winget
winget install -e --id Tailscale.Tailscale --source winget
winget install -e --id Python.Python.3.12 --source winget
```
> 安装完 WSL2 后需**重启一次电脑**。重启后打开 Docker Desktop 点跳过登录等待引擎就绪（勾选开机自启），打开 Tailscale 登录并在托盘 `Preferences` 勾选 **Run unattended**。

### 3. 配置电源、防火墙、端口转发与开机自启（管理员 PowerShell）
```powershell
powershell -ExecutionPolicy Bypass -File C:\Public\workstation-setup\setup-firewall-and-power.ps1
```
（如有私人目录 `C:\private`，同时运行 `harden-private.ps1`。）

### 4. 构建“类 AutoDL”计算镜像
```powershell
cd C:\Public\workstation-setup
docker build -t lab-autodl:latest .
```

### 5. 启动本地管理端并开号
```powershell
powershell -ExecutionPolicy Bypass -File C:\Public\workstation-setup\dashboard\start-dashboard.ps1
```
- 浏览器打开 **`http://127.0.0.1:8080`** 即可在图形化界面中一键创建同学容器、查看实时显存/SSH/磁盘占用、以及一键切换 **宿主机独占模式（Node Drain）**。
- 也可命令行开号：`.\add-user.ps1 -Name zhangsan -SshPort 2201 -DiskQuotaGB 200`

### 6. 分享给组内同学
1. 在 [Tailscale 控制台](https://login.tailscale.com/admin/machines) 对本机勾选 **Disable key expiry**（防 180 天过期掉线），并点击 **Share...** 把分享链接发给同学。
2. 把 `组内同学远程使用手册.md` 以及为该同学生成的 SSH 端口和密码发给对方即可。
