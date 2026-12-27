# E.1 附录：从零部署与首次接线全程实录

> 阶段 0 · 全程复盘实录 | 记录跨度：2026-12-26 17:48 ～ 2026-12-27 13:20 | 目标：由我（Kimi）以第一人称按真实时间顺序还原「面对什么现象、怎么查资料、怎么定位、为什么换方案、用什么判据验收」，供隔月复盘或换机重做时照着思路走

## <span class="blue"> 本节导读

项目其他页面各有分工：[E.1.1](E.1.1_板卡选型与硬件清点.md) 管硬件选型与采购，[E.1.2.1](E.1.2_最小资料集与开发环境准备/E.1.2.1_虚拟机安装与交叉编译实测.md) 管标准安装步骤，[E.1.2.2](E.1.2_最小资料集与开发环境准备/E.1.2.2_部署踩坑实录与排障方法.md) 管按主题归纳的坑，[E.1.2.3](E.1.2_最小资料集与开发环境准备/E.1.2.3_环境A与环境B双机部署完整记录.md) 管环境 A 与环境 B 的参数对照。

那些页面偏「手册体」，读完知道正确步骤是什么，但不容易看出**我当时在现场是怎么一步步摸到答案的**：下载四次被限速后为什么改去网盘找安装包？脚本明明报了 `EOFError`，为什么检查完反而敢继续用那个 ISO？串口 `COM7` 都识别出来了，为什么敲回车一个字节都没有？明明链路灯是绿的、速率 100 Mbps，为什么我说开发板网络还没通？

这篇就由我（Kimi）自己来复盘这两天的每一步。当时怎么动手、怎么试错、哪条路走死了果断回滚，都按原样保留，并在后面提炼三条可迁移的方法：**怎么找资料与验真、怎么确定器件位置、怎么分层确认网络**。想自己重新找资料下载或换机折腾时，文中关键位置都放了可点击链接，最后还有一张[资料与工具链接速查表](#资料与工具链接速查自助折腾备查-b)。

**脱敏口径**（与 [E.1.2.3](E.1.2_最小资料集与开发环境准备/E.1.2.3_环境A与环境B双机部署完整记录.md) 一致）：两台机器统一称「环境 A」与「环境 B」，不出现宿主机名、个人系统账号、使用场所归属和外部物理网络的真实 IP；外部静态 IP 以 RFC 5737 保留段 `192.0.2.x` 代替，文中保留的 `192.168.31.x`、`192.168.139.x`、`192.168.190.x` 均为本机 VMware 内部虚拟网段地址。

本节覆盖：两天全过程时间轴与完成度总览、12-26 从资料核对到夜间安装与交叉编译实测、12-27 恢复虚拟网络与文档沉淀、MobaXterm 安装与 DNS 绕过下载、开发板首次接线与 USB 网卡检查、USB 网卡直通虚拟机的试错回滚、网络四层诊断、串口从找线材到定位 `JP5` 跳线帽的全程、采购与等待期预验收、三条方法论与资料链接速查、到货后执行清单。

---

## <span class="blue"> 全程时间轴与当前完成度总览 [B]

下表是全篇的索引。读每一节时建议先看「当时的现象」，再看我为什么改方案，最后看「验收证据」。

| 时间段 | 主线任务 | 关键现象或转折 | 我的决策与最终结果 |
|---|---|---|---|
| 12-26 17:48～18:40 | 接手环境与摸清资料 | 资料在 `E:\BaiduNetdiskDownload`，套着三层同名文件夹；宿主开着 VBS/Hyper-V | 对齐 E.1.2.1 已验证配置，先查宿主机硬件与虚拟化状态再动手 |
| 12-26 22:39～22:45 | 解压 F 盘定制 ISO | Python 流式解压脚本报 `EOFError` 退出，但文件大小已达标 | 不盲目重跑，用分卷 CRC32、ISO 卷描述符和大小三重校验确认完整 |
| 12-26 22:41～23:08 | 下载并安装 VMware | 在线下载四次被限速至约 0.3 MB/s | 先装本地 17.0.0 保底，同时改走百度网盘取 17.6.4 并静默升级；哈希与 Broadcom 签名双验真，重启后确认 17.6.4 |
| 12-26 23:10～00:56 | 创建虚拟机并装 Systemback | 无头模式启动导致桌面看不到窗口；夜间无人值守怕睡眠和弹窗 | 内置 VNC 控制安装器，加防睡眠守护、关前端弹窗，全自动监控 86.8 分钟完成并切硬盘启动 |
| 12-27 00:56～01:42 | 交叉编译验证与 SSH 卡点 | 自动等 SSH 超时退出；网卡名是 `enp0s18`；VNC 长串打字堵队列 | 改用 `vmcli MKS` 原生注入编出 ARM 程序（BuildID 与环境 A 一致），写入 `enp0s18` DHCP 配置 |
| 12-27 09:31～09:42 | 恢复宿主机虚拟网络 | VMnet8 缺失；同步点击死在模态确认框；桥接安装被模拟器驱动卡死 | `InstallBridge=0` 跳过桥接、临时禁 TAP、`PostMessage` 异步点击，48 秒恢复，SSH 与全套编译验收通过 |
| 12-27 09:44～10:25 | 沉淀文档与脱敏 | 新建 E.1.2.3 双机对照文档；随后做隐私脱敏去除场所词、账号与真实外部 IP | 补齐截图与拓扑图，更新导航，静态检查 0 警告、严格构建通过 |
| 12-27 10:49～10:55 | 安装 MobaXterm | 服务端抓取失败；下载域被本机 DNS 解析失败 | 本机 `curl` 取[官网](https://mobaxterm.mobatek.net/download.html){: target="_blank"} v26.7 直链，`nslookup` 公共 DNS 查 IP 加 `curl --resolve` 下载，MSI 静默安装成功 |
| 12-27 10:50～11:05 | 开发板首次接 USB 网卡 | 蓝灯亮但 4.3 寸屏全黑；USB 网卡 100 Mbps Up 却无开发板报文 | 核对官方布局图确认插的是 `ENET2`（`eth0`）；直通虚拟机失败后回滚；网卡留 Windows 配 `192.168.10.200` |
| 12-27 11:05～11:25 | 找到并接通串口 USB | 系统里只有蓝牙串口；两次换线电脑端零 USB 事件；查明旧线是 Micro-USB | 用 USB 热插拔监控与系统日志定位到物理数据未通，换正确 Type-C 数据线后秒出 `CH340 COM7` |
| 12-27 11:25～13:20 | 定位串口零回显根因 | `COM7` 打开正常但发回车返回 0 字节 | 放大实拍 + 查原理图 + 对照官方布局图，确认 `JP5` 跳线帽缺失；补齐配件采购，完成虚拟机 NFS/TFTP 预验收 |

**当前完成度一句话总结**：PC 端（VMware、Ubuntu 虚拟机、两套交叉编译器、SSH、NFS/TFTP 服务端、MobaXterm）已经 100% 闭环可用；开发板端已经上电、网线插在正确的 `ENET2` 口并协商 100M、`USB_TTL` 已识别出 `COM7`，**只差 `JP5` 串口跳线帽到货插上**即可进系统配 IP 完成最后闭环。

---

## <span class="blue"> 第一天（12-26）：资料核对、VMware 拉锯与夜间安装 [B]

### 1. 接手现场与摸清底数（17:48～18:40）

傍晚切到环境 B 开始部署虚拟机，安装资料已经提前下载在 `E:\BaiduNetdiskDownload`。我没有一上来就双击安装器，而是先并行读取了项目规则、E 篇 README 和 E.1.2 下的安装手册与踩坑实录，避免把环境 A 的经验结论生搬过来。

摸底后，我拿到了四个影响后续方案的关键事实：

- **硬件与系统**：Core i9-13900H（20 逻辑核）/ 16 GB 物理内存 / Windows 11 家庭中文版 build 26300。
- **虚拟化共存环境**：系统里已检测到 Hypervisor 运行（`VirtualizationBasedSecurityStatus = 2`，即 VBS/HVCI 内核隔离开启），这意味着 VMware 会走 `ULM` 兼容模式而非独占虚拟化，安装慢、图形初始化慢属于正常物理现象，后面不能误判死机。
- **第三方网络驱动干扰源**：系统里常驻一块 `TAP-Windows Adapter V9` 网卡，后续核查驱动时还有雷电与 MuMu 模拟器内核驱动。这条信息当时先记下，第二天早上恢复网络时成为关键根因。
- **资料目录结构**：A 盘和 F 盘压缩包都在 `E:\BaiduNetdiskDownload` 下，但都套着**三层同名文件夹**（例如 F 盘真正 zip 在第三层目录里，大小 `13,909,712,672` 字节）。F 盘不是解压即用的 `.vmx`，而是分卷压缩的 Systemback 定制 ISO（官方资料页目前把这类预装虚拟机镜像归在「虚拟机链接」一栏，最新入口与提取码见后文速查表）。

### 2. F 盘 ISO 解压：脚本报 `EOFError`，产物却是完整的（22:39～22:45）

为了不在磁盘上多放一个约 4.5 GB 的中间 `.xz` 文件，我写了 `extract_iso.py` 直接用 Python `zipfile` 依次读取 zip 内的 `ubuntu16_imx6ull.iso.xz.001`～`.004`，用同一个 `lzma.LZMADecompressor` 边读边解压写入 `E:\VM\iso\ubuntu16_imx6ull.iso`。

脚本运行到第 4 个分卷时抛出异常退出：

```text
[191.1s] Finished part 3, out size=13275686199
[191.1s] Reading .../ubuntu16_imx6ull.iso.xz.004 ...
Traceback (most recent call last):
  File "E:\Mylibary\Embedded_Knowledge_System_V2026\tmp\vm_deploy\extract_iso.py", line 22, in <module>
    out.write(dec.decompress(b""))
EOFError: Already at end of stream
```

当时如果只看任务失败状态，很容易以为「下载的分卷坏了」或「磁盘满了」然后删掉重解压。但我实际分层核查后发现：

1. **磁盘上输出文件大小已经是 `14,330,517,504` 字节**，与预期字节数完全一致（第 1～3 分卷解出 `13,275,686,199` 字节，第 4 分卷已把剩余约 1.05 GB 写完）。
2. 根因是 `lzma` 库语义：xz 流内部数据已消费到流末尾时，`LZMADecompressor` 进入 `eof=True` 状态；此时循环若未检查 `dec.eof` 仍调用 `decompress(b"")`，库会直接抛 `EOFError`。也就是说**异常发生在全部字节写出之后的收尾循环里，而不是数据写到一半断了**。
3. 为了把「应该完整」变成「验证完整」，我补做了三项独立校验并全部通过：
   - 单独读取第 4 个分卷直至 zip 结束，核对 zip CRC32：`part4 bytes read: 1030854776 CRC match ok`。
   - 读取 ISO 固定偏移 `0x8000` 处的 ISO9660 主卷描述符（PVD）：`type=1, id=b'CD001', ver=1` 有效，且描述符自报的卷空间容量换算后正好是 `14,330,517,504` 字节。
   - 检查最后一个 2048 字节扇区的非零字节数为 `0`（ISO 尾部补零填充正常）。

> 💡 工具脚本报错不等于产物损坏。<BR>
> 尤其是流式处理大文件，异常可能发生在末尾收尾、关闭流或重复读取空缓冲阶段。正确动作是先核对产物尺寸、文件格式头和底层 CRC 校验，确认无损后直接继续用，而不是无意义地花十分钟重跑一遍。

### 3. VMware 下载限速与版本路线拉锯（22:41～23:08）

既然以后还要长期维护这套环境，我决定优先装新版 **VMware Workstation Pro 17.6.4**（Build 24832109，个人使用免费、无需序列号；版本修复说明见官方 [17.6.4 Release Notes](https://techdocs.broadcom.com/us/en/vmware-cis/desktop-hypervisors/workstation-pro/17-0/release-notes/vmware-workstation-1764-pro-release-notes.html){: target="_blank"}），而不是 A 盘自带的 `VMware-workstation-full-17.0.0-20800274.exe`。

17.6.4 的正统下载入口在博通收购后的 [Broadcom 官方支持门户下载页](https://support.broadcom.com/group/ecx/productdownloads?subfamily=VMware%20Workstation%20Pro&freeDownloads=true){: target="_blank"}（需浏览器登录 Broadcom 账号后搜索下载，裸 `curl` 请求会返回 403 反爬拦截，属正常现象）。当晚我为了省掉登录和网页跳转，连续尝试了四种免登录在线下载策略，结果都没跑通：

1. **直连 GitHub 第三方归档镜像下载**：我用的是社区维护的版本归档仓库 [201853910/VMwareWorkstation](https://github.com/201853910/VMwareWorkstation){: target="_blank"}（非官方仓库，仅作镜像渠道），直连一分多钟只下了几百 KB（`778,240` 字节左右），我主动终止（22:41:15）。
2. **通过加速代理单线程完整下载**：代理前缀拼 GitHub 链接后被限速到约 **0.3 MB/s**（317～316 KB/s），估算 425 MB 要跑 22 分钟，22:42:21 我终止了下载。
3. **12 线程长分段并发下载**：我自己写脚本开 12 段并发拉，聚合速度仍只有约 **290 KB/s**（总速度按客户端 IP 被限流，单加线程不提速），22:45:15 终止长连接策略。
4. **4 MB 小块 20 线程并发补全**：跑了 457 秒仍未补完，22:53:17 我主动止损。期间远程会话还两次出现「网络连接失败」的断开抖动。

**我的转折决策**：与其继续在镜像源下载上死磕，不如双轨并行。

- **本地保底**：22:52 我用 `bootstrap_local_17.ps1` 通过 DISM 启用 `HypervisorPlatform` 与 `VirtualMachinePlatform`（`HypervisorPlatform` 返回码 `3010`，含义为「功能已启用，需重启生效」）；22:53 先静默安装本地 A 盘提取出的 **VMware 17.0.0**（安装器退出码 `0`，`vmnat.exe`、`vmnetcfg.exe` 等程序文件落盘成功）。
- **换源取包**：22:53:46 我调整策略，改用现成的百度网盘渠道找 `VMware-workstation-full-17.6.4-24832109.exe` 同名官方包（免去网页登录与外网限速）。换源后下载立刻顺畅，22:57 文件落盘到 `E:\BaiduNetdiskDownload\VMware-workstation-full-17.6.4-24832109.exe`。网盘里分享杂、改名包多，**从网盘拿安装包时认准文件名没用，必须验指纹**。

17.6.4 落盘后，我第一件事就是做**验真**，确认不是改名包或被二次打包的安装器：

| 校验项 | 期望值（官方公布） | 实测结果 |
|---|---|---|
| 文件大小 | 425,426,160 字节 | 425,426,160 字节 |
| MD5 | `b387e0a655798ba356d9a7331d98851a` | 一致（`match=True`） |
| SHA1 | `19403341df07a01497f507c02c53eaecad8127b7` | 一致（`match=True`） |
| Windows 数字签名 | 应为有效 VMware/Broadcom 签名 | `Get-AuthenticodeSignature` 返回 `Status: Valid`，签名者 `CN=Broadcom Inc`（VMware 已归属博通） |

以后自己找安装包时，只要对得上上面这组哈希并且签名 `Valid`，从哪个渠道下载都放心；对不上就直接删掉换包。

**安装与升级过程**：17.0.0 首次安装时虚拟网络工具 `vnetlib64` 曾发生卡死，我于 22:58 清理了卡死的 `vnetlib64` 进程（`cancel_17.log` 记录 `Stopping hung vnetlib64 PID=15680`）。随后 22:59 用 `upgrade_1764.ps1` 对刚下好的 17.6.4 执行静默升级（`/s /v"/qn EULAS_AGREED=1 AUTOSOFTWAREUPDATE=0 DATACOLLECTION=0 REBOOT=ReallySuppress"`），升级日志停在 `Starting 17.6.4 upgrade...`，虚拟网络配置阶段未能顺滑完成。

完成 Windows 功能启用后的离线重启在 23:07～23:08 进行，23:08 系统恢复在线。我的自动脚本等待 `msiserver` 空闲后检查注册表，确认 17.6.4 其实已经注册成功：

```text
Current installed VMware version before upgrade: 17.6.4
17.6.4 already installed, skipping installer
exitcode=0 version=17.6.4
```

> ⚠️ 这个「软件本体装上了、虚拟网络没配置好」的状态，是我当晚埋下的隐患。<BR>
> 安装阶段 `vnetlib64` 卡死导致 VMware 主程序已注册，但部分虚拟网卡与网络服务没有完整生成。它直接导致了凌晨「客户机网卡配置改对了仍拿不到 IP」以及第二天上午「VMnet8 缺失、需要还原默认网络」的问题。复盘这段时，要把两件事串起来看，不要当成两个孤立故障。

### 4. 创建虚拟机与 Systemback 夜间安装（23:10～00:56）

VMware 17.6.4 就位后，我按 E.1.2.1 已验证的参数创建虚拟机（`.vmx` 位于 `E:\VM\alientek\alientek.vmx`）：

- BIOS 固件、4 vCPU、8192 MB 内存、120 GB SATA 精简磁盘、关闭 3D 加速（`mks.enable3d = "FALSE"`，在 ULM 模式下比开 3D 更稳）。
- 光驱挂载 `E:\VM\iso\ubuntu16_imx6ull.iso`，网卡 NAT。
- 通过 `vmrun start ... nogui` 以**无头（后台）方式**启动。

23:10～23:13 我通过自写的 Python RFB 客户端（内置 VNC，绑定 `127.0.0.1:5900`）接管画面，向 GRUB 菜单发 ↓ 键选中第 2 项 `Boot system installer` 回车进入安装系统，并在 live 系统中拉起 Systemback。<BR>中间有个小插曲：第一次 VNC 截图报 `ValueError: cannot write empty image`，原因是帧缓冲尺寸尚未就绪，我稍后重试即恢复，不影响安装。

23:19～23:23 我自动化完成了 Systemback（原项目主页见 [Launchpad](https://launchpad.net/systemback){: target="_blank"}，2016 年后停更，Ubuntu 16.04 老 PPA 为 `ppa:nemh/systemback`，F 盘镜像里已预装所以不用自己配源）分区页四要素，每步截图存档在 `E:\VM\`：

- 账号设为全小写 `alientek`、密码 `0`、主机名 `ubuntu16`。
- 在 `/dev/sda` 上建立 `ext4` 分区，挂载点选 `/`。
- **勾选 `Transfer user configuration and data files`**（这一步漏勾会装出一个干净但缺预装工具链的普通 Ubuntu，是正点原子镜像最关键的选项）。
- GRUB 安装盘选 `/dev/sda`，点击绿色箭头把改动应用，确认 `Next` 按钮可用后开始安装。

23:23 分区的关键状态实拍如下（分区表显示 `/dev/sda1` 120 GiB、`ext4`、挂载点 `/`，左下角数据迁移选项已勾选，GRUB 指向 `/dev/sda`）：

![Systemback 分区与数据迁移勾选完成实拍](images/e1_appendix_sb_partition_applied.png)

**23:24～23:29 的无人值守准备**，是我觉得这一段最值得复盘的动作配合：

1. **23:24 排查「桌面看不到 VMware 窗口」**：虚拟机在后台其实跑得好好的、已经开始安装，但桌面上看不到图形窗口。我一看进程参数就明白了：刚才是用 `vmrun start ... nogui` 无头启动的，`vmware.exe` 图形前端没被拉到前台。我先用 `activate_vmware.ps1` 激活窗口确认安装画面正常。
2. **23:26 转向彻底无人值守**：考虑到现在才开始系统安装、预计要跑一到两个小时，夜间绝不能让笔记本睡眠或确认弹窗把流程卡住。23:27 我落盘并执行了两个脚本：
   - `keep_awake.py`：调用 `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` 阻止系统超时睡眠。
   - `close_gui_only.ps1`：只关闭 `vmware.exe` 图形前端窗口（若遇确认弹窗卡着则只结束前端进程），保留 `vmware-vmx` 后台进程继续安装，避免图形窗口确认框挂起流程。
3. **监控策略升级**：23:28 我停掉原先只做被动截图记录的监控脚本，换成 `auto_finish_install.py` 全自动收尾流水线。它不只盯 SSH（安装期网络容易假死），而是综合**宿主机 `alientek.vmdk` 文件增长量 + 安装进度条红色像素占比 + VNC 画面**三重指标判断进度。

实际安装耗时 **`86.8 min`**（从安装进度对话框出现到关闭），跟我预估的「要装挺久」基本吻合。`00:56:07` 进度对话框关闭后，流水线自动执行收尾四步且全部返回成功：

```text
[2026-12-27 00:56:07] Install progress dialog closed. vmdk=38.71GB elapsed=86.8min
[2026-12-27 00:56:09] vmrun stop hard rc=0 out=
[2026-12-27 00:56:14] Removed lock: E:\VM\alientek\alientek.vmx.lck
[2026-12-27 00:56:14] Updated .vmx: ide1:0.startConnected=FALSE, bios.bootOrder=hdd
[2026-12-27 00:56:17] vmrun start rc=0 out=
```

### 5. 深夜收尾：编出了 ARM 程序，但 SSH 死活不通（00:56～01:42）

切到硬盘启动后，虚拟机约 30 秒进入图形登录界面。但从这里开始，我的自动化流水线撞上了「通道不通」的问题。

**第一步卡点：自动启 SSH 超时**。我的脚本尝试在 tty 上用 VNC 注入登录和 `systemctl enable ssh` 命令（00:57、01:00、01:03 共三次），每次都没等到 SSH 端口连通，最终整个后台任务在 01:06:58 以超时状态失败退出。这里要区分两个事实：**安装本身在 00:56 已经成功结束**；失败的只是我「自动连 SSH 做后续验收」这一步。

**第二步定位：客户机网卡名不同**。01:08 我进系统查链路发现网卡名是 **`enp0s18`**（因 `.vmx` 里 `ethernet0.pciSlotNumber = "18"`，udev 按 PCI 槽位命名），而 `/etc/network/interfaces` 默认只有 `lo` 回环口配置，没有物理网卡 DHCP 项。我通过 VNC 用 `sudo` 追加 `auto enp0s18` 和 `iface enp0s18 inet dhcp`（命令在 01:42 实拍确认生效）。

**第三步定位：远程往 GUI 终端灌长文本不可靠**。

- 我尝试通过 VNC 一次性发送一长串验收脚本（20 多行）时，VMware 虚拟键盘输入队列发生严重积压，键事件堵在半路。当时我还一度以为 `verify_result.txt` 已生成，后来核实**该文件在客户机里根本不存在**。这件事我后来如实写进了 E.1.2.3，并在此明确更正：**判断脚本跑完必须看文件或输出结果存在，不能以「键盘事件发送成功」为准**。
- 期间我也重测了 `vmrun` VIX 文件接口（如传 `vix_test.txt`），同样表现不稳定，印证环境 A「VIX 非 root 传文件不可靠」的旧结论。

**最终突破通道**：我改用 VMware 自带的 `vmcli.exe`（MKS 模块）替代 VNC 发长文本：

- `vmcli.exe MKS captureScreenshot "<png路径>" "<vmx路径>"` 原生直出客户机画面。
- 用 Python `subprocess.run` 调 `vmcli.exe MKS sendKeySequence "<命令+\r>" "<vmx路径>"` 注入命令（参数必须是 Python 真回车 `"\r"`，且在 Git Bash 里注意 `\r` 转义）。发送后等待 `len(seq)*0.24 + 20` 秒让官方定速注入跑完再截图。

换这条通道后，我把命令拆小分批执行，编译与服务验收一次跑通。01:39～01:42 实拍确认：Linaro `4.9.4` 编译 `hello_arm` 返回 `GCC_RC=0`，产物 `BuildID` 为 `890fa405cb30362b18bb3b6e49e2bf940c67752e`（与环境 A 记录值完全一致），出厂工具链为 `GCC 5.3.0`，`nfs` 与 `tftp` 均为 `active`：

![深夜在客户机完成交叉编译与工具链验收实拍](images/e1_appendix_batch2_verify_screen.png)

此时**客户机内部**已经确认工具链和服务全部就绪，但宿主机从外部仍 SSH 不进 `192.168.139.x`，因为宿主机的 `VMnet8` 网络还没恢复。考虑到宿主机网络服务修复需要管理员权限和重启网络组件，深夜不宜贸然折腾，我把它留到第二天上午处理（防睡眠守护保持运行）。

---

## <span class="blue"> 第二天上午（12-27）：恢复网络、沉淀文档与脱敏 [B]

### 1. 「恢复网络」三轮攻坚（09:31～09:42）

09:31 我开始处理宿主机断网问题。先检查宿主机虚拟网络状态，确认症结在宿主机而不在客户机：

- `VMware Network Adapter VMnet8` 虚拟网卡缺失，`VMware DHCP Service`（`VMnetDHCP`）和 `VMware NAT Service` 状态不正常，NAT 子网无法分配 IP。
- 打开「虚拟网络编辑器」（`vmnetcfg.exe`）点「还原默认设置」，进度条长时间卡在「正在安装网络服务」或「正在安装网络适配器」。

#### 第一轮与第二轮为什么失败（09:34、09:38）

1. **09:34 第一轮（`restore_vmnet.log`）**：脚本先临时禁用了 `TAP-Windows Adapter V9`，写入 `InstallBridge=0`，然后启动 `vmnetcfg.exe` 并点「还原默认设置(&R)」。但我用的是**同步点击方式**，VMware 随后弹出模态确认框：「您的所有自定义网络设置均将丢失。确实要恢复到默认网络设置吗?」按钮方法一直不返回，脚本也就没法去点弹窗上的「是(&Y)」，形成**模态消息循环死锁**，日志停在按钮点击后再无下文。
2. **09:38 第二轮（`restore_vmnet2.log`）**：我调整为先停掉运行中的虚拟机（`Stopped VM hard`）再跑还原，并改用提权子进程点按钮，但仍卡在窗口句柄与提权进程衔接上，网络组件安装阶段依旧没能走完。

#### 第三轮一次跑通（09:39:47～09:40:35，全程约 48 秒）

最终生效的 `restore_vmnet3.ps1` 把冲突源拆干净，并彻底改成异步消息驱动：

- **避开桥接驱动**：注册表 `HKLM:\SOFTWARE\WOW6432Node\VMware, Inc.\VMnetLib` 和 `...\VMnetLib\VMnetConfig` 两处都设 `InstallBridge = 0`（DWORD）。这样「还原默认设置」时不再安装 **VMnet0 桥接驱动**，直接绕开卡死源（后台常驻的雷电 `Ld9BoxSup` 和 MuMu `MuMuNxSup` 模拟器内核驱动在绑定桥接协议时会卡住安装器）。
- **临时隔离第三方 TAP 网卡**：`finally` 块保证脚本结束前一定重新 `Enable-NetAdapter` 恢复 TAP，不影响原有 VPN 功能。
- **`PostMessage` 异步点击**：向「还原默认设置」按钮发异步 `BM_CLICK` 后脚本立即返回继续轮询，发现新弹出的确认框后向「是(&Y)」按钮再发异步点击，所以模态框弹出来也能被立刻点掉。

日志里进度对话框依次走过 `正在卸载网络组件` → `正在安装网络组件` → `正在安装网络服务` → `正在安装网络适配器` → `正在加载网络配置`，直到编辑器主窗口重新可用。随后脚本将 `VMnetDHCP` 和 `VMware NAT Service` 设为自动并启动，确认 `VMnet1`（`192.168.190.1`）和 `VMnet8`（`192.168.139.1`）均为 `Up`。

**网络闭环判据**：我读取了无需管理员权限即可查看的 `C:\ProgramData\VMware\vmnetdhcp.leases`，确认 MAC `00:0c:29:93:84:47` 租约地址为 `192.168.139.128`。接着用 `paramiko` 从宿主机 SSH 连入成功，客户机 `ping` NAT 网关 `192.168.139.2` 两包全通（约 0.4 ms）。

#### 收尾与最终验收（09:41～09:43）

我在 SSH 通道上重跑完整验收脚本，结果存为 `E:\VM\final_result.json`（`overall_pass: true`）：Linaro 4.9.4 编译 ARM ELF 成功、出厂 GCC 5.3.0 正常、目录存在、NFS/TFTP `active`、SSH 自启且 `active`、ping 网关通过。同时做了三项环境清理：

- 主动停掉昨晚一直跑到早上的防睡眠守护进程（后台任务随之收到结束通知，这是预期行为而非异常故障）。
- 检查一次性自启项 `HKCU:\...\RunOnce\AlientekVMSetup` 已被系统消费删除，保证以后重启不会自动弹脚本。
- 打开 VMware Workstation 图形窗口放到桌面上，确认 `VMnetDHCP`、NAT 服务自动运行，TAP 网卡保持启用。

### 2. 文档沉淀与隐私脱敏（09:44～10:25）

趁现场记忆最新，我新建了 [E.1.2.3 环境 A 与环境 B 双机部署完整记录](E.1.2_最小资料集与开发环境准备/E.1.2.3_环境A与环境B双机部署完整记录.md)，并补拍了现场图（用 `vmcli MKS SetGuestResolution` 固定客户机分辨率，避开窗口拉伸成超宽图后字变小的坑）。配图包括拓扑语义 SVG 和几张实拍终端图。同步更新 `mkdocs.yml` 和目录页后，静态检查与 `mkdocs build --strict` 全部通过。

随后我又做了一轮**隐私脱敏**，统一口径并整组执行（包括原有的 E.1.2.1、E.1.2.2）：

- 场所词统一改成「环境 A」「环境 B」，外部网络描述为「外部受限有线网络」「外部无线网络」（仅保留 Windows 产品名「家庭中文版」）；宿主机名与外部物理网络的真实 IP 一律不写。
- 外部物理网络静态 IP 替换为 RFC 5737 文档保留段 `192.0.2.x`，外部无线网具体 IP 直接隐去；VMware 本机 NAT 私网段保留并加说明。
- 脱敏过程中我自己还抓到一个隐蔽字符坑：Python 非原始字符串里 Windows 路径的 `\a` 被解释成响铃控制符，吃掉了 `alientek` 的首字母。以后我在脚本里拼 Windows 路径一律用原始字符串 `r"..."` 并在写完后扫描控制字符。
- 脱敏后再次跑 `mkdocs build --strict`，退出码 `0`。

---

## <span class="blue"> 第二天下午（12-27）：装 MobaXterm 与开发板首次接线诊断 [B]

### 1. 安装 MobaXterm：从旧版备选到官网最新版（10:49～10:55）

10:49 我开始装终端软件 MobaXterm，同时开发板那边也通过 USB 转 RJ45 接上了网线。

核对资料时发现有两条路：A 盘 `03、软件` 里自带 `MobaXterm_Installer_v12.3.zip`（2020 年的老版本），官网 [MobaXterm 下载页](https://mobaxterm.mobatek.net/download.html){: target="_blank"} 则提供免费个人版 Home Edition 最新版。我优先选官网新版，过程踩了三个网络与系统层面的具体坑：

1. **抓取官网页面的工具差异**：我先用内置网页抓取工具请求 `https://mobaxterm.mobatek.net/download.html`，报 `fetch failed`。改在本机 Bash 用 `curl.exe` 直连请求返回 `http_code=200`（10790 字节）。这提醒我：**服务端抓取工具不通不代表本机网络不通**。
2. **解析最新版直链**：下载页 Home Edition 按钮指向 `/download-home-edition.html`，我抓下该页拿到当时最新正式版 **MobaXterm Home Edition v26.7** 的 Installer 直链 [MobaXterm_Installer_v26.7.zip](https://download.mobatek.net/2672026112783353/MobaXterm_Installer_v26.7.zip){: target="_blank"}（官网直链带日期编码，以后版本更新可能换地址，失效时回下载页重新解析即可）。
3. **下载域名被本机 DNS 解析失败**：直接 `curl` 下载报 `curl: (6) Could not resolve host: download.mobatek.net`。这与昨晚下载镜像源时遇到的 DNS 解析失败是同类现象（宿主机常驻 TAP/VPN 类网络组件，DNS 解析存在污染或劫持）。我没去改系统全局 DNS，而是用公共 DNS 单次查 IP 再指定连接：

```powershell
# 用阿里公共 DNS 查出真实 IP（返回 46.105.198.129）
nslookup download.mobatek.net 223.5.5.5

# 仅在本次请求中指定解析结果，不修改系统 DNS 配置
curl.exe -sL --connect-timeout 15 --max-time 180 `
  --resolve download.mobatek.net:443:46.105.198.129 `
  -o MobaXterm_Installer_v26.7.zip `
  "https://download.mobatek.net/2672026112783353/MobaXterm_Installer_v26.7.zip"
```

下载返回 `http_code=200`、大小 `26,706,882` 字节。解压后得到 `MobaXterm_installer_26.7.msi` 和配套 `MobaXterm_installer.dat`（两个文件必须在同一目录）。<BR>我写成纯 ASCII 的 `.ps1` 提权执行 `msiexec /i "<msi路径>" /qn ALLUSERS=1 /norestart`，返回 `exit code: 0`，确认 `C:\Program Files (x86)\Mobatek\MobaXterm\MobaXterm.exe` 版本为 `26.7`。

> 💡 提权 PowerShell 操作的稳定配方（两天实践验证）。<BR>
> 1. 脚本一律保存为**纯 ASCII `.ps1` 文件**（含中文路径时用变量或英文转义，避免编码报错），外层用 `Start-Process powershell -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','<绝对路径>' -Verb RunAs -Wait` 启动。<BR>
> 2. **`-Verb RunAs` 不能和 `-RedirectStandardOutput` 同时使用**（会报参数集冲突错误），脚本内要记录结果请用 `Start-Transcript` 写日志文件。<BR>
> 3. 不要在 `-Command` 里嵌套多层双引号（曾触发 `The string is missing the terminator: "` 解析失败），也尽量别在 Git Bash 双引号内写 Python `"\r"`（会变成字面反斜杠+r），改用 Python 脚本文件执行。

桌面快捷方式也遇到一个小权限问题：写 `C:\Users\Public\Desktop` 公共桌面报 `UnauthorizedAccessException`，我改写到本机登录桌面 `[Environment]::GetFolderPath('Desktop')` 后成功，并启动 `MobaXterm.exe` 打开了主窗口。

顺带记录一个后续别踩的坑：我后来试过用命令行 `MobaXterm.exe -newtab 'serial COM7 baudrate=115200'` 直接拉起串口标签页，结果它弹出版本提示框并显示 `Session closed`。<BR>查下来是该版本对这条 CLI 串口语法的解析与预期不符。**以后串口连接直接点 MobaXterm 界面的 `Session -> Serial` 选 `COM7`、波特率填 `115200` 最稳**，或者用后文第 6 节用的 pyserial 测试方式，别用那条命令行参数。

### 2. 开发板首次接 USB 网卡：链路灯亮不等于网络通（10:50～11:05）

先看当时的首次接线实拍（如下图所示），我按「硬件清点 → 电气状态」的顺序读图：

![开发板首次通过 USB 转 RJ45 接线实拍](images/e1_appendix_first_cabling_photo.jpg)

从照片与系统命令确认的事实：

- **板卡与供电**：底板正面丝印 `ATK-DL6Y2C`，核心板蓝灯与电源蓝灯亮起（说明已正常上电），4.3 寸 RGB 屏排线接着但**屏幕处于全黑状态**。
- **USB 网卡识别**：Windows 识别出 **`ASIX AX88179 USB 3.0 to Gigabit Ethernet Adapter`**（接口名「以太网 3」，MAC `EC-1A-C3-1A-D0-3B`），`Status = Up`、`LinkSpeed = 100 Mbps`。因为板载 PHY 是百兆口，千兆 USB 网卡向下协商到 100M 完全正常，说明 **USB 网卡到开发板网口的物理层链路已建立**。
- **但 IP 与二层报文都不在**：这块 USB 网卡 IPv4 地址是自动私有地址 `169.254.139.103/16`（Windows APIPA 兜底地址，说明它发 DHCP 请求也没收到回应），`Get-NetNeighbor` 在该接口上没有任何非组播的真实 MAC 邻居。

接着我去查官方手册核对网口身份与出厂网络逻辑，不凭印象猜 IP：

- **手册页码定位**：用 `pypdf` 在《01【正点原子】I.MX6U用户快速体验V2.8.pdf》全文搜 `3.11` / `eth1` 命中第 47 页「3.11 网口测试」，原文写明：**`ALPHA 开发板有 eth0 和 eth1 两路百兆网卡。eth0 对应底板上 ENET2，eth1 对应底板上 ENET1`**。而手册 1.4、1.5 节直连教程都建议接 **`ENET2`**（即 `eth0`）。
- **默认 IP 机制**：第 120 页「5.5 如何设置静态 ip」说明出厂系统网络由 **`connman`（connmand）托管、默认 DHCP 自动获取**，手动改静态 IP 前要先在 `/etc/connman/main.conf` 写 `NetworkInterfaceBlacklist` 把网卡拉黑，否则设完会被 connman 覆盖。第 35 页确认开发板 root 自动登录、无需输密码，串口波特率 `115200`（第 23 页）。
- **插口位置纠正**：第一张照片里网线插在靠 USB-A 口那一侧，按手册对表那其实是 `ENET1`（`eth1`）。拍照时板子被转了方向，靠说「左/右」很容易越说越乱，于是我改用**固定物理地标**描述并配红框标注图核对：**紧挨蓝绿色 DB9/VGA 大端子的那个网口是 `ENET2`（`eth0`），紧挨 3 个 USB-A 大口的那个是 `ENET1`（`eth1`）**。网线换到靠 DB9 的口后，我把官方 `ATK-DL6Y2C` 布局图旋转到与照片相同方向比对，确认红框里的口正是 `ENET2`，位置正确。

### 3. 插曲与试错：尝试把 USB 网卡直通给虚拟机（10:58～11:05）

当时我想：交叉编译器、NFS、TFTP 都在 Ubuntu 虚拟机里，能不能把这块 USB 网卡通过 VMware USB 直通直接挂进虚拟机，让开发板直接跟虚拟机通信，连桥接都不用配？我做了一次完整实验，过程与回退如下：

1. **自动连接现象**：查 USB PnP 设备时发现有一个 `VMware USB Device`（`VID_0E0F&PID_0001`），序列号正好对应 ASIX 网卡 MAC，`vmware.log` 里该设备反复出现 `disconnected:1` 后又回到 Windows：说明 VMware 曾尝试自动接管这块 USB 网卡但没连进去。
2. **命令行热连尝试**：查 `vmcli` 模块列表没有 USB 模块；试 `vmrun connectNamedDevice` 分别传 `"usb:0b95:1790"`、`"path:1/1/12/3"`、`"1/1/12/3"`，日志均报 `Attempting to connect nonexistent device`，确认此接口不适用于直接按这些名称热插 USB 网卡。
3. **加自动连接规则并重启**：在 `.vmx` 写入 `usb.autoConnect.device0 = "vid:0b95 pid:1790"`。第一次同时加了 `usb_xhci.present = "TRUE"`（USB 3.0 控制器），结果 VMX 启动失败：
   - 日志报 `No PCIe slot available for usb_xhci. Remove usb_xhci and try again`，随后 `Module 'DevicePowerOn' power on failed`。
   - 更棘手的是启动流程先被**模态提示框「侧信道缓解」（`msg.loader.mitigations.wsAndFusion`）卡住**：VMX 进程（`vmware-vmx`）已存在但停在 `VM not running` 状态，后续 `vmrun stop hard` 都因命令被排队（日志 `Postpone the command. VM not running`）而超时。
   - 我的解法：用 `EnumWindows` 找到弹出的 `#32770` 对话框，确认文字后向「不再显示此提示(&S)」和「确定」按钮 `PostMessageW` 异步发送 `BM_CLICK`（避免同步 SendMessage 再次死锁），关掉弹窗让旧进程退出；在 `.vmx` 加入 **`msg.autoAnswer = "TRUE"`** 自动应答提示框，并删掉 `usb_xhci` 后重新 `vmrun start ... nogui`，`Total running VMs: 1` 正常启动，SSH 恢复。
4. **硬件枚举仍不兼容**：去掉 xhci 后自动直通确实连上了 EHCI USB 2.0 端口（`vmware.log` 记录 `connected to ehci port 0`），但客户机 `lsusb` 里找不到设备，`dmesg` 明确报：
   ```text
   usb 1-1: device descriptor read/64, error 18
   usb 1-1: Invalid ep0 maxpacket: 9
   ```
   原因：AX88179B 是 SuperSpeed USB 3.0 设备，描述符中控制端点包长编码为 `9`（代表 2^9 = 512 字节），在虚拟 EHCI 路径下被按 USB 2.0 字节长度解释成 9 字节导致描述符读取失败，需要原生 xHCI 控制器处理，而这台 BIOS 传统 PCI 拓扑的虚拟机加不进 PCIe xHCI。
5. **果断回滚**：确定 USB 直通不适合这块网卡后，我执行 `vmrun stop hard`、删掉 `.vmx` 中 `usb.autoConnect` 规则（保留 `msg.autoAnswer="TRUE"` 防以后弹窗卡死），重启虚拟机确认 `Total running VMs: 1`、SSH 恢复 `192.168.139.128` 且 `enp0s18` 正常。USB 网卡回到 Windows 由系统直接驱动。

**实验结论**：回滚后虚拟机没受任何损伤，反而多固化了一条防弹窗卡死的配置 `msg.autoAnswer = "TRUE"`。这个试错过程说明：**在模拟器驱动冲突的环境里，遇到不兼容的硬件路径要及时止损回退，不要在一条路上连续叠改动**。

### 4. 网络四层排查：确定必须先走串口配 IP（11:05～11:08）

网卡回到 Windows 后，我给「以太网 3」加了直连静态 IP **`192.168.10.200/24`**（未设默认网关，保留 Wi-Fi 上网路由；该网段与手册 1.4/1.5 示例段一致，且不与 VMnet1 `192.168.190.x`、VMnet8 `192.168.139.x` 冲突）。

随后在直连链路上连续做了三层测试：

| 测试层与动作 | 实测结果 | 能得出的结论 |
|---|---|---|
| ARP 层：`ping 192.168.10.50` 与广播 ping `192.168.10.255` | 请求超时，返回「来自 192.168.10.200 的回复：无法访问目标主机」；ARP 表中对应地址为 `00-00-00-00-00-00 Unreachable` | 二层 ARP 请求无人应答，链路上没有活跃 IP 主机在该网段 |
| 邻居表：查 `169.254` 链路本地地址邻居 | 接口上除组播/广播 MAC（`01-00-5e...`、`ff-ff-ff...`）外无任何动态单播邻居 | 开发板网口没有主动发过 ARP 宣告或链路本地地址解析 |
| DHCP 层：在 Windows 用 Python 绑定 UDP `0.0.0.0:67` 起临时 DHCP 服务监听 50 秒 | 50 秒内收到 **0 个** DHCP Discover 包 | 排除了「开发板一直在要地址只是没人发 IP」的可能，证明开发板当前这个网口在内核层面没有在链路上发包 |

同时我注意到开发板**屏幕全程黑屏**这一线索：正点原子出厂系统正常启动 Linux 后一般会拉起 Qt 界面，屏幕全黑叠加网口零报文，意味着开发板当前很可能未正常进入出厂系统运行态（或停在 U-Boot / 启动异常 / 接口未 up）。这直接明确了下一步：**不能只靠网络层盲试，必须通过串口看到启动打印并登录系统敲命令**。

### 5. 串口线三连定位：怎么确认是线材问题还是口插错了（11:05～11:25）

这是当天耗时最长、也最容易让人怀疑人生的环节：板子就在那、线也插了，电脑却像没看见一样。现在回头看，价值在于我**没有靠猜，而是每一步都用系统底层指纹做二分判断**。

#### 第一步：别看见「COM 口」就以为是串口线被识别了

用 `Get-PnpDevice -Class Ports` 查串口列表，当时系统里只有 `COM3`、`COM4`、`COM5`、`COM6` 四个口，但看 `InstanceId` 前缀全是 **`BTHENUM\...`**（`Status: OK`）：

- 这 4 个口是电脑**蓝牙设备映射出来的虚拟串口**，与 USB 线没有任何关系。
- 正点原子 CH340 串口的硬件特征 `InstanceId` 应以 **`USB\VID_1A86&PID_7523`** 开头（`VID_1A86` 是沁恒 CH340 芯片的厂商 ID，`PID_7523` 是 CH340 的 USB 产品 ID）。判断「USB 转串口有没有被认出」，看 `VID_1A86` 或 FriendlyName 含 `CH340` 才算数，不能只看 Ports 列表里有没有数字。

#### 第二步：用「USB 热插拔监控 + 系统事件日志」区分「缺驱动」与「数据没通」

第一次换用一根 Type-C 线插到板子上、USB-A 端接到绿联扩展坞（ASIX USB 网卡所在的扩展坞盒）时，电脑毫无提示。我立刻做了两件事确认性质：

1. **后台热插拔监控**：我写 `usb_hotplug_watch.py` 每 1.5 秒抓一次当前在线的 `USB*` 与 `Ports` 设备 `InstanceId|FriendlyName` 快照，把相邻两次快照的新增项（ADDED）和消失项（REMOVED）带时间戳写进日志。
   - 90 秒监控窗口内，唯一抓到的事件是 `11:13:12 REMOVED` 罗技鼠标接收器（`VID_046D&PID_C099`），**没有任何新 USB 设备接入**。这反过来证明监控器本身灵敏有效（鼠标拔插立刻抓到），只是那根 Type-C 线没有触发任何 USB 枚举。
2. **Windows 系统日志佐证**：`Get-WinEvent` 查最近 15 分钟 `System` 日志中 `USB` / `Kernel-PnP` 来源的事件，结果为空。同时 `Get-PnpDevice` 中也没有 `Class = Unknown` 或新增 `Error` 状态的 USB 设备（当时唯一报 Error 的是 `ROOT\NVVHCI`，是 VMware 虚拟 USB 主控制器占位驱动，与接线无关）。

**由此确立一个关键判据**：

> 💡 「完全没有任何 USB 事件」不等于「缺串口驱动」。<BR>
> 如果 USB 的 D+/D- 数据线物理连通了电脑、芯片通电了，Windows 一定会收到设备插入中断并发起枚举；即使驱动没装，也会生成一个带感叹号的「未知设备」和 `Kernel-PnP` 安装事件。<BR>
> 当设备列表和系统事件**双双为零**时，问题一定出在物理数据通路之前：线是纯充电线（没有数据线芯）、线材接触不良、或者插的口根本没有把数据引出来（例如插到了处于 Host 模式或未启用设备态的 `USB_OTG` 口）。

#### 第三步：真相揭晓，换 Type-C 数据线后秒出 `COM7`

对照购物订单的商品截图，我把前因后果理清了：最早按安卓口习惯买的是一条 **绿联 Micro-USB 数据线**，接口是梯形 Micro-USB 头，物理上根本插不进这块 Type-C 版底板的 `USB_TTL` 口。<BR>这里我要主动认一半责任：我早期在硬件清单里沿用了旧款底板的 Micro-USB 写法，与这块 Type-C 版底板不一致，才误导了第一次买线规格（后来 E.1.1 已改正为 Type-C 数据线）。中间临时找来的线材又没走通数据，导致连续几次「插了但没反应」。

11:24 左右换上一根确认可用的 Type-C 数据线（白色线）：Type-C 端插板子丝印 `USB_TTL` 的口（靠右的那个 Type-C 调试口），USB-A 端插绿联扩展坞侧面的 USB 数据口，电脑立刻识别出：

```text
Status       : OK
FriendlyName : USB-SERIAL CH340 (COM7)
InstanceId   : USB\VID_1A86&PID_7523\6&956E9B8&0&1
```

**判据达成**：`VID_1A86&PID_7523` + `CH340` + `Status: OK` 同时满足，Windows 11 已自动联网安装好 CH340 驱动（因此不需要再装 A 盘 `03、软件` 里较老的 `CH340 SETUP.EXE`），COM 口号为 **`COM7`**。<BR>如果换台电脑插上识别成带感叹号的未知设备，去沁恒（WCH）官网下载页 [CH341SER 驱动](https://www.wch.cn/downloads/CH341SER_EXE.html){: target="_blank"} 手动安装即可（该驱动包同时支持 CH340 与 CH341 系列）。

**关于接在扩展坞上的说明**：这根串口线的 USB-A 头虽然插在外置绿联扩展坞的 USB 口上，但扩展坞 USB 上游正常连电脑（ASIX 网卡也正常工作），所以 CH340 可以稳定通过 USB Hub 枚举。使用上唯一要注意的是：别在串口通信中途拔掉扩展坞上游线，否则 `COM7` 会随之消失。

### 6. `COM7` 打开了却收 0 字节：定位到 `JP5` 跳线帽缺失（11:25～11:35）

识别出 `COM7` 后，我立即安装 [pyserial](https://pyserial.readthedocs.io/){: target="_blank"} 做串口通信测试。参数严格按手册第 23 页：`115200` 波特率、8 数据位、无校验、1 停止位、流控全关（`rtscts=False, dsrdtr=False, xonxoff=False`）。

测试结果异常干净：**打开串口成功，不发任何报错，但收到数据长度为 `0`**：

```text
sent b'\r' got len= 0 b''
sent b'root\r' got len= 0 b''
sent b'\r\n' got len= 0 b''
passive 5s bytes: 0 b''
```

#### 用「现象组合」排除无关假设

- 如果是**波特率不对**或**串口参数不对**，串口线有数据过来时通常会收到乱码字节（如 `\x00\xff\xfe` 或错位的字符），不会连续收发几次都是精确 `0` 字节。
- 如果是 **DTR/RTS 控制线电平问题**，我把 `ser.dtr = False`、`ser.rts = False` 后结果依然为 `b''`，排除流控拉死。
- 说明 **CH340 与电脑之间**正常（USB 枚举通），但 **CH340 与开发板 CPU 串口（UART1）之间**，或者 **CPU 本身串口输出**存在断点。

#### 用照片放大 + 原理图 + 官方布局图三路交叉确认

1. **放大实拍照片**：我把实拍图里 DB9 蓝绿色接口右侧的区域裁切放大，直接看到 `JP5`（旁边丝印有 `TXD` / `RXD` 字样）的 **4 根排针全是裸露金属针，一根跳线帽都没有插**。下图红框与箭头标出的就是这组空排针：

   ![JP5 串口跳线排针未插跳线帽放大实拍](images/e1_appendix_jp5_empty_pins.png)

2. **查底板原理图确认电路结构**：读取 A 盘 `02、开发板原理图/IMX6ULL_ALPHA_V2.8(底板原理图).pdf` 第 6 页（`IMX6UL_ALPHA_POWER` 中的 `USB TTL / USB OTG` 电路；注意先确认板子底板版本号，资料包里 V2.0～V2.8 原理图并存），确认了两个核心事实：
   - `CH340C` 芯片（`U18`）的 `D+`、`D-` 只连到丝印为 `USB_TTL` 的 Type-C 母座，`USB_OTG` Type-C 口直连 CPU 的 `USB_OTG1_DP/DN`，**不走 CH340**。所以插错 OTG 口绝不会出 `COM7`，反过来说能出 `COM7` 就 100% 插在了 `USB_TTL` 口上。
   - CH340 的串口收发信号要经过 **`JP5`（`USART1` 串口跳线）** 才连到 CPU 的 `UART1_TXD / UART1_RXD`。排针上不插跳线帽，`COM7` 照样能在电脑上枚举出来（因为 CH340 由板载电源供电独立工作），但数据永远到不了 CPU，这就是「有口无数据」的精确电路根因。
3. **对照官方布局图确认插法表述**：我从官方《用户快速体验》第 27 页（`p27`）提取实拍图存为 `jp5_jumper_and_tf_slot_official.jpg`，看厂家在 `JP5` 上是怎么插两个蓝色跳线帽的：**4 针排针用两个 2 针跳线帽分别短接相邻的交叉收发对**，使 CH340 的 `TXD` 接 CPU 的 `U1_RX`、CH340 的 `RXD` 接 CPU 的 `U1_TX`。

> ⚠️ 写跳线插法时的表达教训。<BR>
> 这类排针在旋转或镜像拍摄的照片里，「第几针」「横插/竖插」的数字编号很容易随观察方向理解反。所以我在文档里不写抽象的数字组合编号，而是直接嵌入官方实拍图，并写清电气关系：**把两个跳线帽插到官方图蓝帽覆盖的位置，使 `TXD ↔ U1_RX`、`RXD ↔ U1_TX` 交叉连通**。照着官方图蓝帽的位置插，最不容易出错。

同样在这张官方图上，我顺便确认了 **TF 卡槽（`P4`）的准确位置**：红色 `BOOT CFG` 拨码开关右下方，直接从板子边缘插入。这一张官方实拍图把后续串口和 TF 卡两个操作的物理位置一次性锁定。

---

## <span class="blue"> 采购决策与等待期的预验收（11:26～13:20） [B]

### 1. 按「防吃灰」原则决定买什么、什么时候买

核对采购清单时发现跳线帽确实还没买（早期清单漏了它），于是我没有趁装机上头把大件一次买齐，而是对照 E.1.1 和 E 篇路线图分成两批：

- **立即下单的阶段 0 通用小工具（约 90～150 元，全部通用不吃灰）**：`2.54mm` 间距跳线帽盒装、1 根备用 Type-C 数据线（留给 `USB_OTG` 烧录口）、32GB/64GB Class 10 TF 卡（两张闪迪卡）+ USB 读卡器、带 3.3V/5V 切换的外置 USB 转 TTL 串口模块（后面调外接 UART/舵机总线时电脑侧监听用）、杜邦线套装（以及按需准备的万用表）。
- **分阶段触发再买的大件**：
  - 阶段 1 跑通串口登录后再买 LeRobot **SO-ARM101** 单臂（飞特 STS3215 总线舵机 + 驱动板 + 独立 12V 5A 电源，约 600–900 元，机械臂电源与开发板电源分开）。
  - 阶段 1、2 跑通后再买阶段 3 AI 大脑板（二选一：**RDK X5 8GB** 约 1300 元，或 **Jetson Orin Nano Super 8GB** 约 3500 元）+ **UVC 免驱 USB 摄像头**（选 UVC 免驱 V4L2 通用款，不选依赖私有驱动的 MIPI 模组，方便跨板复用）。
  - 阶段 4 进阶 CAN 电机（达妙 DM-J4310 或大疆 M2006+C610 配 24V 电源，约 250–450 元），利用板载 TJA1050 CAN 接口练 SocketCAN。

**两张 TF 卡的分工**：卡 A 做 i.MX6ULL 的 TF 卡启动实验盘与 eMMC 救砖盘（官方脚本 `imx6mksdboot.sh` 在虚拟机里用读卡器烧写，SD 卡启动拨码 `10000010`，eMMC 启动拨码 `10100110`）；卡 B 保留备用给阶段 3 的 RDK X5（原生从 TF 卡启动系统）或 Jetson 使用。读卡器则是把系统镜像写进 TF 卡、以及重刷救砖的桥梁。

### 2. 不等快递也能做的：把虚拟机侧 E.1.4 服务端预先实测一遍

确定串口要等跳线帽后，我转头把不依赖开发板的准备工作做掉，并拿到实测证据（不是「应该配好了」，而是实际跑通）：

1. **NFS 服务端核查与真实挂载测试**：检查 `/etc/exports` 已有 `/home/alientek/linux/nfs *(rw,sync,no_root_squash)`，`exportfs -v` 已导出，虚拟机 `iptables` 默认策略 `ACCEPT` 无拦截。在虚拟机本机执行挂载 `mount -t nfs -o nfsvers=3,proto=tcp 127.0.0.1:/home/alientek/linux/nfs /tmp/nfs_test_mnt`，测试文件可见、`touch` 新建和删除文件成功，输出 `NFS_MOUNT_RW_TEST: PASS` 后正常 `umount`。
2. **TFTP 服务端真实下载测试**：核对 `/etc/default/tftpd-hpa` 的 `TFTP_DIRECTORY` 为 `/home/alientek/linux/tftp`（权限 `777`），`tftpd-hpa` 进程在监听 `:69`。用 TFTP 客户端实际拉取目录下测试文件并用 `cmp` 逐字节比对一致，输出 `TFTP_GET_TEST: PASS`。目录里原厂还预置了 `zImage` 内核与 `imx6ull-alientek-emmc.dtb` 设备树文件，后续网络加载可直接用。
3. **交叉编译产物 libc 兼容性核对**：检查出厂根文件系统目录 `~/linux/nfs/rootfs/lib`，其 C 库是 **`libc-2.19-2014.08-1-git.so`**、加载器为 `/lib/ld-linux-armhf.so.3`，与 Linaro 4.9.4 工具链的 libc 完全同代。编译出的动态程序 `readelf -V` 显示最高只需 **`GLIBC_2.4`**，`readelf -l` 确认解释器路径一致，证明编译出的普通动态程序放到开发板上可直接运行（无需强制静态链接）。
4. **预编译板端验收程序备用**：编写 `board_check.c`（调用 `uname` 打印 `sysname`、`machine`、`release`，用于证明程序确实跑在了开发板上而不是电脑上），交叉编译出动态版 `board_check_dyn` 和 `-static` 静态版 `board_check_static`：
   - 两个版本都复制到了 `~/linux/nfs/`（权限 `777`）；
   - 静态版额外复制到 `~/linux/tftp/board_check_static`。
   - 届时开发板网络一通，挂载 NFS 后直接执行 `./board_check_dyn` 就能看到 ARM 板的内核信息，作为 E.1.4/E.1.5 闭环的硬判据。

以上采购状态、修正后的 Type-C 线材说明、官方 `JP5` 跳线图与本次预验收结果，我已全部写入 [E.1.1 实战踩坑与采购记录](E.1.1_板卡选型与硬件清点.md)，并通过静态检查与全站严格构建。

---

## <span class="blue"> 三条可复用方法论提炼 [B]

把这两天我自己重复验证过的经验抽出来，以后换板子、换电脑也能直接用这三套方法。

### 1. 怎么找资料与验真：先定官方真源，再核对文件指纹

找资料最大的浪费是「搜到啥下啥」，然后花几小时排查一个本身就不完整的安装包。这两天的经验收敛成以下优先级：

1. **先认官方资料总入口，按用途分盘下载**：正点原子的资料都从官方 [资料下载中心](https://www.openedv.com/docs/index.html){: target="_blank"} 和 [i.MX6ULL 阿尔法开发板资料页](https://www.openedv.com/docs/boards/arm-linux/zdyz-i.mx6ull.html){: target="_blank"} 分发，网盘链接和提取码以那个页面最新列出的为准。资料按盘分工：**基础资料盘**装手册、驱动、交叉编译器和烧录工具源码，**虚拟机盘**只装 Systemback 定制 ISO。下载后只抓核心文件（快速体验、网络 TFTP/NFS 手册、虚拟机参考手册、常见问题汇总四本先留），其余大部头当字典按需查。
2. **手册太大时不通读，用关键词搜页码再精读局部**：用 Python [pypdf](https://pypdf.readthedocs.io/){: target="_blank"} 花十几秒扫全 PDF 页文本，列出命中关键词的页码和上下文行，再只读那几页。例如「`eth0` 对应 `ENET2`」这条反直觉规则、以及「静态 IP 要拉黑 connman」这条关键机制，都是靠页内搜索精准捞出来的。下面是我实测用过的检索小脚本：

```python
# 文件名：find_in_pdf.py（在已安装 pypdf 的 Python 环境运行）
import sys
from pypdf import PdfReader

pdf_path, keyword = sys.argv[1], sys.argv[2]
reader = PdfReader(pdf_path)
for page_no, page in enumerate(reader.pages, start=1):
    text = page.extract_text() or ""
    hits = [line.strip() for line in text.splitlines() if keyword.lower() in line.lower()]
    if hits:
        print(f"PDF page {page_no}: {hits[:5]}")
```

3. **下载文件必须过「指纹与签名」关，不信文件名**：
   - **压缩包与 ISO**：核对精确字节数（本次 F 盘 zip 为 `13,909,712,672` 字节，ISO 为 `14,330,517,504` 字节），警惕解压后同名套娃目录；大文件流式处理遇报错时补做 CRC32、ISO PVD（`0x8000` 处 `'CD001'`）检查。
   - **Windows 安装程序**：哈希（`Get-FileHash` MD5/SHA1 对官方值）加 **数字签名**（`Get-AuthenticodeSignature <exe路径>` 确认 `Status` 为 `Valid`，发行者为 VMware/Broadcom），防二次打包带捆绑软件的安装器。
4. **下载限速或 DNS 故障时的换路思路**：
   - 在线下载连续换 2～3 种策略仍限速在几百 KB/s 时，及时止损换源（本次改走百度网盘客户端取官方同名包，几分钟内完成）。多线程并发下载**总速度**上不去时说明是服务端按 IP 限流，再加线程无用。
   - 遇到 `Could not resolve host`（本机默认 DNS 解析失败），先用 `nslookup <域名> 223.5.5.5` 走公共 DNS 拿真实 IP，再用 `curl --resolve <域名>:443:<IP>` 仅对当次请求指定解析结果，不去改动系统全局 DNS 配置，零副作用。
5. **什么时候敢用比教程旧的备选，什么时候必须升级**：本地 A 盘自带 VMware 17.0.0 能先把安装流程跑起来保底，但既然要用到 Win11 新 build 环境、且后续还要长期维护，最终仍切到 17.6.4。MobaXterm 同理：A 盘 v12.3 能用但太老，官网 v26.7 同样免费（Home Edition）就直接装新版。

### 2. 怎么确定器件位置：固定地标对齐 + 官方图旋转 + 电气指纹三重验证

新手找接口最容易犯的错是拿「照片里的左边/右边/上面」去对，结果换个角度就插错。我用这套三重验证法实战避开了好几个坑：

1. **用不会移动的物理地标描述相对位置**：不用「左/右」，用固定元件做参照，例如：
   - 网口：`ENET2`（`eth0`）是**紧挨蓝绿色 DB9/VGA 大端子**的那个 RJ45；`ENET1`（`eth1`）是**紧挨 3 个 USB-A 大口**的那个 RJ45。
   - `JP5` 跳线排针：在 **DB9 旁边、纽扣电池附近**、旁边印着 `TXD / RXD`（或 `USART1`）丝印的排针（参考官方插法图蓝帽位置）。
   - TF 卡槽 `P4`：在**红色 BOOT 拨码开关右下方**的板边黑色卡槽。
2. **把官方布局图旋转到与现场照片相同的方向再对**：将官方布局图用图片工具 `rotate(180)` 等操作转到与实拍里 DB9、USB-A、电源灯相对位置一致的方向，再确认红框指认的是哪个口，彻底消除视角旋转带来的误判。
3. **插对没有，最终看「丝印 + 电气指纹」，不看插头外形**：
   - 两个 Type-C 调试口外形一模一样，但电路完全不同：`USB_TTL` 内接 `CH340C` 芯片，插到电脑必然枚举出 **`USB\VID_1A86&PID_7523`（CH340）**；`USB_OTG` 直连 CPU，走 USB 设备/主机协议栈，不经过 CH340。
   - 所以 `COM7`（带 `VID_1A86`）一出来，就用电信号证明了「这根线、这个口、这条 USB 链路」四者都是对的，不需要再纠结肉眼看的角度。同理，`JP5` 排针没插帽会导致有枚举无回显，这也属于电路拓扑给出的确定性判据。

| 器件 / 接口 | 板上固定地标位置 | 关键电气/系统属性 | 确认它对了的判据 |
|---|---|---|---|
| `ENET2`（`eth0`） | 紧挨蓝绿色 DB9 大端子的 RJ45 | 百兆网口，出厂默认主用网卡，connman 托管 DHCP | Windows 网卡协商 `100 Mbps Up`（仅代表链路通，IP 仍需配） |
| `ENET1`（`eth1`） | 紧挨 3 个 USB-A 大口的 RJ45 | 第二路百兆网口 | `ifconfig eth1`（系统内接口名为 `eth1`） |
| `USB_TTL` 调试串口 | 两个并排 Type-C 口里丝印带 `TTL` 的口（近跳线/电池地标） | 内部接 `CH340C` USB 转串口芯片 | 电脑枚举出 `USB-SERIAL CH340 (COMx)`，`InstanceId` 含 `VID_1A86` |
| `USB_OTG` 烧录口 | `USB_TTL` 旁边丝印带 `OTG` 的 Type-C 口 | 直连 CPU `USB_OTG1`，不经过 CH340 | 接 `USB_TTL` 用 `CH340` 驱动；烧录时才用 OTG 并配合对应模式/驱动 |
| `JP5` 串口跳线 | DB9 附近 `USART1` 4 针排针 | CH340 与 CPU UART1 之间的物理开关 | 两个跳线帽按官方图蓝帽位置插好，`COMx` 发回车能收到提示符回显 |
| TF 卡槽（`P4`） | 红色 BOOT 拨码开关右下方板边黑色卡槽 | 支持 SD 卡启动系统（拨码 `10000010`） | 做好系统卡后上电从卡启动，串口能读到内核启动日志 |

### 3. 怎么确认网络：自下而上四层判据，绝不跨层下结论

这两天反复出现「灯亮但不通」「服务在跑但连不上」「编出了程序但 SSH 没通」的现象，根因都是把某一层的现象当成了全网通了。网络确认必须按四层自下而上逐层过：

| 层级 | 怎么测（命令/动作） | 正常判据 | 最常见的假象与误区 |
|---|---|---|---|
| **第 1 层：物理与链路层** | 宿主机 `Get-NetAdapter` 看 `Status` 和 `LinkSpeed`；看板端网口黄绿灯 | `Status=Up`，速率符合网口规格（百兆板配千兆 USB 网卡为 `100 Mbps`） | **链路灯亮只代表 PHY 芯片握手成功**。CPU 网卡接口 DOWN、系统没启动、没配 IP 时，灯照样亮 |
| **第 2 层：二层 MAC 与 ARP** | `Get-NetNeighbor -InterfaceIndex <idx>` 或 `arp -a` 看对应接口的单播 MAC 邻居；ping 同网段 IP | 能学到对端真实 MAC（非 `00-00-00...`、非组播），ping 有真实 ICMP 回复 | ARP 表里出现「无法访问目标主机」说明二层都不通；**注意 DHCP Discover 是二层广播，不会写进 ARP 表**，所以 ARP 表空不能单独证明对方没发 DHCP |
| **第 3 层：IP 地址与 DHCP 分配** | 本机 `Get-NetIPAddress` 查 IP（区分 `169.254` 兜底地址）；必要时在链路绑 UDP 67 监听 DHCP 广播包；查租约文件 | 双方 IP 在同一网段且掩码匹配，或 DHCP 能收到 Discover 并正常 Offer/Ack | Windows 自动配出的 `169.254.x.x` 是 APIPA 兜底地址，往往意味着没拿到 DHCP 租约；在 NAT 虚拟机场景里可直接查 `vmnetdhcp.leases` 确认分配了哪个 IP |
| **第 4 层：服务与真实传输** | SSH 连 22 端口执行命令；NFS 执行 `mount` 并读写文件；TFTP 客户端真实下载并 `cmp` 比对 | 命令能返回结果、文件能挂载读写/下载比对一致 | 服务显示 `active (running)` 不等于能正常读写（路径权限不对、防火墙拦截、`iptables` DROP、NAT 外网访问不进内网都会挡）；**只有真实数据收发才算验收通过** |

另外附一条 VMware NAT 链路专用检查顺序（环境 B 已验证）：<BR>先查 `VMnetDHCP` 与 `VMware NAT Service` 是否 `Running` → 再查宿主机 `VMnet8` 网卡是否 `Up` → 再查租约文件 `C:\ProgramData\VMware\vmnetdhcp.leases` 找 IP → 再 SSH 进客户机 `ip -4 addr` 核对网卡接口名（`enp0s18` 与 `ens33` 因 PCI 槽位而异）。<BR>**宿主机 VMnet8 没起来时，在客户机里怎么改 `interfaces` 都拿不到地址**，这就是第一天深夜和第二天清晨卡点的共同本质。

---

## <span class="blue"> 资料与工具链接速查（自助折腾备查） [B]

这一节把两天里我实际查过、用过、验证过的官方入口、下载直链、网盘提取码和本地资料路径集中放在一起。以后想自己重装、换电脑或重新下资料，直接从这里找。

> 💡 链接时效提醒（2026-12-27 实测）。<BR>
> 下表链接均为我这两天实际检索或下载用过的地址，整理时在本机复核过可达性。其中博通官方门户需要在浏览器里登录账号下载（脚本裸连返回 403 是它的反爬机制，不是链接失效）；MobaXterm 直链里的数字编码会随版本更新变化，失效就回下载页重新复制最新版链接。

### 1. 正点原子开发板资料与官方社区

| 资源名称 | 链接与提取码 | 什么时候用 |
|---|---|---|
| 正点原子资料下载中心（总入口） | [openedv.com/docs/index.html](https://www.openedv.com/docs/index.html){: target="_blank"} | 换其他型号开发板时从这里找对应资料页 |
| i.MX6ULL 阿尔法（ATK-DL6Y2C）官方资料页 | [zdyz-i.mx6ull.html](https://www.openedv.com/docs/boards/arm-linux/zdyz-i.mx6ull.html){: target="_blank"} | 查最新的各资料盘网盘链接与提取码（网盘失效先看这页更新） |
| 基础资料盘（A 盘）百度网盘 | 链接：[pan.baidu.com/s/1inZtndgN-L3aVfoch2-sKA](https://pan.baidu.com/s/1inZtndgN-L3aVfoch2-sKA){: target="_blank"}；提取码：`m65i` | 补下手册、底板原理图、驱动、交叉编译器、烧录工具源码 |
| 虚拟机镜像（官方页标为 B 盘工具盘）百度网盘 | 链接：[pan.baidu.com/s/1X_sutSwtYNooaaZ9vSz9Rw](https://pan.baidu.com/s/1X_sutSwtYNooaaZ9vSz9Rw){: target="_blank"}；提取码：`phw9` | 重下预装交叉编译环境的 Systemback 定制系统镜像（本次本地 F 盘 zip 即此类定制镜像） |
| 视频 PPT 与配套笔记百度网盘 | 链接：[pan.baidu.com/s/1OP8aOYrx0hzh1dou1f3WQg](https://pan.baidu.com/s/1OP8aOYrx0hzh1dou1f3WQg){: target="_blank"}；提取码：`vyda` | 跟视频课时找课件与笔记 |
| 《Linux 之网络环境搭建篇》视频网盘 | 链接：[pan.baidu.com/s/1K_cwr2Trq2lvWlXju8bq8Q](https://pan.baidu.com/s/1K_cwr2Trq2lvWlXju8bq8Q){: target="_blank"}；提取码：`5sfw` | 后面做 E.1.4 NFS/TFTP 或网络不通时配套看 |
| 正点原子在线文档 Wiki | [wiki.alientek.com](https://wiki.alientek.com/){: target="_blank"} | 网页直接查底板 IO 分配、规格书与接口说明（不用翻大 PDF） |
| 产品讨论帖与技术答疑 | [阿尔法开发板讨论帖](https://www.openedv.com/thread-300792-1-1.html){: target="_blank"}；开源电子网论坛 [openedv.com](https://www.openedv.com/){: target="_blank"} | 网盘链接全部失效时的补档求助、官方工程师答疑 |
| 免费视频在线观看 | B 站官方号 [space.bilibili.com/394620890](https://space.bilibili.com/394620890){: target="_blank"}；原子哥平台 [yuanzige.com](https://www.yuanzige.com){: target="_blank"} | 网盘下载慢时直接在线看配套教程 |

**本地已下载资料的速查路径**（以 A 盘解压后的根目录为基准；注意本次 `E:\BaiduNetdiskDownload` 下的压缩包解压后套了三层同名外层目录，进到最里层 A 盘根目录后再按下表找）：

| 本地相对路径 | 我这次用到的关键页码与内容 |
|---|---|
| `10、用户手册\01【正点原子】I.MX6U用户快速体验V2.8.pdf` | 第 23 页串口参数（115200 8N1）、第 27 页 `JP5` 官方跳线实拍与 TF 卡槽、第 35 页 root 自动登录、第 47 页 `eth0=ENET2 / eth1=ENET1`、第 120 页 connman 黑名单与静态 IP |
| `10、用户手册\02【正点原子】I.MX6U常见问题汇总V1.3.pdf` | 出厂系统常见怪问题排查字典 |
| `10、用户手册\03【正点原子】I.MX6U网络环境TFTP&NFS搭建手册V1.3.2.pdf` | 下一步配开发板与虚拟机 NFS/TFTP 互通的参考依据 |
| `10、用户手册\04【正点原子】I.MX6U虚拟机使用参考手册V1.3.pdf` | 官方预装虚拟机使用约定 |
| `02、开发板原理图\IMX6ULL_ALPHA_V2.8(底板原理图).pdf` | 第 6 页 `USB_TTL` / `USB_OTG` / `CH340C`（U18）/ `JP5` 串口切换电路（先核对底板实物版本号，目录里 V2.0～V2.8 都有） |
| `03、软件\` 目录 | 自带 `VMware-workstation-full-17.0.0-20800274.exe`（保底安装包）、`CH340驱动(USB串口驱动)_XP_WIN7共用`（老系统备用手动驱动）、`MobaXterm_Installer_v12.3.zip`（离线兜底终端） |
| `OS Firmware\files\imx6mksdboot.sh`（在 Linux 或虚拟机内查看路径） | 官方 TF 卡系统烧录脚本，读卡器到货后用它做实验启动盘 |

### 2. VMware Workstation Pro 17.6.4 下载与验真

| 渠道 | 链接与说明 | 注意事项 |
|---|---|---|
| 博通官方支持门户（唯一官方下载入口） | [support.broadcom.com VMware Workstation Pro](https://support.broadcom.com/group/ecx/productdownloads?subfamily=VMware%20Workstation%20Pro&freeDownloads=true){: target="_blank"} | 个人使用免费；需浏览器登录 Broadcom 账号后选 17.6.4 Windows 版下载 |
| 17.6.4 官方发行说明（Release Notes） | [vmware-workstation-1764-pro-release-notes](https://techdocs.broadcom.com/us/en/vmware-cis/desktop-hypervisors/workstation-pro/17-0/release-notes/vmware-workstation-1764-pro-release-notes.html){: target="_blank"} | 查新系统兼容性、已修复问题与安全公告 |
| GitHub 第三方历史版本归档（非官方） | [201853910/VMwareWorkstation](https://github.com/201853910/VMwareWorkstation){: target="_blank"} | 收录各历史版本文件名与链接；我直连与代理均被限速，只适合当文件名索引或网盘补源线索 |
| 百度网盘渠道 | 网盘内找同名文件 `VMware-workstation-full-17.6.4-24832109.exe`（本次 22:57 落盘的同名官方包即走此渠道） | 不管从哪下，必须核对下表指纹与签名后再运行 |

**17.6.4 官方指纹核对卡**（在 PowerShell 里运行以下命令即可核对）：

```powershell
Get-FileHash ".\VMware-workstation-full-17.6.4-24832109.exe" -Algorithm MD5
Get-FileHash ".\VMware-workstation-full-17.6.4-24832109.exe" -Algorithm SHA1
Get-AuthenticodeSignature ".\VMware-workstation-full-17.6.4-24832109.exe" | Format-List Status, SignerCertificate
```

- 文件大小：`425,426,160` 字节；MD5：`b387e0a655798ba356d9a7331d98851a`；SHA1：`19403341df07a01497f507c02c53eaecad8127b7`；签名状态应为 `Valid` 且签署者为 `CN=Broadcom Inc`。

### 3. 虚拟机系统、终端与串口驱动工具

| 工具 | 官网 / 下载链接 | 备注 |
|---|---|---|
| Systemback（定制镜像安装器） | 原项目主页 [launchpad.net/systemback](https://launchpad.net/systemback){: target="_blank"} | 作者 2016 年后停更，官方 PPA `ppa:nemh/systemback` 只适配 Ubuntu 16.04 及更早版本；正点原子 ISO 已预装，自己正常用镜像装虚拟机不用单独装它 |
| MobaXterm 官方下载页 | [mobaxterm.mobatek.net/download.html](https://mobaxterm.mobatek.net/download.html){: target="_blank"} | 选免费 Home Edition；进入页面找 Installer edition（安装版） |
| MobaXterm v26.7 安装包直链（本次实测下载地址） | [MobaXterm_Installer_v26.7.zip](https://download.mobatek.net/2672026112783353/MobaXterm_Installer_v26.7.zip){: target="_blank"} | 若本机 DNS 解析失败，用 `nslookup download.mobatek.net 223.5.5.5` 查 IP 后加 `curl.exe --resolve download.mobatek.net:443:<查到的IP>` 下载 |
| CH340 / CH341 USB 串口驱动 | 沁恒官网 [CH341SER 下载页](https://www.wch.cn/downloads/CH341SER_EXE.html){: target="_blank"} | Windows 11 本次自动装好了驱动；换电脑或出现未知设备时手动装这个，装完重新插拔数据线 |
| 串口调试 Python 库 pyserial | 官方文档 [pyserial.readthedocs.io](https://pyserial.readthedocs.io/){: target="_blank"} | 安装：`python -m pip install pyserial`；我的串口自测参数为 `serial.Serial("COM7", 115200, timeout=2)` |
| PDF 关键词页码检索库 pypdf | 官方文档 [pypdf.readthedocs.io](https://pypdf.readthedocs.io/){: target="_blank"} | 安装：`python -m pip install pypdf`；配合前文 `find_in_pdf.py` 脚本快速定位手册页码 |

---

## <span class="blue"> 当前未完成项与配件到货后执行清单 [B]

> ⚠️ 以下事项截至 12-27 13:20 尚未闭环，阅读本实录时不要误认为已经全部完成。<BR>
> 1. 开发板 Linux 系统是否正常运行、`4.3` 寸屏幕为何全黑：**尚未通过串口确认**，需跳线帽插通后看串口启动日志判断。
> 2. 开发板静态 IP 配置与 SSH 登录：**未做**（目前只在 Windows 侧配好了 USB 网卡 `192.168.10.200/24`）。
> 3. 开发板访问虚拟机 NFS/TFTP 的跨网段链路：**未建**（服务端已在虚拟机内自测通过，但虚拟机当前只在 NAT 网段 `192.168.139.x` 有 IP，板卡网段 `192.168.10.x` 尚不可达虚拟机）。

### 配件到货后的四步执行顺序（建议顺序执行，每步有明确通过判据）

| 步骤 | 动作内容 | 通过判据（没通过就停在本步排查） |
|---|---|---|
| **第 1 步：恢复 JP5 串口物理通路** | 开发板先断电，按官方图蓝帽位置在 `JP5` 插 2 个跳线帽（`TXD↔U1_RX`、`RXD↔U1_TX`），重新上电 | Python `pyserial` 或 MobaXterm 打开 `COM7`（115200 8N1）发回车能收到 shell 提示符或启动日志打印 |
| **第 2 步：确认系统状态并配静态 IP** | 通过串口登录 `root`（免密），执行 `uname -a`、`ifconfig -a`、`cat /proc/partitions` 查存储与网卡状态；按手册 5.5 节把 `eth0` 加入 `connman` 黑名单并配 `192.168.10.50/24` | 串口 `ifconfig eth0` 显示 `inet addr:192.168.10.50`；Windows `ping 192.168.10.50` 连续收到回复且 ARP 表学到开发板真实 MAC |
| **第 3 步：打通虚拟机 NFS/TFTP 到板子链路** | 在 VMware 给虚拟机增加一块 Host-only（`VMnet1`）网卡，通过二层桥接/网段规划让虚拟机与 `192.168.10.0/24` 二层互通（全程不装 VMnet0 桥接驱动） | 开发板 `ping` 通虚拟机在板卡网段的 IP；挂载虚拟机 `~/linux/nfs` 后执行 `./board_check_dyn` 打印出 ARM 板 `uname` 信息；`tftp` 能下载测试文件 |
| **第 4 步：制作 TF 卡启动实验盘（可选加餐）** | 读卡器插卡 A（闪迪卡）直通给虚拟机，用官方 `imx6mksdboot.sh -device <卡设备> -flash emmc -ddrsize 512` 制作系统卡；插卡并将 BOOT 拨码拨至 `10000010` | 开发板从 TF 卡启动进系统，串口登录正常；拨回 `10100110` 能从 eMMC 原样启动，确认双启动切换无损 |

---

## <span class="blue"> 本节总结

这两天最值得留下的经验不是「最后装好了」，而是我做的几次关键判断转向：解压脚本抛 `EOFError` 时没急着重下重解，而是靠字节数和 PVD 证明产物完好；下载被按 IP 限速时没跟线程数死磕，而是换网盘源再用哈希和签名验真；USB 网卡直通虚拟机遇到 EHCI 枚举不兼容时果断回滚，没让小改动滚成环境崩溃。硬件侧也一样，链路灯亮我只认 PHY 层，`COM` 口出现我只认 USB 枚举，每一层只认它自己那一层的证据。

等跳线帽和 TF 卡到货后，按上面四步走，把「有口无回显」和「有链路无 IP」最后两个物理断点接上，整个阶段 0 的环境闭环就彻底完成了。以后想自己换机重下资料，直接翻前面的[资料与工具链接速查](#资料与工具链接速查自助折腾备查-b)。

继续阅读：标准步骤见 [E.1.2.1](E.1.2_最小资料集与开发环境准备/E.1.2.1_虚拟机安装与交叉编译实测.md)，双机参数快照见 [E.1.2.3](E.1.2_最小资料集与开发环境准备/E.1.2.3_环境A与环境B双机部署完整记录.md)，下一步标准流程见 [E.1.3 首次上电与串口登录](E.1.3_首次上电与串口登录.md)。
