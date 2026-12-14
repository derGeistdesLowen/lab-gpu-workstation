# Lab GPU Workstation Setup（类 AutoDL 实验室单卡/多卡远程算力平台）

一套开箱即用的 **Windows 11 + WSL2 + Docker Desktop + Tailscale** 实验室 GPU 工作站共享方案，兼顾**宿主机高强度自用与隐私隔离**、**公网零配置内网穿透**、**原生 ext4 硬配额高速盘**以及**全自动图形化监控管理端**。

---

## 核心特性

- **类 AutoDL 独立容器体验**：基于 PyTorch 2.7 + CUDA 12.8 标准化镜像（兼容 RTX 50 系 Blackwell 及 40/30 系显卡），内置 OpenSSH、JupyterLab、清华镜像源与非交互式 `PATH` 修复，支持终端 SSH 与 VS Code Remote-SSH 直连。
- **零云服务器公网访问**：基于 Tailscale（WireGuard Mesh）打洞直连，无公网 IP / 多层校园网路由后均可远程访问；Windows 防火墙 + WSL2 Hyper-V 防火墙严格收口至 `100.64.0.0/10`。
- **原生 ext4 硬配额高速存储**：为每位成员在 WSL2 内部创建稀疏 ext4 虚拟盘（默认 **200 GB 硬上限**），满速 NVMe 读写（规避跨 Windows NTFS 的 9P I/O 折损），`df -h /workspace` 直观可见余量，写满自动拦截、零沟通成本。
- **宿主机隐私与资源硬隔离**：容器内完全不可见宿主机个人盘符与私密目录；附带 `harden-private.ps1` 加固本机 NTFS 权限；`.wslconfig` 锁定 WSL2 内存与 CPU 上限，保障宿主机日常办公与管理服务永不卡死。
- **全自动图形化管理端 & 同学只读状态页**（零第三方 Python 依赖，开机静默自启）：
  - **本地管理端（仅 `127.0.0.1:8080` 可访问）**：实时监控 GPU 显存/算力/温度/功耗、宿主机 RAM/CPU/硬盘、全自动识别正在使用 GPU 的容器并整行高亮置顶、一键开关 **Node Drain（宿主机优先独占，对外礼貌提示“服务暂不可用，请联系主机管理员”）**、图形化一键开号/启停/暂停/删号。
  - **同学只读状态页（Tailscale 内网 `:8080/status`）** + **SSH 登录自动状态看板（MOTD）**：实时透明展示余量与占用人，远程调用任何管理 API 返回 `403 Forbidden`。

---

## 文档导航

- **[给AI-Agent的一键部署提示词.md](./给AI-Agent的一键部署提示词.md)**：克隆本仓库后直接喂给你的 AI Agent，按本机硬件自动完成部署（最推荐）。
- **[README-部署与复刻指南.md](./README-部署与复刻指南.md)**：完整的手动部署与日常运维命令手册。
- **[组内同学远程使用手册.md](./组内同学远程使用手册.md)**：直接转发给组内使用算力的同学（含 Tailscale 接入、状态页查看、VS Code Remote-SSH 与规范）。

---

## 目录结构

```text
.
├── Dockerfile                   # 类 AutoDL 计算镜像 (PyTorch 2.7 + CUDA 12.8 + SSH + JupyterLab)
├── entrypoint.sh                # 容器启动脚本（动态注入密码/公钥并拉起 sshd）
├── lab-motd.sh                  # 交互式 SSH 登录实时状态看板脚本
├── add-user.ps1                 # 一键开通成员容器（自动创建 200GB 原生 ext4 硬配额盘）
├── remove-user.ps1              # 删除容器（默认保留数据盘，加 -DeleteData 同步删除）
├── mount-quotas.ps1             # 幂等挂载全部硬配额盘（开机自动执行）
├── list-users.ps1               # 命令行快速查看容器与 GPU 状态
├── setup-firewall-and-power.ps1 # 防火墙白名单、Hyper-V 防火墙、端口转发、电源防休眠与开机自启
├── harden-private.ps1           # 宿主机私人目录 NTFS 权限加固脚本
└── dashboard/
    ├── server.py                # 零依赖 Python 后台采集与管理/只读双端 Web 服务
    ├── admin.html               # 本机管理员控制台 (127.0.0.1:8080)
    ├── status.html              # 组内只读实时状态页 (<Tailscale_IP>:8080/status)
    └── start-dashboard.ps1      # 后台静默启动脚本
```
