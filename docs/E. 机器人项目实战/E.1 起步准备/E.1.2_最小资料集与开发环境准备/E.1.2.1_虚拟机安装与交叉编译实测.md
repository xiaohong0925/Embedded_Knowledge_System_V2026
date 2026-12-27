# E.1.2.1 虚拟机安装与交叉编译实测

> 阶段 0 · E.1.2 实操页 1 | 目标：把 F 盘镜像装进 VMware，并在安装好的 Ubuntu 里实测两套交叉编译器与 TFTP/NFS 服务

## <span class="blue"> 本节导读

本文按实际执行顺序记录 F 盘镜像从压缩包到可运行 Ubuntu 开发环境的完整过程。截图全部来自本次部署的真实虚拟机画面（本机自截图，非官方手册翻拍），命令均附带本机真实输出。

> 💡 本篇中的「本机」均指环境 A（VMware 17.6.1，网卡名 `ens33`）。环境 B（VMware 17.6.4，网卡名 `enp0s18`）的完整部署与对照记录见 [E.1.2.3](E.1.2.3_环境A与环境B双机部署完整记录.md)。

开始前确认磁盘条件：预留约 **65 GB** 可用空间（解压 ISO 约 13.3 GB，安装后虚拟硬盘文件约 36 GB 并会继续增长），文件系统为 NTFS（单文件超 4 GB，FAT32 放不下），建议放在本机固态硬盘的**纯英文路径**下。

---

## <span class="blue"> 解压合并 F 盘镜像 [B]

外层 `【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件.zip` 约 13 GB，里面并不是 `.vmx` 虚拟机，而是以下 7 项：

- `ubuntu16_imx6ull.iso.xz.001` ～ `.003`（各约 4092 MB）
- `ubuntu16_imx6ull.iso.xz.004`（约 983 MB）
- 一份 PDF 手册与系统缩略图缓存文件

这 4 个 `.xz.00x` 是**同一个 xz 压缩流按 4 GB 边界切分的结果**（受网盘单文件 4 GB 限制），合并解压后才是约 13.3 GB 的 `ubuntu16_imx6ull.iso`。官方手册推荐在 Windows 里同时选中 4 个文件用 7-Zip 解压（手册第 8 页与第 59 页）；若使用命令行，也可直接流式合并并一步解压（同时省去中间 13 GB 的 `.xz` 落盘）。

以下脚本用于将外层 zip 内 4 个分卷直接流式拼接解压为 ISO（完整可运行示例，来源：本次部署实测脚本）：

```python
# 文件名：extract_iso.py（Windows Python 3 直接运行，自动校验 zip CRC32）
import zipfile, lzma

zip_path = r"E:\BaiduNetdiskDownload\【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件\【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件.zip"
out_iso = r"E:\VM\iso\ubuntu16_imx6ull.iso"
prefix = "【正点原子】阿尔法Linux开发板（F盘）-虚拟机系统镜像文件/ubuntu16_imx6ull.iso.xz."

with zipfile.ZipFile(zip_path) as z, open(out_iso, "wb", buffering=8 * 1024 * 1024) as out:
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    for i in range(1, 5):
        with z.open(f"{prefix}{i:03d}") as part:
            while True:
                buf = part.read(4 * 1024 * 1024)
                if not buf:
                    break
                out.write(dec.decompress(buf))
```

解压完成后，务必核对输出文件大小是否为 **14,330,517,504 字节（约 13.346 GiB）**，不要停在单个分卷的 4 GB 大小。官方手册第 59 页指出，只解出 4 GB 就去挂载会卡在引导黑屏。本次实测用 ISO9660 主卷描述符（偏移 `0x8000` 处标识 `CD001`，卷空间块数 × 2048）核对自报大小，与文件实际字节数完全一致。

---

## <span class="blue"> 在 VMware 中创建虚拟机 [B]

本机已装 VMware Workstation Pro 17.6.1，无需再装 A 盘里的 15.5 / 17.0 安装包。按手册 1.5 节新建虚拟机，关键参数如下：

| 配置项 | 本次实测选择 | 原因与注意点 |
|---|---|---|
| 配置类型 / 客户机系统 | 自定义 / `Linux` → `Ubuntu 64 位` | 64 位 ISO 对应 Ubuntu 64 位 |
| 虚拟机位置 | `E:\VM\alientek\` | 纯英文路径，避开中文路径引导异常；不要放移动硬盘/U 盘 |
| 固件类型 | BIOS（`firmware = "bios"`） | 与 Systemback 的 GRUB 写入 `/dev/sda` 引导方式匹配 |
| 处理器 / 内存 | 4 vCPU（每个处理器 1 核或自定义核数）、8192 MB（4 GB 亦可） | 手册建议 4 核 + 4 GB 以上 |
| 网络类型 | 安装阶段实测改用 **NAT**（桥接受受限有线网络策略限制） | 桥接受阻排查见 [E.1.2.2](E.1.2.2_部署踩坑实录与排障方法.md) |
| 磁盘控制器与硬盘 | 新建虚拟磁盘 **120 GB**（至少 50 GB），SATA 或 SCSI LSI Logic | 安装后内核盘符为 `/dev/sda`；精简置备按实际写入增长 |
| USB 控制器 | USB 3.0 兼容性 | 手册第 16～17 页要求，方便后续接读卡器/摄像头 |
| 光驱 ISO | 指向解压出的 `E:\VM\iso\ubuntu16_imx6ull.iso` | 安装完成后需改为“启动时不连接” |

> ⚠️ 若宿主机开启了 Windows Hyper-V 或内核隔离（HVCI），VMware 会显示以 `Monitor Mode: ULM` 运行。<BR>
> 本机在此模式下实测**关闭 3D 加速**（`mks.enable3d = "FALSE"`）更稳；开启 3D 时曾因桌面初始化卡死导致 Tools 心跳中断。因此创建完成后可在 `.vmx` 中确认 `mks.enable3d = "FALSE"`。

---

## <span class="blue"> Systemback 安装界面逐步操作 [B]

### 1. 进入正确的安装项（不要进 Live 体验系统）

启动虚拟机后，鼠标点一下虚拟机内部，在 GRUB 菜单 **10 秒内按 ↓ 键选中第 2 项 `Boot system installer` 再按 Enter**。默认第 1 项 `Boot Live system` 是不保存文件的体验系统；按 Tab 会进入启动参数编辑状态（误触后的恢复见 [E.1.2.2](E.1.2.2_部署踩坑实录与排障方法.md)）。

万一误进了 `Boot Live system` 也不用重开虚拟机：它本质上就是一套完整的 live Ubuntu 桌面，等图形桌面出来后，在终端里手动启动安装器即可。本次部署最终就是通过命令在已运行的 X 显示器上直接拉起安装窗口（在已登录桌面或 tty1 文本终端执行）：

```bash
# 若已在图形桌面终端，可直接执行 sudo systemback；
# 若刚启动 X 服务器或远程执行，可显式指定 DISPLAY 与 XAUTHORITY（管理员权限）
sudo env DISPLAY=:0 XAUTHORITY=/var/run/lightdm/root/:0 /usr/lib/systemback/sbsustart finstall gtk+
```

### 2. 用户与主机名设置

安装器标题为 `System install`。依次填写后，确认所有必填项右侧出现**绿色对勾**再点 `Next`。下图是填完后的实际状态：

图 1：用户与主机名填写完成、全部校验通过（本机自截图）

![System install 用户设置全部通过](images/sb_install_user_config.png)

- `Full name of the new user`：`Alientek`（首字母大写不影响登录，系统默认全名写法）
- `New username to login`：**`alientek`（全小写）**。预装源码与工具路径写死了 `/home/alientek`，若改成其他名字后续会出现路径与权限问题（手册第 61 页 10.6 节）。
- `New user account password`：本次设 `0`（手册示例值），右边框再次输入 `0`，中间出现绿色勾表示两次一致。
- `New root password`：保持空白（Ubuntu 官方不推荐设 root 密码，用 `sudo` 即可）。
- `New hostname`：`ubuntu16`。

### 3. 分区设置与导入预装数据

这是整个安装过程**最容易出错**的一步（手册第 20～22 页，图 1.5-22～1.5-26）。操作只作用于新建的空白虚拟硬盘 `/dev/sda`，不会影响 Windows 物理硬盘分区。

1. **删除默认分区**：在列表里点选 `/dev/sda 120 GiB` 行，右侧会出现红色 `! Delete !` 按钮，点击删除。下图展示了点选后的界面状态：

图 2：选中 `/dev/sda` 行后出现 `! Delete !` 按钮（本机自截图）

![选中 sda 出现 Delete 按钮](images/sb_part_select_sda.png)

2. **新建分区**：删除后列表出现斜体行 `/dev/sda? 120 GiB`，选中它。注意右侧按钮位置会切换成 `Create new` 面板（容量框保持默认最大值 `122879 MiB` 不用改），点**面板下方的绿色向左箭头**创建分区，生成 `/dev/sda1`。
3. **配置挂载点、数据导入与 GRUB**：选中刚生成的 `/dev/sda1` 行，按下列项设置：
   - `Mount point` 填 `/`；`Filesystem` 选 `ext4`（保持 `Format` 勾选）。
   - **勾选 `Transfer user configuration and data files`**（手册图标⑧）。不勾此项会装成没有预装源码与交叉编译器的纯净 Ubuntu。
   - `Install GRUB 2 bootloader` 下拉选 **`/dev/sda`**（不要选 `Disabled` 或 `/dev/sda1`）。
   - **点右侧绿色向左箭头应用配置**。不点这个应用箭头，`Next` 按钮一直是灰色不可点的。

应用完成后应看到 `/dev/sda1` 行显示 `/`、`ext4`、`x`，且 `Next` 变为可点击状态（与手册图 1.5-26 一致）：

图 3：分区配置已应用、数据导入与 GRUB 均就绪（本机自截图）

![分区应用完成状态](images/sb_part_config_done.png)

4. **开始安装**：点 `Next` 后弹出确认框 `Install the system, using the following restore point: Live image`，点击 **`Start`**（不要点 `Cancel`）：

图 4：以 Live image 为还原点启动安装（本机自截图）

![安装确认对话框](images/sb_install_start_confirm.png)

### 4. 安装进度监控与完成

点击 `Start` 后安装器开始格式化 `/dev/sda1` 并把约 36 GB 的预装数据拷入硬盘（安装期间 Systemback 将目标分区挂载在 `/.sbsystemcopy`）。进度窗口显示 `Installing the system ...`：

图 5：系统文件拷贝过程（本机自截图，39% 进度）

![安装进度 39%](images/sb_install_progress.png)

本次从点击 `Start`（15:35）到弹出完成提示（约 17:28）耗时约 1 小时 50 分钟，远慢于官方手册的常规预期。事后核对原因：当时虚拟机正在跑在 Hyper-V 兼容模式（ULM）下，同时安装器从 IDE 光驱读取 14 GB squashfs，拷贝峰值写入约 30 MB/s、慢速段仅约 8 MB/s。**耗时长不代表卡死**：只要虚拟硬盘文件体积仍在增长或进度条仍在推进，就应让它跑完。

安装结束弹出绿色信息框 `The system install is completed.`，点击 `OK`：

图 6：系统安装完成提示（本机自截图）

![安装完成对话框](images/sb_install_complete.png)

点击 `OK` 后会弹出 **30 秒自动重启倒计时**提示框（`Reboot` 会立即重启，`Cancel` 取消倒计时）：

图 7：30 秒自动重启倒计时提示框（本机自截图）

![重启倒计时提示](images/sb_reboot_30s_prompt.png)

> ⚠️ 装完不要直接让虚拟机带着 ISO 光驱重启。<BR>
> 若直接重启且光驱 ISO 仍处于连接状态，可能再次进入安装菜单或提示“移除光盘后按回车”。本机采用的做法是点 `Cancel` 暂停自动重启，在 VMware 中执行关机（`vmrun stop hard` 硬关机即可，此时目标分区已同步并卸载，不影响已装系统），在 `.vmx` 中设置 `ide1:0.startConnected = "FALSE"`（或虚拟机设置里取消光驱“启动时连接”）后重新开机。恢复方法：若需再用 ISO 进救援模式，把该值改回 `"TRUE"` 即可。

---

## <span class="blue"> 首次从硬盘启动与登录 [B]

断开 ISO 后重新开机，本次实测**约 20 秒**即进入图形登录界面（与安装前 live 光驱启动约 4 分钟形成鲜明对比，因为文件从虚拟硬盘直接读取，不再解压 14 GB 的 loop 镜像）。

登录界面左上角主机名显示 `ubuntu16`，用户列表选中 `Alientek`，在密码框输入安装时设置的密码（本次为 `0`）回车：

图 8：从硬盘启动后的登录界面（本机自截图）

![硬盘首启登录界面](images/hdd_first_boot_login.png)

登录后进入 `Alientek` 桌面：壁纸为正点原子定制的 `ALIENTEK I.MX6ULL ALPHA`，桌面带有 VS Code、Cheese 摄像头与“使能环境、启动Qt指令”快捷脚本，左侧 Dock 栏有终端图标。看到这套桌面即证明**预装用户数据完整导入成功**（没有漏勾数据导入）：

图 9：安装完成后的 Alientek 定制桌面（本机自截图）

![安装后定制桌面](images/installed_ubuntu_desktop.png)

补充一条网络与远程登录配置。本机改为 NAT 模式后系统自动拿到内网 IP，但首次安装完 `sshd` 未默认启动。在虚拟机图形终端或 tty1 执行以下命令启用 SSH（开启后宿主机的 MobaXterm 即可直接 SSH 连接虚拟机）：

```bash
sudo systemctl restart ssh
sudo systemctl enable ssh
```

本机启用后，宿主机通过 `192.168.31.132` 成功建立 SSH 连接，后续验证均通过 SSH 远程执行并核对退出码。

---

## <span class="blue"> 交叉编译与预装服务实测 [B]

以下命令均在安装好的虚拟机（账号 `alientek`）内执行，每条命令紧邻其本机真实输出。

### 1. 教程通用交叉编译器（U-Boot / 内核 / 驱动）

该工具链镜像已默认配入 PATH（安装目录 `/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin`）。执行版本检查：

```bash
which arm-linux-gnueabihf-gcc && arm-linux-gnueabihf-gcc -v 2>&1 | tail -n 4
```

本机输出：

```text
/usr/local/arm/gcc-linaro-4.9.4-2017.01-x86_64_arm-linux-gnueabihf/bin/arm-linux-gnueabihf-gcc
Target: arm-linux-gnueabihf
Thread model: posix
gcc version 4.9.4 (Linaro GCC 4.9-2017.01)
```

判据为包含 `Target: arm-linux-gnueabihf` 与 `gcc version 4.9.4`，且命令在系统默认路径直接可用。

### 2. 实际编译 ARM 程序验证工具链可用

仅看 `-v` 只能证明编译器二进制能运行，实际编译并链接一次才能确认库与链接器完整。新建测试文件 `hello_arm.c`（原创测试程序，完整源码）：

```c
#include <stdio.h>

int main(void)
{
    puts("hello imx6ull");
    return 0;
}
```

执行交叉编译并用 `file` 检查产物架构：

```bash
arm-linux-gnueabihf-gcc hello_arm.c -o hello_arm && file hello_arm
```

本机输出（无任何警告或报错）：

```text
hello_arm: ELF 32-bit LSB executable, ARM, EABI5 version 1 (SYSV), dynamically linked, interpreter /lib/ld-linux-armhf.so.3, for GNU/Linux 2.6.31, BuildID[sha1]=890fa405cb30362b18bb3b6e49e2bf940c67752e, not stripped
```

输出 `ELF 32-bit ... ARM, EABI5` 且解释器为 `/lib/ld-linux-armhf.so.3`，说明链接器、sysroot 与 32 位兼容环境完整可用。注意这类 ARM 可执行文件**不能在虚拟机 x86_64 桌面直接双击运行**，后续通过 NFS/TFTP 或 U 盘拷到开发板上运行（见 [E.1.5](../E.1.5_第一个交叉编译程序与闭环验收.md)）。

### 3. 出厂专用交叉编译器（Qt / 出厂系统应用）

该工具链默认不在全局 PATH 中，需先 `source` 环境变量脚本（手册第 32、47 页）：

```bash
source /opt/fsl-imx-x11/4.1.15-2.1.0/environment-setup-cortexa7hf-neon-poky-linux-gnueabi
arm-poky-linux-gnueabi-gcc --version | head -n 1
```

本机输出：

```text
arm-poky-linux-gnueabi-gcc (GCC) 5.3.0
```

注意 `source` 只对当前终端窗口生效，新开终端或另开 SSH 会话需重新执行。

### 4. 预装源码目录、TFTP 与 NFS 服务检查

手册第 38～39 页给出了 TFTP 与 NFS 的工作目录，直接核对目录与后台服务状态：

```bash
ls -ld ~/linux/tftp ~/linux/nfs ~/alpha
systemctl is-active nfs-kernel-server
systemctl is-active tftpd-hpa
```

本机输出（`ls` 三项目录均存在，`is-active` 两项均返回 `active`）：

```text
drwxrwxrwx 3 alientek alientek 4096 Dec 17  2020 /home/alientek/alpha
drwxrwxrwx 5 alientek alientek 4096 Dec 19  2020 /home/alientek/linux/nfs
drwxrwxrwx 2 alientek alientek 4096 Dec 19  2020 /home/alientek/linux/tftp
active
active
```

目录与服务全部就绪。Qt Creator 启动脚本 `/opt/Qt5.12.9/Tools/QtCreator/bin/qtcreator.sh` 也已确认存在；磁盘方面 `/dev/sda1` 已用约 36 GB、剩余约 77 GB。阶段 0 的 PC 端交叉编译环境至此闭环，后续网络互通按 [E.1.4](../E.1.4_网口连通与NFS_TFTP调试环境.md) 推进。
