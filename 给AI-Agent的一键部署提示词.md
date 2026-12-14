# 给 AI Agent 的一键复刻部署提示词

把本仓库克隆到目标 Windows 11 工作站（推荐放在 `C:\Public\workstation-setup`）后，直接把下面这段提示词发给你的 AI 编程助手（如 Antigravity / Cursor / Claude Code / Codex），即可按目标机器的真实硬件自动完成全套部署：

---

```text
请阅读当前目录下的 `README.md` 和 `README-部署与复刻指南.md`，帮我在这台 Windows 工作站上完整部署这套“类 AutoDL 实验室 GPU 工作站共享平台”。

请按以下要求执行：
1. 先自动检测我这台电脑的硬件配置（CPU 线程数、总物理内存、GPU 型号与显存、可用硬盘空间、Windows 版本），以及 WSL2 / Docker Desktop / Tailscale / Python 3.12 的安装情况。
2. 根据本机内存和 CPU 核数，合理配置 `C:\Users\<我的用户名>\.wslconfig`（开启 `networkingMode=mirrored`，并为我日常使用 Windows 宿主机预留约 40%~50% 的内存保底，搭配足够的 Swap 防止容器 OOM 拖死宿主机）。
3. 如果尚未安装 WSL2 (Ubuntu)、Docker Desktop、Tailscale 或 Python 3.12，请通过 `wsl --install` 和 `winget` 帮我安装；如果需要重启电脑或登录 Tailscale / 跳过 Docker Desktop 登录，请分步清晰提示我操作。
4. 运行 `setup-firewall-and-power.ps1` 配置电源防休眠、Windows 防火墙（仅放行 Tailscale `100.64.0.0/10`）、WSL2 Hyper-V 防火墙、Tailscale 端口转发以及管理端开机自启任务。
   - 如果我也需要保护本机私人文件夹，请问我路径并用 `harden-private.ps1` 加固权限。
5. 根据本机显卡型号确认 `Dockerfile` 基础镜像兼容性（RTX 50 系需保留 CUDA 12.8+ / PyTorch 2.7+），构建 `lab-autodl:latest` 镜像。
6. 启动本地管理端（`http://127.0.0.1:8080`），创建一个测试容器 `lab-test`（端口 `2201`，默认 200GB 原生 ext4 硬配额盘），并帮我完成以下端到端验收：
   - 容器内 PyTorch CUDA 矩阵运算通过
   - 容器内 `df -h /workspace` 显示硬配额盘且完全看不到宿主机 C 盘私人目录
   - 交互式 SSH 登录自动显示状态看板（MOTD），非交互式 `python --version` 正常可用
   - Tailscale 只读状态页 `/status` 返回 200，且从 Tailscale IP 调用 `/api/admin/drain` 返回 403 Forbidden
   - 模拟 GPU 占用时管理端能自动识别出 `lab-test` 正在使用 GPU。
```

> **提示**：如果你的工作站**不需要**当 Windows 办公机、而是纯 Linux（Ubuntu Server）专用算力机，可以让 Agent 直接在原生 Ubuntu 上安装 Docker + NVIDIA Container Toolkit + Tailscale，并复用本仓库的 `Dockerfile`、`entrypoint.sh`、`lab-motd.sh` 和 `dashboard/`（无需 WSL2 和 Windows 端口转发）。
