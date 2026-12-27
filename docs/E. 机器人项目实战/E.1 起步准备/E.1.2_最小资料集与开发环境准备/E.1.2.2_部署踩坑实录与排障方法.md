# E.1.2.2 部署踩坑实录与排障方法

> 阶段 0 · E.1.2 实操页 2 | 目标：记录本次从零部署虚拟机踩过的真实坑、定位证据与排障工具链，避免下次重踩

## <span class="blue"> 本节导读

本次部署在环境 A（Windows、开启 Hyper-V/HVCI 内核隔离、外部受限有线网）上进行，从解压镜像到工具链验证前后经历了十余次失败与回退。本文按问题主题记录每个坑的**现象、定位证据、真实根因与最终解法**，最后汇总可复用的远程排障手段与本机环境快照。

阅读重点不是背步骤，而是学会区分三类容易混淆的现象：**真死机**（CPU 归零、心跳与磁盘写入全停）、**假黑屏**（系统活着但图形界面还没渲染完或停在了文本终端）、**通道断**（安装还在跑，只是 SSH 或远程工具连不上）。

---

## <span class="blue"> F 盘镜像双层封装与“直接导入”误区 [B]

### 现象

按原资料清单的字面描述，容易以为 F 盘 zip 解压出来是 `.vmx` 可以直接“打开虚拟机”。实际解压发现里面只有 `ubuntu16_imx6ull.iso.xz.001`～`.004` 四个分卷。

### 根因与解法

F 盘镜像有两层封装：外层 zip 装着按 4 GB 切分的 xz 流。用 7-Zip 时必须合并处理 4 个分卷（或解压 `.001` 时确保 `.002`～`.004` 与它在同一目录），解压正确结果是约 **13.35 GiB** 的 `ubuntu16_imx6ull.iso`。镜像本质是 Systemback 定制安装盘，必须新建虚拟机并走一遍 Systemback 安装流程。

若解压工具（如部分 Bandizip 配置）只解出 4 GB 或解出带 `.xz` 后缀的半成品，挂载后虚拟机卡在引导阶段。核对 ISO 大小时以 **14,330,517,504 字节**为准，官方手册第 59 页 10.2、10.3 节对此有专门说明。

---

## <span class="blue"> GRUB 菜单按 Tab 进入行内编辑，回车不启动 [B]

### 现象

在 GRUB 菜单里想进 `Boot system installer`，结果按回车“回不了”，按 Tab 后菜单下方多出一条命令行，末尾停着一个小光标 `_`，等多久都没反应。下图就是误按 Tab 后的真实画面（已裁剪，只看 GRUB 区域）：

图 1：误按 Tab 后进入参数行编辑，出现 `> /casper/vmlinuz ...` 编辑行（本机自截图）

![GRUB Tab 编辑陷阱](images/grub_tab_edit_trap.png)

### 定位证据与根因

放大画面底部可以看到两行关键信息：

- 黄字提示：`Press TAB key to edit`。这个 Systemback 主题里 **Tab 不是切换菜单项**，而是进入当前选中项的内核参数编辑状态。
- 底部命令行 `> /casper/vmlinuz root=LABEL=SBROOT boot=casper ... quiet splash_`：进入编辑状态后，GRUB 的倒计时已经取消（不会超时继续走），且**编辑器里按 Enter 只是插入换行，不是执行启动**。

此外，当时虚拟机窗口底部状态栏写着“要将输入定向到该虚拟机，请在虚拟机内部单击或按 Ctrl+G”，说明部分按键根本没送进虚拟机，Tab 有时是在切换 Windows 窗口里的按钮焦点。

### 正确做法与恢复步骤

1. 鼠标点进虚拟机黑色显示区内部（或按 `Ctrl+G`），确认底部状态栏变为“要返回到您的计算机，请按 Ctrl+Alt”（表示键盘已被虚拟机捕获）。
2. 若已经误进了编辑行状态：**按 Esc 退回菜单**，或按 **Ctrl+X** 直接以当前行参数启动。
3. 正常状态下：用 ↓ 键选中第 2 项 `Boot system installer`，按 **Enter** 启动。
4. 另外，中文 Windows 下使用微软拼音输入法时，务必确认输入法处于英文状态（或按 Win+Space 切到纯英文键盘），否则中文候选态下回车只是上屏候选词，同样表现为“回车没反应”。

---

## <span class="blue"> Hyper-V/HVCI 兼容模式下把“慢启动”误判为黑屏死机 [B]

### 现象

进入系统后长时间停在紫色 `ubuntu` 圆点启动画面或黑屏，屏幕只剩一个小光标，过很久不出桌面。排查时多次在 1～2 分钟内看不到变化就重启，结果系统永远走不到桌面。

### 定位证据

从宿主机侧查了 `vmware.log`（路径在虚拟机目录下）与虚拟机进程指标，拿到了三条关键证据：

1. **虚拟化模式**：`vmware.log` 中记录 `Monitor Mode: ULM`，CPU 自检提示 `Hyper-V detected by CPUID`。原因是环境 A 宿主机开启了 Hyper-V / 内核隔离 HVCI（Device Guard），VMware 无法使用原生硬件虚拟化，只能跑在用户态兼容层 ULM，性能和时序响应明显变差。
2. **慢启动时间线**：后续 Xorg 正常跑起来后查 `lightdm.log`，发现 X 服务器从启动到发出 ready 信号就花了约 **69 秒**（`Waiting for ready signal` 到 `Got signal 10` 相隔 69 秒）；再加上 14 GB squashfs 从光驱挂载约 2.5 分钟，**从按下开机键到登录界面完全渲染完成需要约 4 分钟**。每次 1～2 分钟就重启，恰好卡在桌面即将出来之前。
3. **区分黑屏与死机**：黑屏时按 VNC 发送 **Ctrl+Alt+F1** 切到 tty1，画面立刻变成清晰的文本登录提示符，说明内核和系统进程其实活着：

图 2：切到 tty1 看到 `ubuntu16 login:` 说明系统内核正常，只是图形会话未就绪或卡在显示切换（本机自截图）

![tty1 文本登录提示符](images/tty1_login_prompt.png)

### 最终解法与边界说明

- **安装前耐心等满 4～5 分钟**：不要因为 30～60 秒黑屏就反复重启。
- **用 Tools 心跳辅助判活**：查看 `vmware.log` 末尾的 `Tools: [RunningStatus] Last heartbeat` 时间戳，以及虚拟机目录下 `.vmem` / 磁盘文件是否还在变化。若 Tools 心跳停 20 秒以上但在数分钟后恢复，属于启动负载卡顿而非死机。
- **3D 加速实测结论**：本机在 ULM 模式下测试开启 `mks.enable3d = "TRUE"` 后，Tools 心跳在显卡初始化阶段中断、虚拟机长时间无响应；关闭 3D（`mks.enable3d = "FALSE"`）后 Xorg 日志出现 `Failed to initialize Gallium3D Xa. No render acceleration available` 和 `AIGLX: reverting to software rendering`。**这两条日志只是退回软件渲染的警告/回退提示，不是致命错误**，系统随后可以正常进入 Unity 桌面。
- **换到硬盘后问题消失**：装好系统并断开 ISO 后，从虚拟硬盘启动仅约 20 秒就进入图形登录界面，不再出现慢启动黑屏窗口期。

---

## <span class="blue"> 修改 ISO 外层 grub.cfg 未改变实际内核启动参数 [B]

### 现象

为了绕过 GRUB 手动按键，曾直接二进制原位修改 ISO 里的 `boot/grub/grub.cfg`（设为 `default=1`、超时 2 秒、给 `Boot system installer` 加 `finstall`），并用 7-Zip 读回确认文件内容已更新。但重启进系统后执行 `cat /proc/cmdline`，输出却是：

```text
BOOT_IMAGE=/casper/vmlinuz root=LABEL=SBROOT boot=casper initrd=/casper/initrd.gz quiet splash
```

没有 `finstall`，而且带着已被删掉的 `quiet splash`。

### 根因与启示

ISO 引导用的 BIOS 入口是 El Torito No Emulation 引导镜像（LBA 71 处的引导扇区与 `core.img`），GRUB 的实际加载配置未按预期采用修改的那份目录项配置（可能存在内嵌配置或多份配置入口）。

另外，不带 `finstall` 意味着 `initrd` 里的 `/scripts/init-bottom/sbfinstall` 脚本不会执行，`/etc/lightdm/lightdm.conf` 不会被写入自动登录配置，系统就正常停在手动登录界面。

**工程启示**：不要为了“自动化”去硬改 ISO 内部引导配置，投入产出比极低。更稳的路径是正常启动进 live 系统后，通过 shell 或 SSH **直接执行命令拉起安装器**（`sbsustart finstall gtk+`），完全掌控启动时机与参数，且每一步都有回显可验证。

---

## <span class="blue"> 受限有线网络下桥接模式拿不到 IP，改 NAT 后打通 SSH [B]

### 现象与排查

最初按手册设置“桥接网络”，虚拟机里网络图标提示 `Disconnected - you are now offline`。在 tty1 执行 `ip -o link; ip -o addr` 看到网卡名叫 **`ens33`**（不是老教程里的 `eth0`），链路状态 `UP, LOWER_UP`（物理链路正常），但没有任何 IPv4 地址。

进一步在宿主机查网络配置发现两点：

1. 宿主机有线网卡 `以太网` 是**手动配置的静态 IP** `192.0.2.128/24`（无 DHCP 服务器自动发地址）。
2. 手动给虚拟机 `ens33` 配上同网段静态 IP `192.0.2.150/24` 后，宿主机 ping 它返回“来自 192.0.2.128 的回复：无法访问目标主机”（ARP 请求拿不到回应），说明虚拟机发出的 MAC 帧被物理网络侧丢弃（典型受管交换机 MAC 绑定/端口安全策略；本节外部网段 IP 已用文档保留段 `192.0.2.x` 脱敏替换）。

### 最终解法

将虚拟机网卡连接方式改为 **NAT**（`ethernet0.connectionType = "nat"`），重启后虚拟机通过 VMware 自带 NAT DHCP 自动拿到 `192.168.31.132/24`（NAT 网关 `192.168.31.2`，`VMnet8` 网段），宿主机可直接访问该 IP 并连通 22 端口（SSH）。

**后续使用边界**：NAT 模式方便宿主访问外网、SSH 与本地编译，但开发板不在 NAT 网段里。后续做 E.1.4 开发板 TFTP/NFS 挂载时，需在虚拟机中增加一块面向板卡网段的网卡（或配置桥接/静态 IP 直连方案），具体以《03【正点原子】I.MX6U网络环境TFTP&NFS搭建手册》和 E.1.4 实测为准。

### 附带小坑：NAT 租约 30 分钟到期导致安装中途 SSH 超时

安装进行到一半时，监控脚本里的 SSH 突然全部超时（约 16:17 之后），容易误以为安装卡死。查 `vmnetdhcp.leases` 发现虚拟机租约 `ends 07:59:30`（UTC），到期后未续租成功（安装高峰期后台 `dhclient` 未及时完成续约）。

通过**宿主机侧指标**确认安装其实完全正常：10 秒内精简磁盘 `alientek.vmdk` 文件大小增长了 **290 MB**（写入速率约 29 MB/s），同时 VNC 截图进度条从 38% 涨到 39%。**结论：安装期监控进度不要只依赖虚拟机网络/SSH，优先看宿主机 VMDK 文件增长 + VNC 画面。**

---

## <span class="blue"> 远程自动化排障：Windows 模拟键鼠失效，内置 VNC 与 SSH 才是真通道 [B]

当虚拟机卡在 GUI 界面、又想从宿主机脚本自动化操作时，本次先后踩通了三个层次的工具边界，这套经验对后续无头调试嵌入式环境很实用。

### 1. `vmrun` VIX 接口：能列进程不等于能执行命令和传文件

在 live 系统（open-vm-tools `10.3.10`）上实测 `vmrun` 行为不一致：

- 用 `-gu alientek -gp 0` 执行 `listProcessesInGuest` **能成功**（正确密码报错为“Invalid user name or password”，密码 `0` 时不报密码错误，据此确认了密码）。
- 但 `runProgramInGuest`（如执行 `/usr/bin/touch`）报 `Error: 未找到文件`，`CopyFileFromGuestToHost` 报 `Error: 文件名无效`，`fileExistsInGuest` 对 `/etc/hostname` 也误报 `The file does not exist.`。
- 用 `-gu root` 尝试密码 `0`、空密码、`root` 等均提示密码无效。
- 关闭 `vmci0.present`（设为 `FALSE`）后日志出现 `Using vsocket for TCLO messaging is disabled`，进一步削弱了 Tools 的 TCLO 传输能力。排障期间不要随意关闭 `vmci0` 设备。

**结论**：该版本的 open-vm-tools 在非 root 或 live 环境下 VIX 文件与进程创建插件不可靠，不适合拿来往虚拟机里传命令；读 `vmware.log` 状态可以，干活换 SSH 或 VNC。

### 2. Windows 模拟键鼠（`SendInput` / `keybd_event`）：被 VMware MKS 安全机制过滤

用 Python `ctypes` 调 Windows `SendInput`、`keybd_event` 发送键盘鼠标时遇到两个问题：

- VMware MKS 的低层键鼠钩子对带注入标记（`LLMHF_INJECTED`）的合成输入做了拦截，点击落在虚拟机窗口上也不会触发“捕获键鼠”（窗口底部状态栏始终停留在“请在虚拟机内部单击”）。
- 脚本截图时没注意 DPI 缩放与窗口遮挡，点击坐标落到了虚拟机窗口外，还曾把按键泄漏到后台其他软件窗口。**严禁在未校验鼠标落点所属窗口句柄（`WindowFromPoint`）的情况下向桌面盲发按键**，避免误操作聊天或终端软件。

### 3. 推荐方案：VMware 内置 VNC（底层硬件注入）+ SSH（稳定文本通道）

**内置 VNC 方案**（本次最稳定可靠的 GUI 操作手段）：在虚拟机**关机状态**下向 `.vmx` 追加以下三行（只绑定本机回环地址，不对外部局域网暴露端口）：

```ini
remotedisplay.vnc.enabled = "TRUE"
remotedisplay.vnc.port = "5900"
remotedisplay.vnc.ip = "127.0.0.1"
```

开机后用 Python socket 按 RFB 3.8 协议连接 `127.0.0.1:5900` 即可：

- 直接读取虚拟机原生帧缓冲画面（不依赖 Windows 桌面是否被微信/通知栏遮挡，不受 DPI 缩放影响）。
- 发送 `KeyEvent` / `PointerEvent` 直接作用于**虚拟机内部虚拟键盘鼠标硬件**，不经过 Windows MKS 低层注入过滤，100% 被 GRUB、登录器和 GTK 安装器接收。
- 输入大写字母或 `|`、`/` 等组合符号时，RFB 客户端要**显式发送 Shift 按下、字符、Shift 抬起**，否则接收端只按基础键码处理（本次实测 `grep -E` 被输入成 `grep -e`、`|` 变成 `\`，后来补齐 Shift 逻辑后完全正常）。

**SSH（paramiko）方案**（命令执行与文件传输首选）：只要在 tty1 或图形终端里把 `ssh` 服务启起来并确保 IP 可达，用 Python `paramiko` 的 `exec_command` / `sftp` 即可高速执行命令、读取日志、传 C 源码文件，比看终端截图快且零乱码。若 SSH 在纯文本阶段不方便敲密码，可先通过 VNC 发送 `Ctrl+Alt+F1` 进 tty1 完成一次性配置。

---

## <span class="blue"> 关机方式选择：软关机卡死，硬关机秒级生效 [B]

安装完成后执行 `vmrun stop alientek.vmx soft`（软关机），命令**挂起超过 10 分钟直至超时被杀**，后续编辑 `.vmx` 与重启步骤都没执行到。

原因：`soft` 模式依赖 VMware Tools 的 ACPI/关机 RPC 响应；当时 live 会话 VIX/TCLO 已不稳定，软关机请求发出去后没有完成回调。

正确做法：优先使用带超时保护的 **`vmrun stop <vmx路径> hard`**（本次每次执行均约 2～5 秒正常退出，exit code 0），关机后删除残留的 `.lck` 目录（若仍有）再编辑 `.vmx` 并重新 `vmrun start`。

注意普通非管理员权限下直接 `Stop-Process` 强杀 `vmware-vmx` 会报“拒绝访问”（虚拟机进程以更高权限运行），走 `vmrun` 调用系统服务更可靠。另外编辑 `.vmx` 必须在**确认虚拟机已关机后**进行，否则 VMware 关机时会用内存中的旧配置覆盖磁盘上的 `.vmx`。

---

## <span class="blue"> 小结与本机完整环境快照 [B]

本次踩坑集中暴露三类共性问题：① **菜单与安装器的特殊交互语义**（Tab 进编辑态、应用箭头才点亮 Next、数据导入勾选项）；② **虚拟化宿主环境约束**（HVCI 使 VMware 走 ULM、光驱 14 GB squashfs 加载慢、外部交换机 MAC 限制）；③ **远程自动化通道能力边界**（VIX 非 root 文件操作失效、MKS 拦截合成键鼠，而内置 VNC 与 SSH 稳定）。

本机（环境 A）最终环境快照（已逐项实测确认；环境 B 快照见 [E.1.2.3](E.1.2.3_环境A与环境B双机部署完整记录.md)）：

| 项目 | 实测值 |
|---|---|
| 宿主机 CPU / 内存 | 20 逻辑核 / 31.7 GB 内存，C/D/E 均位于同一 NVMe SSD（NTFS） |
| VMware 版本与运行模式 | Workstation Pro 17.6.1 build-24319023；因 Hyper-V/HVCI 开启运行于 `Monitor Mode: ULM` |
| 虚拟机关键 `.vmx` 设置 | `guestOS="ubuntu-64"`，`firmware="bios"`，`numvcpus="4"`，`memsize="8192"`，`mks.enable3d="FALSE"`，SATA 硬盘 `/dev/sda`，内置 VNC 仅绑 `127.0.0.1:5900` |
| 虚拟机目录 / ISO 路径 | `E:\VM\alientek\alientek.vmx`；ISO `E:\VM\iso\ubuntu16_imx6ull.iso`（`startConnected="FALSE"`，`bios.bootOrder="hdd"`） |
| 系统版本 / 账号 | Ubuntu 16.04.7 LTS（主机名 `ubuntu16`）；`alientek` / 密码 `0`；root 密码未设 |
| 磁盘占用 | `/dev/sda1` 总计 118 GB，已用约 36 GB，可用约 77 GB |
| 网络 / SSH | NAT 模式，接口 `ens33`，IP `192.168.31.132`（DHCP）；`ssh` 服务已启动并 `systemctl enable ssh` |
| 教程交叉编译器 | `/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin/arm-linux-gnueabihf-gcc`，GCC 4.9.4（已在默认 PATH） |
| 出厂交叉编译器 | `source /opt/fsl-imx-x11/4.1.15-2.1.0/environment-setup-cortexa7hf-neon-poky-linux-gnueabi` 后 `arm-poky-linux-gnueabi-gcc` 为 GCC 5.3.0 |
| Qt Creator | `/opt/Qt5.12.9/Tools/QtCreator/bin/qtcreator.sh` |
| TFTP / NFS | `~/linux/tftp`（`tftpd-hpa` active）、`~/linux/nfs`（`nfs-kernel-server` active） |
| 工作目录约定 | `/home/alientek/robot_work` |
