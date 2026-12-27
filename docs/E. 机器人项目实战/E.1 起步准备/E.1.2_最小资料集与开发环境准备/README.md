# E.1.2 最小资料集与开发环境准备

> 阶段 0 · 动作 2 | 目标：只抓 5 样核心资料，在 PC 端配好串口工具与 Ubuntu 交叉编译环境

## <span class="blue"> 本节导读

正点原子官方资料总计超过 3700 页 PDF 与数百讲视频。本节按“最小资料集”原则做减法，只下载当前阶段真正用得上的文件，并完成 Windows 端串口工具与 Ubuntu（虚拟机或 WSL2）交叉编译环境的准备。

本节已在两台真实机器上完整实测跑通：**环境 A（VMware Workstation Pro 17.6.1）** 与 **环境 B（VMware Workstation Pro 17.6.4）**。正文拓展为三个图文子页：

- **实操安装与验证**：[E.1.2.1 虚拟机安装与交叉编译实测](E.1.2.1_虚拟机安装与交叉编译实测.md)。从 F 盘分卷解压、新建虚拟机、Systemback 分区安装到交叉编译出 ARM 可执行文件，每一步配本机自截图与真实命令输出。
- **踩坑实录与排障方法**：[E.1.2.2 部署踩坑实录与排障方法](E.1.2.2_部署踩坑实录与排障方法.md)。记录环境 A 上 GRUB 菜单误触编辑、Hyper-V 下黑屏慢启动误判、受限有线网络桥接受阻、远程自动化控制被拦截等 10 类真实问题的排查过程与解法。<BR>
- **双机完整记录与对照**：[E.1.2.3 环境 A 与环境 B 双机部署完整记录](E.1.2.3_环境A与环境B双机部署完整记录.md)。并排给出环境 A 与环境 B 的快照对照，完整记录环境 B 从网盘下载、VMware 17.6.4 安装、87 分钟 Systemback 安装到模拟器驱动冲突导致 VMnet 丢失与恢复的全程实拍与验收。

---

## <span class="blue"> 下载“最小资料集” [B]

- **官方资料下载中心**：<https://openedv.com/docs/boards/arm-linux/zdyz-i.mx6ull.html>
- **在线视频平台（按需跳看，不要通刷）**：原子哥（<https://www.yuanzige.com>）或 B 站搜索“正点原子 Linux 阿尔法”

只从官方网盘（**A 盘-基础资料** / **F 盘-虚拟机系统镜像文件**）按相对路径抓出以下核心文件（不绑定本机盘符）：

### 阶段 0 立刻要用的文件

| 分类 | 相对路径（以 A 盘 / F 盘根目录为准） | 用途与使用方式 | 状态 |
|---|---|---|---|
| **上手手册** | `A盘 / 10、用户手册 / 01【正点原子】I.MX6U用户快速体验V2.8.pdf` | **第一本看**：查拨码开关、接口位置、默认登录方式 | [x] 已就位 |
| **网络手册** | `A盘 / 10、用户手册 / 03【正点原子】I.MX6U网络环境TFTP&NFS搭建手册V1.3.2.pdf` | **第二本看**：打通网线与 NFS 挂载 | [x] 已就位 |
| **虚拟机手册** | `A盘 / 10、用户手册 / 04【正点原子】I.MX6U虚拟机使用参考手册V1.3.pdf` | 配合 F 盘镜像使用，重点读第 1 章安装步骤（约第 8～23 页） | [x] 已就位 |
| **排错手册** | `A盘 / 10、用户手册 / 02【正点原子】I.MX6U常见问题汇总V1.3.pdf` | 串口无输出、网络不通时优先查这本 | [x] 已就位 |
| **现成虚拟机镜像** | `F盘 / 【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件.zip` | **注意：不是现成 `.vmx`**，而是分卷压缩的 Systemback 定制 Ubuntu 16.04 安装 ISO，需新建虚拟机安装 | [x] 已就位 |
| **串口与终端** | `A盘 / 03、软件 / CH340驱动(USB串口驱动)_XP_WIN7共用/`<BR>`A盘 / 03、软件 / MobaXterm_Installer_v12.3.zip`（或官网最新版）<BR>`A盘 / 03、软件 / VMware-workstation-full-17.0.0-20800274.exe` | Windows 端串口驱动、串口/SSH 终端与虚拟机软件（若电脑已装更高版本 VMware 如 17.6.x 可直接用） | [x] 已就位 |
| **交叉编译器** | `A盘 / 05、开发工具 / 01、交叉编译器 /`<BR>1. `fsl-imx-x11-glibc-x86_64-meta-toolchain-qt5-cortexa7hf-neon-toolchain-4.1.15-2.1.0_20241230.sh`<BR>2. `gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf.tar.xz` | **1** 用于直接编译出厂系统 C/C++/Qt 应用（不易报动态库版本冲突）；<BR>**2** 用于后续编译 U-Boot / 内核 / 驱动模块。<BR>*(忽略 `i686` 32 位版本)* | [x] 已就位 |

### 留作后续字典与救砖备用（阶段 0 无需打开）

| 分类 | 相对路径（以 A 盘根目录为准） | 什么时候用 |
|---|---|---|
| **原理图** | `02、开发板原理图 / IMX6ULL_ALPHA_V2.8(底板原理图).pdf`（按实际底板丝印版本留一份）<BR>`02、开发板原理图 / IMX6ULL_CORE_V2.0(核心板原理图).pdf` | 阶段 1 接机械臂串口/CAN 时查排针与 3.3V/5V 电平 |
| **三本大部头** | `09、文档教程(非常重要) /`<BR>· `【正点原子】I.MX6U嵌入式Linux C应用编程指南V1.6.pdf`<BR>· `【正点原子】I.MX6U嵌入式Linux驱动开发指南V2.0.1.pdf`<BR>· `【正点原子】I.MX6U嵌入式Qt开发指南V1.2.pdf` | **当字典按需查**：阶段 1 查串口与驱动，阶段 2 查 Qt 示教界面，阶段 4 查内核编译 |
| **源码与救砖** | `01、例程源码 / 03、正点原子Uboot和Linux出厂源码/`<BR>`05、开发工具 / 04、正点原子MFG_TOOL出厂固件烧录工具/`<BR>`08、系统镜像 / 01、出厂系统镜像/` | 后续改内核/打实时补丁，或系统玩崩时刷回出厂固件 |

> 💡 **明确跳过，不浪费精力**：`01、例程源码/01、裸机例程/`、`03、软件/` 里的老旧软件（Source Insight / Eclipse / SecureCRT / Ubuntu 16.04 ISO）、以及 `10、用户手册/` 里的 Qt/OpenCV/Debian 移植手册，本纯 Linux 机器人路线现阶段全部跳过。

---

## <span class="blue"> PC 端工具与 Ubuntu 环境准备 [B→I]

### 1. Windows 端必备软件

- [x] **CH340 串口驱动**：从正点原子资料盘获取并安装，确保插上 `USB_TTL` 后能识别出 COM 口（本机已插入 CH340 串口设备并被 Windows 正常枚举）。
- [x] **串口终端软件**：安装 MobaXterm（推荐，同时集成串口 + SSH + SFTP）或 Xshell / PuTTY（本机已安装并运行 MobaXterm）。

### 2. Ubuntu 宿主机与交叉编译器

两种路线二选一（以最省时间为准）：

- **路线 A（推荐新手）**：在 VMware 中新建虚拟机安装正点原子 **F 盘**的 `ubuntu16_imx6ull.iso` 定制系统（完整图文实操见 [E.1.2.1](E.1.2.1_虚拟机安装与交叉编译实测.md)）。<BR>
  安装核心四要素：选中第 2 项 `Boot system installer` 启动安装器（**按 ↓ + Enter，不要按 Tab**）；登录用户名设全小写 **`alientek`**；分区设 `/`（`ext4`）且**勾选 `Transfer user configuration and data files`**；GRUB 装到 `/dev/sda` 并点绿色箭头应用。装完断开 ISO 光驱再从硬盘启动。
- **路线 B（已有 Linux/WSL2 习惯）**：在现有 64 位 Ubuntu 中安装 `fsl-imx-...-toolchain-4.1.15-2.1.0_20241230.sh`（跑出厂系统应用推荐）或解压 `gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf.tar.xz` 并将 `bin/` 加入 `~/.bashrc` 的 `PATH`。

> ⚠️ 受限有线网络下 VMware“桥接模式”常因无 DHCP 或交换机 MAC 绑定导致拿不到 IP。<BR>
> 若桥接失败，先用 **NAT 模式**完成系统安装与本地交叉编译；后续与开发板直连跑 NFS/TFTP 时再按 [E.1.4](../E.1.4_网口连通与NFS_TFTP调试环境.md) 配置专用网段静态 IP。宿主机开启 Hyper-V/HVCI 内核隔离时，VMware 会运行在兼容模式（ULM），图形登录界面首次初始化较慢，不要误判为死机。

### 3. 验证交叉编译器就绪

在 Ubuntu 终端执行：

```bash
arm-linux-gnueabihf-gcc -v
```

本机实测关键输出（路径已生效，`Target` 与版本号符合预期）：

```text
Target: arm-linux-gnueabihf
Thread model: posix
gcc version 4.9.4 (Linaro GCC 4.9-2017.01)
```

预期判据：包含 `Target: arm-linux-gnueabihf` 与版本号即工具链路径生效。若报 `command not found`，检查 `PATH` 配置与 32 位兼容库；详见本书 [2.4 节 环境配置与验证](../../../01-系统启动与运行/第2章 交叉编译与工具链/2.4.1_工具链安装与环境配置.md)。

---

## <span class="blue"> 环境快照：环境 A 与环境 B [B]

两台机器均已逐项实测确认（含交叉编译出 ARM ELF 可执行文件与 NFS/TFTP 服务检查）。完整的分步截图、网络恢复过程与差异分析见 [E.1.2.3](E.1.2.3_环境A与环境B双机部署完整记录.md)。

| 快照项 | 环境 A | 环境 B |
|---|---|---|
| VMware 版本与模式 | Workstation Pro 17.6.1 build-24319023，`Monitor Mode: ULM` | Workstation Pro 17.6.4 build-24832109，`Monitor Mode: ULM` |
| 宿主机硬件 | 20 逻辑核 / 31.7 GB 内存，NVMe SSD | i9-13900H（20 逻辑核）/ 16 GB 内存，Win11 build 26300 |
| 虚拟机配置与目录 | 4 vCPU / 8 GB / 120 GB 精简 SATA 盘（`/dev/sda1`），BIOS，3D 关；`E:\VM\alientek\` | 同左（`virtualHW.version="20"`，桥接 VMnet0 未安装） |
| 系统与登录凭据 | Ubuntu 16.04.7 LTS，`ubuntu16`；`alientek` / 密码 `0`（sudo 同密码），root 未设 | 同左（同一 F 盘 ISO 安装） |
| 网络与 SSH | NAT，网卡名 **`ens33`**，IP `192.168.31.132`（VMnet8 网段 `192.168.31.0/24`），`ssh` 开机自启 | NAT，网卡名 **`enp0s18`**，IP `192.168.139.128`（VMnet8 网段 `192.168.139.0/24`），`ssh` 开机自启 |
| 交叉编译器 | Linaro `arm-linux-gnueabihf-gcc` 4.9.4（BuildID `890fa405...`）；出厂 `arm-poky-linux-gnueabi-gcc` 5.3.0（需 `source` 环境脚本） | 同左（BuildID 同为 `890fa405...`；非登录 shell 需 `bash -lc` 或绝对路径调 Linaro） |
| 预装服务与工具 | TFTP（`~/linux/tftp`）与 NFS（`~/linux/nfs`）均 `active`；Qt Creator 位于 `/opt/Qt5.12.9/Tools/QtCreator/bin/qtcreator.sh` | 同左（均已实测 `active`） |
| 工作目录约定 | `/home/alientek/robot_work`（已创建） | `/home/alientek/robot_work`（已创建，含已验证的 `hello_arm.c` 与 `hello_arm`） |

> ⚠️ 两套环境的网络边界一致：NAT 下方便宿主机 SSH 与虚拟机上网，但开发板不在 NAT 网段里。<BR>
> 做 [E.1.4](../E.1.4_网口连通与NFS_TFTP调试环境.md) 开发板 TFTP/NFS 挂载时需另配面向板卡的链路；环境 B 因模拟器驱动冲突未启用桥接，优先评估 USB 有线网卡直通方案（见 E.1.2.3）。
