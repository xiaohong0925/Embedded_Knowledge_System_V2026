# E.1 起步准备：救活 i.MX6ULL 与最小资料集

> 阶段 0 | 目标时间：3–5 天 | 硬件：正点原子阿尔法 i.MX6ULL（eMMC 版 + 4.3 寸 RGB 屏）

## <span class="blue"> 本节导读

本节覆盖阶段 0 的全部起步动作：清点手头硬件与补齐线材、按“最小资料集”下载正点原子官方资料（避免陷入 3700 页文档海）、打通串口终端与网线开发环境，最终在板子上跑通第一个自己交叉编译的 C++ 程序。

> 💡 这一阶段的核心目标不是背概念，而是**建立极速开发闭环**：在 PC 上改一行代码，几秒钟就能在 i.MX6ULL 上跑起来看到结果。

---

## <span class="blue"> 认识你手头这块板子 [B]

正点原子阿尔法（ALPHA）i.MX6ULL 开发板（eMMC 版 + 4.3 寸 RGB 屏）的核心边界：

| 维度 | 硬件规格 | 在本机器人项目中的角色 |
|---|---|---|
| **CPU / 内存** | NXP i.MX6ULL（单核 Cortex-A7 @ 800MHz），512MB DDR3L，8GB eMMC | 纯 Linux 底层练兵场，**不负责跑重度 AI 模型** |
| **工业接口** | 双网口、**CAN、RS485、RS232/UART**、USB、I2C、SPI、PWM | **强项**：充当机器人“小脑 / 运动控制器”，直接接管机械臂与电机总线 |
| **人机交互** | 4.3 寸 RGB 屏（800×480） | 充当工业机械臂的**本地示教器 / 状态监控屏** |

---

## <span class="blue"> 第 1 步：开箱清点与线材补齐 [B]

先翻出正点原子包装盒，对照下表勾选。缺少的配件立刻下单（总花费约 30–50 元，后续买其他 Linux 板子全部通用）：

- [ ] **12V 2A 直流电源适配器（DC 5.5×2.1mm）**：给开发板供电（正点原子一般随盒附带，先确认）。
- [ ] **Micro-USB 数据线 × 2 根**（必须是**带数据传输功能**的线，不要用纯充电线）：
    - 1 根接底板 `USB_TTL` 口（底板自带 CH340 串口芯片，连电脑直接当调试终端用）。
    - 1 根接底板 `USB_OTG` 口（系统烧录时使用）。
- [ ] **超五类 / 六类网线 × 1 根（1–2 米）**：用于板子连路由器或直连 PC，跑 SSH 与 NFS/TFTP。
- [ ] **USB 转千兆网口 × 1**（如果你的笔记本没有物理网口，必买）。
- [ ] **32GB / 64GB MicroSD（TF）卡 + 读卡器 × 1**：备用及后续给新板子烧录系统用。

---

## <span class="blue"> 第 2 步：下载“最小资料集”（做减法！） [B]

正点原子官方资料总计 3700+ 页 PDF 和几百讲视频，**绝对不要从头看到尾**。

官方资料下载中心：<https://openedv.com/docs/boards/arm-linux/zdyz-i.mx6ull.html><BR>
在线免费视频（按需查漏）：原子哥（<https://www.yuanzige.com>）或 B 站搜索“正点原子 Linux 阿尔法”。

阶段 0 只从网盘里下载以下 **5 样东西**：

| 优先级 | 资料名称（在官方 A 盘 / B 盘中查找） | 用途与读法 |
|---|---|---|
| **1** | 《I.MX6U 用户快速体验》PDF | **先看这篇**：确认拨码开关（eMMC 启动）、接线位置、默认账号密码和系统烧录方法。 |
| **2** | 《I.MX6U 网络环境 TFTP & NFS 搭建手册》PDF | **提效核心**：配通后不用每次拔卡烧录，PC 编译完板子直接运行。 |
| **3** | I.MX6U 虚拟机镜像（B 盘）或里面的交叉编译工具链 | 直接用现成环境，避免在“配工具链”上浪费一周；如果本地已有 Ubuntu / WSL2，只取交叉编译器即可。 |
| **4** | 阿尔法底板原理图（PDF） | **工具书**：阶段 1 接机械臂串口/CAN 时查排针定义与电压（3.3V vs 5V）。 |
| **5** | 《I.MX6U 嵌入式 Linux 驱动开发指南》+《C 应用编程指南》PDF | **当字典查，不要通读**：用到串口查串口，用到 CAN 查 CAN，用到设备树查设备树。 |

---

## <span class="blue"> 第 3 步：上电点亮与串口登录 [B]

等线材到手后，按顺序完成首次点亮：

1. **检查拨码开关**：对照《用户快速体验》，确认底板蓝色拨码开关拨在 **eMMC 启动** 位置。
2. **连接调试串口**：用 Micro-USB 数据线连接 PC 与底板 `USB_TTL` 接口；在 Windows 设备管理器确认出现 `USB-SERIAL CH340 (COMx)`（如未识别，先装正点原子资料盘里的 CH340 驱动）。
3. **打开串口终端**：使用 MobaXterm / Xshell / PuTTY，设置波特率 **115200，8N1，无流控**。
4. **上电观察**：插上 12V 电源并打开底板电源开关，观察串口输出 U-Boot 与 Linux 内核启动日志，4.3 寸屏亮起出厂界面，终端出现登录提示符（默认通常为 `root`，无密码）。

> ⚠️ 遇到卡在 U-Boot 或启动信息乱码时，优先回看本书 [1.5.2 上电观察与启动信息解读](../01-系统启动与运行/第1章 认识你的开发板/1.5.2_上电观察与启动信息解读.md) 与 [1.5.3 认识 Bootloader 交互界面](../01-系统启动与运行/第1章 认识你的开发板/1.5.3_认识Bootloader交互界面.md)。

---

## <span class="blue"> 第 4 步：打通网线与交叉编译闭环 [B→I]

串口登录成功后，立刻打通网络和编译环境，这是后续所有机器人开发的底座：

### 1. 打通板子与 PC 的网络连接

将板子 `ENET1` 或 `ENET2` 通过网线接入路由器（或直连 PC 网口并配置同网段静态 IP），在板子串口终端中验证：

```bash
# 在 i.MX6ULL 串口终端执行
ifconfig -a
ping -c 3 <你的Ubuntu主机IP>
```

预期看到连续 3 个 ICMP 回复且 `0% packet loss`，即表示网络物理层与 IP 路由已通。

### 2. 配置 NFS 共享目录（强烈推荐）

按照《网络环境 TFTP & NFS 搭建手册》在 Ubuntu 端开启 NFS 服务，并在板子端挂载：

```bash
# 在 i.MX6ULL 终端执行，将 Ubuntu 的 ~/robot_work 挂载到板子 /mnt
mount -t nfs -o nolock,nfsvers=3 <Ubuntu主机IP>:/home/<用户名>/robot_work /mnt
ls /mnt
```

无报错且能看到 Ubuntu 目录下的文件，说明文件传输闭环已打通。

### 3. 交叉编译并运行第一个程序

在 Ubuntu 主机的 `~/robot_work` 目录下新建 `hello_robot.cpp`（完整示例）：

```cpp
// 文件名：hello_robot.cpp（交叉编译闭环验证程序）
#include <iostream>
#include <sys/utsname.h>

int main() {
    struct utsname info;
    if (uname(&info) == 0) {
        std::cout << "Hello Robot! Running on " << info.sysname
                  << " " << info.release << " (" << info.machine << ")" << std::endl;
    }
    return 0;
}
```

在 Ubuntu 主机执行交叉编译（工具链前缀以你实际安装的版本为准，通常为 `arm-linux-gnueabihf-`）：

```bash
arm-linux-gnueabihf-g++ -O2 hello_robot.cpp -o hello_robot
file hello_robot
```

预期 `file` 输出包含 `ELF 32-bit LSB executable, ARM, EABI5`，说明已成功编译为 ARM 可执行文件。

切回 i.MX6ULL 终端运行：

```bash
/mnt/hello_robot
```

预期输出类似 `Hello Robot! Running on Linux 4.1.15 (armv7l)`。如果报找不到动态库（如 `libstdc++.so` 版本不匹配），可暂时加上 `-static` 静态链接验证，再对照本书 [2.3 节 sysroot 与搜索路径](../01-系统启动与运行/第2章 交叉编译与工具链/2.3.1_什么是_sysroot.md) 排查工具链匹配问题。

---

## <span class="blue"> 阶段 0 验收清单（全部打勾再买机械臂！） [B]

- [ ] 开发板正常上电，4.3 寸屏点亮，串口终端成功登录 `root`
- [ ] PC（Ubuntu / 虚拟机）与 i.MX6ULL 之间 `ping` 互通
- [ ] NFS 挂载成功（或 SSH/SCP 传文件畅通）
- [ ] 交叉编译 `hello_robot` 并在板子上成功打印出 `armv7l` 系统信息

> 💡 只要以上 4 项全部打勾，你就已经跨过了嵌入式 Linux 入门最劝退的“环境墙”。此时可以放心下单 **SO-ARM101 单臂（阶段 1）**，进入真正的 Linux 底层控臂实战。
