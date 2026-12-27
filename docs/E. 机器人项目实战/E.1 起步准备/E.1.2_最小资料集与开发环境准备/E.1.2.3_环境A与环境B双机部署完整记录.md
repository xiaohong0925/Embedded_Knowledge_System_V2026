# E.1.2.3 环境 A 与环境 B 双机部署完整记录

> 阶段 0 · E.1.2 实操页 3 | 目标：完整记录环境 A 与环境 B 两套 i.MX6ULL 编译环境的部署差异、踩坑增量与实测证据，支撑两台主机随时切换开发

## <span class="blue"> 本节导读

前两个实操页分别解决了「怎么装」（[E.1.2.1](E.1.2.1_虚拟机安装与交叉编译实测.md)）和「首次部署踩过什么坑」（[E.1.2.2](E.1.2.2_部署踩坑实录与排障方法.md)）。在环境 A 部署完成后，又在第二台主机环境 B 上从零装了一遍同一套环境，两台机器均可独立承担编译与调试工作。

为避免后文把两台机器的参数混为一谈，本节给两台机器固定命名：

- **环境 A**：第一台开发主机（Windows，开启 Hyper-V/HVCI，外部受限有线网）。2026 年 12 月中旬首次完成部署，即 E.1.2.1 与 E.1.2.2 中的「本机」。
- **环境 B**：第二台开发主机（Windows 11 家庭中文版，外部无线网加常驻模拟器驱动）。2026-12-26 傍晚至 12-27 上午完成部署，资料来自百度网盘下载的官方 A 盘、F 盘资料与单独的 VMware 17.6.4 安装包。

两套环境最终在**同一个 ISO、同一套账号密码、同一个交叉编译产物 BuildID** 上达成了一致，但宿主机的网络驱动环境、VMware 小版本、虚拟网卡段和网卡接口名都不同。若只照搬环境 A 的命令，在环境 B 上会在「安装 VMware 卡住」「重启后网卡消失」「客户机拿不到 IP」「脚本里找不到交叉编译器」四个地方接连受阻。

本节证据边界集中说明一次：文中版本号、耗时、哈希与命令输出均取自两台机器的真实截图、部署留档日志与 2026-12-27 上午的在线 SSH 复测；除特别标注「未实测」的后续建议外，其余结论均已验证。

> 脱敏约定：宿主机名称、个人系统账号与外部物理网络的真实 IP 均已隐去；环境 A 外部有线网 IP 统一替换为 RFC 5737 文档保留示例段 `192.0.2.x`。<BR>
> 文中保留的 `192.168.31.x`、`192.168.139.x`、`192.168.190.x` 均为 VMware 在本机内部创建的 NAT/Host-only 私有虚拟网段地址，只在单机虚拟交换机内部有效，不对应外部真实物理网络。

本节覆盖：双环境参数总览对照、环境 A 差异锚点回顾、环境 B 从零部署与网络恢复完整时间线、两套环境交叉编译与工具链实测、换机后日常启动与排障速查。

---

## <span class="blue"> 环境 A 与环境 B 总览对照 [B]

先把两台机器最容易混淆的项放在一张表里。客户机内部环境（Ubuntu 版本、账号密码、两套交叉编译器、NFS/TFTP）完全同源，差异集中在宿主机侧。

| 对照项 | 环境 A | 环境 B |
|---|---|---|
| 宿主机硬件 | 20 逻辑核 / 31.7 GB 内存，NVMe SSD | 13th Gen Intel Core i9-13900H（14 核 20 线程）/ 16 GB 内存 |
| 操作系统 | Windows（开启 Hyper-V / HVCI 内核隔离） | Windows 11 家庭中文版 build 26300（VBS 运行中） |
| VMware 版本 | Workstation Pro **17.6.1** build-24319023 | Workstation Pro **17.6.4** build-24832109 |
| 虚拟化运行模式 | `Monitor Mode: ULM` | `Monitor Mode: ULM`（已启用 `HypervisorPlatform` 与 `VirtualMachinePlatform`） |
| VMware 安装目录 | 默认路径 | `C:\Program Files (x86)\VMware\VMware Workstation\` |
| 资料根目录 | 官方 A 盘 / F 盘资料目录 | `E:\BaiduNetdiskDownload\` |
| 虚拟机 `.vmx` 路径 | `E:\VM\alientek\alientek.vmx` | `E:\VM\alientek\alientek.vmx` |
| ISO 路径 | `E:\VM\iso\ubuntu16_imx6ull.iso` | `E:\VM\iso\ubuntu16_imx6ull.iso`（已设启动时不连接） |
| 虚拟机配置 | 4 vCPU / 8192 MB / 120 GB SATA 精简盘，BIOS，3D 关 | 4 vCPU / 8192 MB / 120 GB SATA 精简盘，BIOS，3D 关（`virtualHW.version="20"`） |
| 桥接 VMnet0 状态 | 未使用（外部受限网络策略限制） | **未安装**（跳过桥接以绕开模拟器内核驱动冲突） |
| 网络模式 | NAT（`ethernet0.connectionType = "nat"`） | NAT（`ethernet0.connectionType = "nat"`，`e1000`） |
| VMnet8 网段 / 网关 | `192.168.31.0/24` / 网关 `192.168.31.2` | `192.168.139.0/24` / 网关 `192.168.139.2`，宿主机端 `192.168.139.1` |
| Host-only VMnet1 | 默认 VMnet1 | `192.168.190.0/24`，宿主机端 `192.168.190.1` |
| 客户机网卡接口名 | **`ens33`** | **`enp0s18`**（`ethernet0.pciSlotNumber = "18"`） |
| 客户机 IP | `192.168.31.132` | `192.168.139.128`（当前 DHCP 租约值） |
| 客户机 MAC | 见环境 A `.vmx` | `00:0c:29:93:84:47` |
| 登录凭据 | `alientek` / 密码 `0`（sudo 同密码），主机名 `ubuntu16` | `alientek` / 密码 `0`（sudo 同密码），主机名 `ubuntu16` |
| 宿主机 SSH 连接 | `alientek@192.168.31.132` | `alientek@192.168.139.128`（22 端口已通，`ssh` 服务开机自启） |
| 自动化控制首选 | 内置 VNC（单次点击/短键）+ SSH | `vmcli MKS` 原生截图与文本注入 + SSH paramiko |

> 💡 一句话区分两台机器。<BR>
> 同一份 F 盘 ISO 装出来的客户机，**工具链、目录和服务没有区别**；换机器干活时真正要改的，只有 SSH 目标 IP、网卡接口名（`ens33` 或 `enp0s18`）以及涉及 NAT 网段的地址。

<!-- -->

> 网络地址转换（NAT）：虚拟机通过宿主机的私有虚拟网卡 `VMnet8` 共享宿主机网络出口，开发环境（交叉编译、SSH 互访）不依赖外部路由器或上层交换机直接给客户机分配地址。

<!-- -->

> `Monitor Mode: ULM`（User-Level Monitor）：宿主机开启 Hyper-V 或基于虚拟化的安全性（VBS）后，VMware 不能独占硬件虚拟化层，改为通过 Windows 虚拟化接口在用户态运行客户机；代价是磁盘与图形初始化更慢，且需关闭虚拟机 3D 加速保持稳定。

下图用同一视图并排画出两套环境的网络边界。读图重点看两处：左侧橙色框是两套环境「上外网/接板子」受限或冲突的来源；右侧底部两个客户机地址虽然格式相似，却分属完全不同的 `VMnet8` 网段，不能跨机器直接照搬 IP。

![环境 A 与环境 B 网络拓扑与差异对照](images/env_a_env_b_topology.svg)

两台机器当前都只保留了 NAT（加 Host-only 网卡），因此得出一个共同结论：**NAT 网段适合宿主机 SSH 连虚拟机、虚拟机访问互联网，但开发板不在 NAT 网段里**。后续做 [E.1.4 网口连通与 NFS/TFTP 调试](../E.1.4_网口连通与NFS_TFTP调试环境.md) 时，两台机器都需要额外补一条面向开发板网段的链路，具体做法见本节末尾的衔接建议。

---

## <span class="blue"> 环境 A：部署要点回顾 [B]

环境 A 的完整安装步骤与截图在 [E.1.2.1](E.1.2.1_虚拟机安装与交叉编译实测.md)，逐条踩坑证据在 [E.1.2.2](E.1.2.2_部署踩坑实录与排障方法.md)。本节不再重复操作细节，只保留与环境 B 对比时最需要记住的四个锚点。

### 1. 桥接失败的原因在物理网络侧，不在 VMware 软件本身

环境 A 的外部有线网口是手动静态 IP（此处用脱敏示例地址 `192.0.2.128/24` 表示），没有可用的 DHCP 服务器自动发地址。手动给客户机桥接网卡 `ens33` 配同网段静态 IP（示例 `192.0.2.150/24`）后，宿主机 ping 它返回「来自 192.0.2.128 的回复：无法访问目标主机」，说明 ARP 请求没有拿到回应，虚拟机发出的 MAC 帧被上层交换机端口安全/MAC 绑定策略丢弃。

因此环境 A 改走 NAT，重启后从 VMware 自带 DHCP 拿到 `192.168.31.132/24`（网关 `192.168.31.2`）。这条 NAT 段是环境 A 本机的虚拟网段，与环境 B 的 `192.168.139.0/24` 互不相关。

### 2. 环境 A 的远程排障通道结论

环境 A 上实测确认了三条工具边界（详见 [E.1.2.2 远程自动化排障一节](E.1.2.2_部署踩坑实录与排障方法.md)）：

- `vmrun` 的 VIX 接口（`runProgramInGuest` 等）在 live 系统的 open-vm-tools `10.3.10` 下对非 root 文件操作不可靠，会误报「文件名无效」或「文件不存在」。
- Windows 的 `SendInput` / `keybd_event` 合成键鼠会被 VMware MKS 的安全过滤拦截，还可能把按键误发到后台其他软件窗口。
- 内置 VNC（只绑 `127.0.0.1:5900`）能稳定点击 GRUB 与安装器按钮；复杂文本执行与文件传输走 SSH（Python `paramiko`）最稳。软关机 `vmrun stop ... soft` 曾挂起超时，环境 A 统一改用 `vmrun stop ... hard`。

### 3. 环境 A 安装完成后的定制桌面实拍

下图是环境 A 完成 Systemback 安装并从硬盘独立启动后的桌面（与 E.1.2.1 同源引用）。桌面壁纸 `ALIENTEK I.MX6ULL ALPHA` 与工具链目录结构，在环境 B 中完全一致。

![环境 A 安装完成后的正点原子定制桌面](images/installed_ubuntu_desktop.png)

---

## <span class="blue"> 环境 B：从零部署完整时间线 [B]

环境 B 的部署横跨一晚加次日清晨，表面上装的是同一个 ISO，实际踩了环境 A 没遇到的新坑。按时间顺序完整记录如下。

### 1. 资料下载与三层同名套娃目录（12-26 17:54～22:57）

环境 B 从正点原子官方资料页对应的百度网盘下载了 A 盘基础资料、F 盘虚拟机镜像压缩包，并单独准备了 VMware 17.6.4 安装包，统一放在 `E:\BaiduNetdiskDownload\`：

```text
E:\BaiduNetdiskDownload\
├─ VMware-workstation-full-17.6.4-24832109.exe          （425,426,160 字节）
├─ 【正点原子】阿尔法Linux开发板（A盘）-基础资料\
└─ 【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件\
   └─ 【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件\
      └─ 【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件.zip   （13,909,712,672 字节）
```

> ⚠️ 注意百度网盘解压后的「同名套娃目录」。<BR>
> F 盘资料解压后出现了**三层同名文件夹**才看到真正的 zip 包。若脚本按固定深度（例如 `根目录/*.zip` 或两层深度）查找压缩包，会直接报找不到文件。自动化提取时应使用递归搜索（如 Python `Path.rglob("*.zip")`）并核对文件大小是否为 `13,909,712,672` 字节。

VMware 安装包没有使用 A 盘软件目录里的 `VMware-workstation-full-17.0.0-20800274.exe`，而是单独选用了 17.6.4，与官方公布的哈希核对一致：

| 校验项 | 实测值 |
|---|---|
| 文件大小 | `425,426,160` 字节 |
| MD5 | `b387e0a655798ba356d9a7331d98851a` |
| SHA1 | `19403341df07a01497f507c02c53eaecad8127b7` |
| 安装后版本 | `17.6.4 build-24832109`（安装后未要求输入序列号） |

### 2. VMware 17.6.4 静默安装卡死与 ULM 环境准备（22:42～23:10）

环境 B 系统盘同样开着虚拟化安全功能（`VirtualizationBasedSecurityStatus = 2`）。为了让 VMware 在 Hyper-V 共存环境下走 ULM 模式而不是直接拒绝启动：<BR>先通过 DISM 启用了 `HypervisorPlatform` 和 `VirtualMachinePlatform` 两个 Windows 可选功能（部署用 PowerShell 初始化脚本），随后执行重启。

VMware 17.6.4 采用静默方式安装/升级，核心命令如下（`/s` 与 `/v` 之间参数需放在 `/v"..."` 内传给 MSI）：

```powershell
# 管理员 PowerShell 执行；REBOOT=ReallySuppress 禁止安装器自行重启电脑
$msiArgs = '/qn EULAS_AGREED=1 AUTOSOFTWAREUPDATE=0 DATACOLLECTION=0 REBOOT=ReallySuppress'
Start-Process -FilePath "E:\BaiduNetdiskDownload\VMware-workstation-full-17.6.4-24832109.exe" `
  -ArgumentList "/s", "/v`"$msiArgs`"" -Wait
```

本次安装踩到了一个环境 A 没有遇到的坑：**安装器在配置虚拟网络组件时卡住**。<BR>22:59:29 启动升级后，安装留档日志 `upgrade_1764.log` 停在 `Starting 17.6.4 upgrade...` 便再无后续输出。<BR>升级脚本里的看门狗曾负责强杀存活超过 60 秒的 `vnetlib64.exe`（VMware 虚拟网络配置工具进程），但 MSI 事务仍依赖网络组件配置完成，最终在 23:07 前的一次重启后完成注册。

23:07:46 的重启后脚本（重启后校验留档日志）查注册表确认版本已经就位：

```text
Current installed VMware version before upgrade: 17.6.4
17.6.4 already installed, skipping installer
exitcode=0 version=17.6.4
```

事后回看，这次 `vnetlib64` 网络配置阶段的卡顿是次日清晨「VMnet8 缺失、NAT 服务异常」的伏笔：**VMware 软件本体装上了，不代表 `VMnet8` 虚拟网卡和 NAT/DHCP 服务一定被正确配置好**。<BR>开机后用 `vmrun start E:\VM\alientek\alientek.vmx nogui` 启动虚拟机，`vmware.log` 明确记录 `Monitor Mode: ULM` 与 `hv.enabled = "FALSE"`，与 ULM 预期一致。

### 3. Systemback 安装：防睡眠守护、后台无头运行与 86.8 分钟安装（23:10～00:56）

F 盘 zip 合并解压出 `ubuntu16_imx6ull.iso`（严格核对字节数为 **14,330,517,504**，约 13.35 GiB），放到 `E:\VM\iso\ubuntu16_imx6ull.iso`。<BR>新建虚拟机参数与 E.1.2.1 完全一致：BIOS 固件、4 vCPU、8192 MB 内存、120 GB SATA 精简盘（盘内盘符 `/dev/sda`）、关闭 3D 加速（`mks.enable3d = "FALSE"`）。

Systemback 界面内操作的四个关键判据（细节截图见 [E.1.2.1](E.1.2.1_虚拟机安装与交叉编译实测.md)，本次在环境 B 的分步实拍同样验证过）：

1. GRUB 菜单用 **↓ 方向键选中第 2 项 `Boot system installer` 再按 Enter**，绝不按 Tab（Tab 会进入行内编辑态）。
2. 用户名设全小写 **`alientek`**，密码 `0`，主机名 `ubuntu16`。
3. 删除安装器默认分区后手动新建 `ext4` 挂载 `/`，**勾选 `Transfer user configuration and data files`** 以导入镜像内预装的工具链、源码与桌面配置。
4. GRUB 目标盘选 `/dev/sda`，点分区表下方的**绿色箭头应用**，确认变更后 `Next` 才可用。

23:26 前后，考虑到 Systemback 安装耗时很长、夜间无人值守，部署脚本做了两件防中断处理：

- **防睡眠守护**：运行 `keep_awake.py`，调用 Windows API `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` 阻止笔记本因长时间无键盘鼠标输入进入系统睡眠（进程 PID 写入 `E:\VM\keep_awake.pid`）。
- **关闭图形前端、后台无头安装**：通过 `close_gui_only.ps1` 关闭 `vmware.exe` 图形窗口（遇到「关闭确认弹窗」只结束前端窗口进程），保留后台虚拟机主进程 `vmware-vmx.exe` 继续执行安装，避免桌面上弹出需要人工点击的对话框卡住整夜流程。

真实安装耗时记录在安装监控日志中：安装进度对话框从打开到关闭历时 **`86.8 min`**（约 87 分钟），结束时虚拟硬盘文件 `alientek.vmdk` 增长到 `38.71 GB`（十进制）。

> 💡 用宿主机 VMDK 文件增长判断安装是否活着，比盯 SSH 可靠。<BR>
> 00:47～00:54 的监控日志显示，进度百分比在 65%～80% 之间波动时，VMDK 体积仍以每 45 秒约 300～400 MB 的速度稳定写入（如 `35.38 GB → 35.70 GB → 36.15 GB`）。在 ULM 兼容模式下安装 87 分钟属于正常速度，不要因为图形界面长时间停在某个百分比就强杀虚拟机。

00:56:07 安装进度对话框自动关闭后，脚本自动执行了硬盘切换四步并全部返回成功：

```text
[2026-12-27 00:56:07] Phase 2: hard stopping VM and switching to HDD boot without ISO ...
[2026-12-27 00:56:09] vmrun stop hard rc=0 out=
[2026-12-27 00:56:14] Removed lock: E:\VM\alientek\alientek.vmx.lck
[2026-12-27 00:56:14] Updated .vmx: ide1:0.startConnected=FALSE, bios.bootOrder=hdd
[2026-12-27 00:56:17] vmrun start rc=0 out=
```

从硬盘独立启动后，约 30 秒进入图形登录框，登录后即为正点原子定制桌面。但此时 **SSH 还没有通**，卡点是两个互相叠加的原因。

### 4. SSH 卡点之一：网卡名是 `enp0s18` 而不是 `ens33`（00:57～01:42）

00:57～01:04 期间，自动化脚本三次通过 VNC 登录 tty1 发送 SSH 启动命令，22 端口均未连通。01:08 进系统执行 `ip -o link` 检查后发现：**环境 B 的网卡名是 `enp0s18`**，而 `/etc/network/interfaces` 默认只配置了回环口 `lo`，没有任何物理网卡的 DHCP 配置，导致开机后网卡没有获取 IPv4 地址。

`enp0s18` 这个名字由 udev 的 predictable network interface naming（可预测网卡命名规则）生成：`en` 表示以太网（ethernet），`p0` 表示 PCI bus 0（总线号 0），`s18` 表示 PCI slot 18（插槽号 18）。在 `.vmx` 中对应的就是这一行：

```ini
ethernet0.pciSlotNumber = "18"
```

环境 A 的 PCI 槽位号是 33，所以接口名叫 `ens33`；环境 B 的网卡 PCI 槽位分配到了 18，就叫 `enp0s18`。**接口名跟的是虚拟机 PCI 槽位拓扑，不是固定的软件常量。** 凡是把 `ens33` 写死在脚本、防火墙规则或网络配置里的做法，换台机器或改一次虚拟机硬件配置就可能失效。

通过 VNC 在客户机里执行以下命令（密码 `0` 通过管道传给 `sudo -S`），按实际网卡名追加 DHCP 配置：

```bash
echo 0 | sudo -S sh -c "grep -q enp0s18 /etc/network/interfaces || printf 'auto enp0s18\niface enp0s18 inet dhcp\n' >> /etc/network/interfaces"
tail -n 4 /etc/network/interfaces
```

下图为 01:42 的终端实拍。上半部分是第一批交叉编译验证输出（含 `hello_arm` 的 `file` 信息），下半部分是向 `/etc/network/interfaces` 追加 `enp0s18` 后的 `tail` 结果。

![环境 B 追加 enp0s18 DHCP 配置与首次编译结果实拍](images/env_b_interfaces_and_result.png)

改完 `interfaces` 后执行 `sudo ifup enp0s18`（或重启网络/重启虚拟机）即可应用。但在当时，宿主机 `VMnet8` 尚未恢复，因此直到次日修复宿主机虚拟网络后，客户机才真正拿到 IP。

### 5. SSH 卡点之二：宿主机 VMnet8 丢失与模拟器驱动冲突（12-27 09:31～09:40）

09:31 收到「恢复网络」指令时，宿主机侧检查发现了比客户机配置更底层的问题：

- `VMware Network Adapter VMnet8` 不存在或未正常启用，`VMnetDHCP` 与 `VMware NAT Service` 未正常工作，NAT 网段无法给客户机分配地址。
- 在「虚拟网络编辑器」（`vmnetcfg.exe`）里执行「还原默认设置」时，进度条会长时间卡在「正在安装网络服务」或「正在安装网络适配器」。

逐层排查后定位到三个直接原因：

1. **第三方 TAP 虚拟网卡干扰**：宿主机存在一块 `TAP-Windows Adapter V9`（OpenVPN/网络加速器类驱动创建的虚拟以太网卡），VMware 还原网络时会扫描并绑定物理/虚拟网卡，容易造成配置冲突或耗时拉长。
2. **模拟器内核驱动卡死桥接驱动安装**：宿主机后台常驻雷电模拟器内核驱动 `Ld9BoxSup` 与 MuMu 模拟器驱动 `MuMuNxSup`。当「还原默认设置」试图安装 **VMnet0 桥接协议驱动（Bridge Protocol）** 时，`vnetlib64` 会在绑定桥接驱动阶段卡死。这与 22:59 安装 VMware 时 `vnetlib64` 卡死的现象同源。
3. **自动化脚本的同步点击死锁**：09:34 第一轮自动还原脚本（`restore_vmnet.log`）用同步方式点击「还原默认设置(&R)」按钮后，VMware 弹出模态确认框「您的所有自定义网络设置均将丢失。确实要恢复到默认网络设置吗?」。模态弹窗阻塞了按钮所在的消息循环，脚本自身又在等按钮返回，没人去点「是(&Y)」，两边互相等死。第二轮脚本又在提权进程切换上出现窗口句柄查找失败（09:38 `restore_vmnet2.log`）。

#### 最终生效的四步修复法（09:39:47～09:40:35，耗时约 48 秒）

环境 B 最终生效的恢复脚本采用以下组合一次跑通，核心思路是**跳过桥接、异步点击、临时隔离 TAP**：

1. **关闭冲突源并临时禁用 TAP**：关闭所有卡住的 `vmnetcfg.exe` 与残留提权脚本，临时 `Disable-NetAdapter` 禁用 TAP 网卡，并在脚本 `finally` 块中保证结束后重新 `Enable-NetAdapter` 恢复它。
2. **注册表关闭桥接安装**：在以下两个键中写入 `DWORD` 值 `InstallBridge = 0`：
   - `HKLM:\SOFTWARE\WOW6432Node\VMware, Inc.\VMnetLib`
   - `HKLM:\SOFTWARE\WOW6432Node\VMware, Inc.\VMnetLib\VMnetConfig`
3. **用 `PostMessage` 异步点击「还原默认设置」**：不用阻塞的 `SendMessage`，而是 `PostMessage` 投递 `BM_CLICK` 后立即返回，脚本轮询找到新弹出的确认对话框后，同样异步向「是(&Y)」按钮发点击。这样即使模态框弹出，脚本也能继续去点「是」。
4. **恢复并核验 NAT/DHCP 服务**：将 `VMnetDHCP` 和 `VMware NAT Service` 的启动类型设为 `Automatic` 并启动，检查 `VMnet1` 与 `VMnet8` 网卡状态为 `Up`。

恢复留档日志记录的关键过程（已省略部分重复进度行）如下：

```text
Posting async BM_CLICK to Restore Defaults
Dialog: buttons=['是(&Y)', '否(&N)'] text=['您的所有自定义网络设置均将丢失。\n确实要恢复到默认网络设置吗?']
Posting async click to '是(&Y)'
Dialog text=['正在卸载网络组件。']
Dialog text=['正在安装网络组件。']
Dialog text=['正在安装网络服务。']
Dialog text=['正在安装网络适配器。']
Dialog text=['正在加载网络配置。']
Main editor enabled again and no dialogs -> restore complete
Service VMnetDHCP status: Running
Service VMware NAT Service status: Running
Adapter: VMware Network Adapter VMnet1 | ... | Up
Adapter: VMware Network Adapter VMnet8 | ... | Up
Re-enabling TAP adapter
```

> 💡 人工手动操作比脚本点击更稳时的推荐做法。<BR>
> 以后若再遇到 VMware 虚拟网络丢失，不必上模拟点击脚本。直接以**管理员身份**做前三步：关掉虚拟机与模拟器、临时禁用 TAP 网卡、把上面两处 `InstallBridge` 改为 `0`。<BR>
> 然后手动双击运行 `vmnetcfg.exe`，亲手点一次「还原默认设置」→「是」，等进度条彻底走完关闭窗口，最后在服务管理器里启动 `VMware DHCP Service` 和 `VMware NAT Service`（启动类型设为自动）。确认网络恢复后，再回网络连接面板重新启用那块 TAP 网卡即可。

#### 网络恢复后的连通性验收

`VMnet8` 恢复后，客户机 `enp0s18` 通过 DHCP 自动拿到地址。宿主机侧通过读取租约文件 `C:\ProgramData\VMware\vmnetdhcp.leases`（普通用户即可读）确认分配给 MAC `00:0c:29:93:84:47` 的地址是 `192.168.139.128`，随后用 `paramiko` 从宿主机 SSH 连入执行检查：

```bash
hostname
ip -4 addr show enp0s18 | grep inet
ping -c 2 -W 2 192.168.139.2
systemctl is-active ssh
```

真实返回结果（ping 网关两包 0% 丢包，平均往返约 0.4 ms）：

```text
ubuntu16
    inet 192.168.139.128/24 brd 192.168.139.255 scope global enp0s18
PING 192.168.139.2 (192.168.139.2) 56(84) bytes of data.
64 bytes from 192.168.139.2: icmp_seq=1 ttl=64 time=0.432 ms
64 bytes from 192.168.139.2: icmp_seq=2 ttl=64 time=0.391 ms

--- 192.168.139.2 ping statistics ---
2 packets transmitted, 2 received, 0% packet loss, time 999ms
active
```

至此，环境 B 的 NAT 网络与宿主机 SSH 通道全部打通。部署期间临时开启的防睡眠守护进程也已于验收完成后主动结束，笔记本恢复正常的电源休眠策略；用于重启后自动拉起安装脚本的一次性注册表 `RunOnce` 项已被系统自动消费清除，不会随以后重启再次弹出。

---

## <span class="blue"> 环境 B 交叉编译与预装服务最终验收 [B]

2026-12-27 上午，在客户机独立运行（已从硬盘启动并断开 ISO 光驱）的状态下做了一次完整复测，结论为 `overall_pass: true`（原始结果存于 `E:\VM\final_result.json`）。

### 1. 宿主机视角与客户机视角双截图

第一张图拍自环境 B 宿主机桌面（VMware Workstation 主窗口最大化），可以看到窗口标题 `alientek - VMware Workstation`、左侧库中的 `alientek` 虚拟机条目，以及虚拟机屏幕内正在运行的验收终端。

![环境 B 宿主机 VMware 主窗口运行实拍](images/env_b_vmware_main_window.png)

第二张图是客户机原生帧缓冲直接输出的 1024×768 截图，文字无缩放压缩，完整列出客户机系统、网卡 IP、两套编译器版本、ARM 程序编译结果、SSH/NFS/TFTP 服务状态与磁盘余量。

![环境 B 客户机原生终端最终验收输出](images/env_b_guest_terminal_acceptance.png)

### 2. 验收脚本与实测输出对照

验收脚本 `/tmp/show_env.sh` 的核心内容（完整版通过 SSH 由宿主机写入客户机 `/tmp`）：

```bash
export PATH="$PATH:/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin"
echo "OS      : $(lsb_release -ds) | Kernel $(uname -r)"
echo "NIC/IP  : enp0s18 -> $(ip -4 -o addr show enp0s18 | awk '{print $4}')"
echo "Linaro  : $(arm-linux-gnueabihf-gcc --version | head -n1)"
cd /home/alientek/robot_work
arm-linux-gnueabihf-gcc hello_arm.c -o hello_arm
echo "Build   : rc=$? -> $(file -b hello_arm | cut -d, -f1-3)"
source /opt/fsl-imx-x11/4.1.15-2.1.0/environment-setup-cortexa7hf-neon-poky-linux-gnueabi >/dev/null 2>&1
echo "FSL Qt5 : $(arm-poky-linux-gnueabi-gcc --version | head -n1)"
echo "SSH     : $(systemctl is-active ssh) (enabled: $(systemctl is-enabled ssh))"
echo "NFS/TFTP: $(systemctl is-active nfs-kernel-server) / $(systemctl is-active tftpd-hpa)"
df -h /dev/sda1 | awk 'NR==2{print "Disk    : used "$3" / total "$2", avail "$4}'
```

实测输出（与客户机原生截图逐行一致）：

```text
===== Env B: Home Laptop VM Acceptance =====
OS      : Ubuntu 16.04.7 LTS | Kernel 4.15.0-142-generic
Host    : ubuntu16 | User: alientek
NIC/IP  : enp0s18 -> 192.168.139.128/24
Linaro  : arm-linux-gnueabihf-gcc (Linaro GCC 4.9-2017.01) 4.9.4
Build   : rc=0 -> ELF 32-bit LSB executable, ARM, EABI5 version 1 (SYSV)
FSL Qt5 : arm-poky-linux-gnueabi-gcc (GCC) 5.3.0
SSH     : active (enabled: enabled)
NFS/TFTP: active / active
Dirs    : ~/alpha, ~/linux/nfs, ~/linux/tftp all exist
Disk    : used 36G / total 118G, avail 77G
============================================
```

其中 `hello_arm.c` 与 E.1.2.1 中的测试源码完全相同。进一步用 `readelf -n` 读取 ELF 注释段，两台机器编译出的可执行文件 **BuildID 一字不差**：

```text
# 环境 A（E.1.2.1 记录）与环境 B（本次实测）共同的 Build ID
890fa405cb30362b18bb3b6e49e2bf940c67752e
```

BuildID 一致说明：两台机器的工具链二进制版本、默认链接参数与输入源码完全相同，交叉编译出的 ARM 二进制在字节级上同源。当前 `alientek.vmdk` 文件实际占用约 `38.86 GB`（`38,861,144,064` 字节），远低于标称的 120 GB 容量上限。

### 3. 环境 B 特有细节：交叉编译器 PATH 在非登录 shell 不生效

在环境 B 做自动化验收时测到一个直接影响脚本编写的现象：

- 工具链 PATH 写在 **`/etc/profile` 第 29 行**：`export PATH=$PATH:/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin`。
- 桌面终端和登录 shell 会读取 `/etc/profile`，所以直接在终端敲 `arm-linux-gnueabihf-gcc` 能找到。
- 但 **paramiko 默认的 `exec_command()` 是非登录、非交互 shell**，它走 `bash -c` 启动，**不读 `/etc/profile`**。本次实测在 paramiko 会话里执行 `bash -c "command -v arm-linux-gnueabihf-gcc"` 返回 `NOT_IN_NONLOGIN_PATH`，而改成 `bash -lc`（加 `-l` 模拟登录）就返回完整路径。

因此用脚本远程调用交叉编译器时，统一采用下面两种写法之一，不要裸敲命令名：

```bash
# 写法一：显式加 -l 走登录 shell（会读取 /etc/profile）
bash -lc "arm-linux-gnueabihf-gcc hello_arm.c -o hello_arm"

# 写法二：直接用绝对路径（任何 shell、任何目录下都稳定）
/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin/arm-linux-gnueabihf-gcc \
  hello_arm.c -o hello_arm
```

> ⚠️ 出厂工具链 `arm-poky-linux-gnueabi-gcc` 连 `/etc/profile` 都不进。<BR>
> 它的环境脚本 `/opt/fsl-imx-x11/4.1.15-2.1.0/environment-setup-cortexa7hf-neon-poky-linux-gnueabi` 还会设置 `CC`、`CFLAGS`、`SYSROOT` 等一组变量。无论在环境 A 还是环境 B，都必须**在同一个 shell 会话内先 `source` 再编译**，不能在非登录 shell 里分开两步调用。

### 4. 远程自动化控制的新结论：优先 `vmcli MKS`，SSH 负责干活

E.1.2.2 当时把内置 VNC 作为首选 GUI 控制手段。本次在环境 B 补测时发现 VNC 的一个新边界：**通过 RFB 连续发送一大段键盘 `KeyEvent` 时，VMware 虚拟键盘输入队列会发生积压**。

曾有一次通过 VNC 把约 20 行编译验收脚本一次性发进终端，脚本以为发完即执行完，实际上后半段键事件还堵在虚拟机输入队列里，导致提前判断「结果文件已生成」。后来检查客户机文件系统，发现该次长脚本根本没跑完，对应的 `verify_result.txt` 并不存在。教训是：**任何往 GUI 终端里打字的方式，都不能拿「发送成功」当「执行完成」的证据**。

环境 B 后续验证出的更稳工具组合是 VMware 自带的命令行工具 `vmcli.exe`（位于 VMware 安装目录 `C:\Program Files (x86)\VMware\VMware Workstation\vmcli.exe`，普通权限即可调用，无需管理员）配合 SSH：

- **原生截图**：`vmcli.exe MKS captureScreenshot "<输出.png>" "<alientek.vmx>"` 直接导出客户机帧缓冲 PNG，单次耗时约 0.25 秒，不依赖桌面是否被遮挡或 DPI 缩放。
- **原生文本注入**：`vmcli.exe MKS sendKeySequence "<文本+真实回车>" "<alientek.vmx>"` 由 VMware 按约 6 字符/秒定速注入键盘硬件事件，不丢键。注意序列末尾的回车是真实回车字符 `\r`（Python 里的 `"\r"`），在 Git Bash 双引号里直接写 `"\r"` 会被当成反斜杠加字母 `r` 两个普通字符。
- **单键/组合键事件**：`vmcli.exe MKS sendKeyEvent <HID码> <修饰位> "<alientek.vmx>"`，用于发单个特殊键（例如回车 HID 码为 `0x28`）。
- **复杂任务走 SSH 下发脚本**：用 `paramiko` SFTP 把脚本写进客户机 `/tmp/xxx.sh`，GUI 终端里只敲 `bash /tmp/xxx.sh` 这一条不到 20 字符的命令，再用 `captureScreenshot` 截图看结果，既避开长串注入耗时，又能拿到完整排版输出。

下面是一段可直接复用的 Python 封装（文件名示例 `vm_gui_helper.py`，完整可运行片段，需安装目录下存在 `vmcli.exe`）：

```python
import subprocess
import time

VMCLI = r"C:\Program Files (x86)\VMware\VMware Workstation\vmcli.exe"
VMX = r"E:\VM\alientek\alientek.vmx"

def guest_type_and_shot(text: str, shot_path: str) -> None:
    """向客户机当前焦点窗口注入文本并截图；text 内换行使用真实 \r。"""
    subprocess.run(
        [VMCLI, "MKS", "sendKeySequence", text, VMX],
        check=True, timeout=30,
    )
    # vmcli 按约 6 字符/秒注入，外加 20 秒给命令执行与画面渲染留余量
    wait_sec = len(text) * 0.24 + 20
    time.sleep(wait_sec)
    subprocess.run(
        [VMCLI, "MKS", "captureScreenshot", shot_path, VMX],
        check=True, timeout=20,
    )
```

调用前必须确保客户机当前处于已登录桌面、且终端窗口拥有键盘焦点（登录锁屏界面下注入的字符会进入密码框）。若只需传文件和执行命令而不关心画面，直接用 SSH paramiko 即可，完全不需要 GUI 注入。

---

## <span class="blue"> 两台机器的日常使用与切换清单 [B]

### 1. 日常启动、关机与查 IP

两台机器的 `.vmx` 路径都叫 `E:\VM\alientek\alientek.vmx`，因此本机操作命令形式相同，区别只在 SSH 目标地址。

启动虚拟机（加 `nogui` 后台无头运行，不弹 VMware 窗口）：

```powershell
& "C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe" start "E:\VM\alientek\alientek.vmx" nogui
```

若只想启动并在桌面上看到 VMware 窗口，直接双击桌面 VMware Workstation 图标或打开 `E:\VM\alientek\alientek.vmx` 即可。

关闭虚拟机（优先 `soft` 软关机保护磁盘数据；若超时无响应再用 `hard`）：

```powershell
& "C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe" stop "E:\VM\alientek\alientek.vmx" soft
```

> ⚠️ 关机后才可编辑 `.vmx`。<BR>
> 若 `vmrun stop` 报权限拒绝或挂起，改用 `hard` 并确认命令退出码为 0。不要在虚拟机运行时改 `.vmx` 文件，否则 VMware 在关机退出时会把内存中的旧配置覆盖回磁盘。

客户机若关机重启后 IP 发生变化（DHCP 租约续期可能换地址），在宿主机按 MAC 地址查最新租约最准：

```powershell
# 环境 B 客户机 MAC 为 00:0c:29:93:84:47
Select-String -Path "C:\ProgramData\VMware\vmnetdhcp.leases" -Pattern "00:0c:29:93:84:47" -Context 6,6
```

如果希望环境 B 客户机 IP 长期固定为 `192.168.139.128`（或段内其他固定地址），可选两种做法：<BR>其一，在客户机 `/etc/network/interfaces` 把 `enp0s18` 改为 `static`，并配 `address 192.168.139.128`、`netmask 255.255.255.0`、`gateway 192.168.139.2`、`dns-nameservers 192.168.139.2`。<BR>其二，在 VMware 虚拟网络编辑器的 VMnet8 NAT 设置里绑定 MAC 与 IP。未固定前，每次连不上就先查租约文件。

### 2. 环境 B 特有的注意事项

- **合盖与睡眠会暂停虚拟机**：防睡眠守护 `keep_awake.py` 已经关闭。白天跑编译或下载时笔记本不要直接合盖睡眠；若确实要挂机长任务，可临时在后台运行调用 `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` 的防睡眠脚本（运行中记录其进程 PID），任务结束后按该 PID 结束进程恢复休眠。
- **桥接 VMnet0 未安装的影响**：虚拟机不能桥接进宿主机所在的外部无线局域网段，也就是外部网络中的其他设备（如手机、另一台电脑）不能通过桥接 IP 直接访问客户机。但宿主机 SSH 互访、客户机访问互联网（NAT）完全正常。若以后重装/还原虚拟网络，建议仍保留 `InstallBridge=0`，除非先彻底退出雷电模拟器和 MuMu 模拟器。
- **网络异常再次复发时的排查顺序**：先看宿主机 `Get-Service VMnetDHCP, "VMware NAT Service"` 是否 `Running`，再看 `Get-NetAdapter` 里 `VMnet8` 是否 `Up`，最后才进客户机查 `ip addr show enp0s18` 有没有地址。顺序不要反：宿主机 VMnet8 没起来时，客户机里怎么改 `interfaces` 都拿不到 IP。

### 3. 面向 E.1.4 开发板网络调试的衔接建议（方案预告，未在本次实测）

当前两台机器都没有可直接通到 i.MX6ULL 开发板网段的桥接链路。推进 [E.1.4 网口连通与 NFS/TFTP 调试](../E.1.4_网口连通与NFS_TFTP调试环境.md) 时，按两台机器的实际情况选下面三条路线之一即可，届时再实测验证：

| 方案 | 环境 A 适用性 | 环境 B 适用性 | 思路与代价 |
|---|---|---|---|
| USB 有线网卡直通给虚拟机 | 可用 | **优先推荐**（绕开桥接驱动冲突） | 买/用一个 USB 转以太网适配器直连开发板，在 VMware 可移动设备里把该 USB 网卡连接（直通）给客户机 Ubuntu，在客户机内配静态 IP。不碰宿主机桥接驱动，完全不受模拟器与交换机策略影响。 |
| 双网卡（NAT + Host-only） | 可用（仅能宿主机代管） | 可用（配合 USB 转网口或双机直连网线） | 保留现有 NAT 网卡上网/SSH，再加一块 Host-only 网卡配静态段。注意纯 Host-only 网络对端只能是宿主机虚拟网卡，若要直连物理开发板仍需宿主机做转发或改用桥接/USB 网卡。 |
| 恢复桥接 VMnet0 | 不可用（外部交换机策略限制） | 需先退出雷电/MuMu 模拟器并改回 `InstallBridge=1` 后还原网络 | 在外部无线网络为普通 DHCP 路由器网段时，桥接通常能直接拿到地址；但会重新触发模拟器驱动冲突风险，不作为环境 B 首选。 |

---

## <span class="blue"> 双环境速查与自查 [B]

### 速查表

| 需求 | 环境 A | 环境 B |
|---|---|---|
| SSH 连接 | `ssh alientek@192.168.31.132`（密码 `0`） | `ssh alientek@192.168.139.128`（密码 `0`） |
| 客户机网卡名 / 查看 IP | `ens33`：`ip -4 addr show ens33` | `enp0s18`：`ip -4 addr show enp0s18` |
| 网络配置位置 | `/etc/network/interfaces`（含 `ens33` DHCP） | `/etc/network/interfaces`（已追加 `enp0s18` DHCP） |
| 启动 / 硬关机 | `vmrun start "E:\VM\alientek\alientek.vmx" nogui`<BR>`vmrun stop "E:\VM\alientek\alientek.vmx" hard` | 同左（VMware 路径为 `C:\Program Files (x86)\VMware\VMware Workstation\`） |
| 交叉编译 PATH 兜底 | `bash -lc` 或绝对路径（同源镜像建议同用） | 实测必须 `bash -lc` 或绝对路径（非登录 shell 不读 `/etc/profile`） |
| Linaro 编译器绝对路径 | `/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin/arm-linux-gnueabihf-gcc` | 同左（两机一致） |
| 工作目录约定 | `/home/alientek/robot_work` | `/home/alientek/robot_work`（含 `hello_arm.c`、`hello_arm`） |
| GUI 截图 / 打字 | 内置 VNC（短键/点击）或 `vmcli MKS` | `vmcli.exe MKS captureScreenshot` / `sendKeySequence`（均原生可用） |

??? details "Q1：两台机器的客户机看起来一样，为什么不能共用同一个 IP 地址？"
IP 地址的作用域由网段决定。环境 A 的客户机在 `VMnet8` 的 `192.168.31.0/24` 段里拿到 `192.168.31.132`；环境 B 的 `VMnet8` 网段是 `192.168.139.0/24`，宿主机 VMnet8 网卡地址是 `192.168.139.1`。<BR>每台电脑的 `VMnet8` 只服务自己机器内部的虚拟网段，两台笔记本不在同一个二层网络里，所以各自有自己的 `192.168.x.x` 完全正常，不要手动把环境 B 改成 `192.168.31.132`。

??? details "Q2：为什么环境 B 从硬盘启动后 30 秒就到了登录框，安装时却要 87 分钟？"
安装阶段 Systemback 要从挂载在光驱上的 ISO（约 14 GB 的 squashfs 压缩文件系统）解压并写入数十万个文件到虚拟磁盘，磁盘与解压 CPU 负载都很高；而环境 B 又处于 Hyper-V/VBS 共存的 `Monitor Mode: ULM` 模式，I/O 路径比原生虚拟化更长。安装完成后日常从硬盘启动只是加载内核、systemd 服务和桌面，数据量小得多，因此约 30 秒进入登录框属于正常现象。

??? details "Q3：如果以后在 VMware 里改了网卡设置，客户机网卡名从 enp0s18 变成别的怎么办？"
先看接口名：`ip -o link` 或 `ip -br link` 列出所有非 `lo` 接口的真实名字（例如变成 `ens33` 或 `enp0s19`）。<BR>然后把 `/etc/network/interfaces` 里写死 `enp0s18` 的那两行改成新名字（`auto <新名字>` 与 `iface <新名字> inet dhcp`），再执行 `sudo systemctl restart networking` 或重启客户机。<BR>根因是 `ethernet0.pciSlotNumber` 变化会让 udev 重新按 PCI 槽位命名接口。

??? details "Q4：为什么宿主机 ping 不通或 SSH 连不上客户机时，先查 vmware.log 和 vmnetdhcp.leases？"
`vmware.log` 记录 VMware 虚拟机进程自身的运行模式（例如确认 `Monitor Mode: ULM` 是否生效、网卡是否 connected）；`C:\ProgramData\VMware\vmnetdhcp.leases` 记录 VMware 自带 DHCP 服务真实发给哪块 MAC 的 IP。<BR>这两个文件都在宿主机本地，不需要客户机联网就能读，能最快区分「客户机没拿到 IP」和「拿到了 IP 但 SSH 服务没起来」两类故障。

??? details "Q5：环境 B 为什么不用恢复桥接 VMnet0 来解决以后接开发板的问题？"
VMnet0 桥接需要安装 Windows 桥接驱动绑定到物理网卡，而环境 B 后台常驻的雷电 `Ld9BoxSup`、MuMu `MuMuNxSup` 内核驱动会导致桥接驱动配置卡死，这也是本次虚拟网络损坏的根源。为避免刚修好的 NAT/Host-only 再次被破坏，环境 B 当前策略是明确关闭桥接（`InstallBridge=0`）。后续连接开发板优先用 USB 有线网卡直通或专门网口方案，不动宿主机桥接驱动。

## <span class="blue"> 本节总结

环境 A 与环境 B 验证了同一件事的两面：只要 Systemback 安装四要素（正确安装项、全小写用户名、勾选数据迁移、GRUB 应用箭头）执行到位，无论 VMware 是 17.6.1 还是 17.6.4，最终得到的客户机编译环境可以做到 BuildID 级一致。真正消耗时间的是宿主机侧的环境差异：环境 A 的外部交换机策略挡住桥接，环境 B 则被常驻的模拟器内核驱动卡住虚拟网络安装。

排障时也有一条清晰的先后顺序：先确认宿主机 `VMnet8` 网卡与 DHCP/NAT 服务活着，再按真实 PCI 槽位确认客户机接口名（`ens33` 还是 `enp0s18`）并写好 `interfaces`，最后用 SSH 和 `vmcli MKS` 做可回显的交叉编译验收。把这三层各自验通，两台电脑就能随时换着推进后面的上电与烧录工作。

继续阅读：[E.1.3 首次上电与串口登录](../E.1.3_首次上电与串口登录.md)；两天从环境搭建到开发板首次接线（含串口与 JP5 排障）的完整时间线复盘见 [E.1 附录：从零部署与首次接线全程实录](../E.1-Appendix_从零部署与首次接线全程实录.md)（环境 A 的完整安装步骤见 [E.1.2.1](E.1.2.1_虚拟机安装与交叉编译实测.md)，通用踩坑见 [E.1.2.2](E.1.2.2_部署踩坑实录与排障方法.md)）。
