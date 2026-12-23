# E.1.5 第一个交叉编译程序与闭环验收

> 阶段 0 · 动作 5 | 目标：完成“PC 写代码 → 交叉编译 → 板端运行”全链路闭环，完成阶段 0 验收

## <span class="blue"> 本节导读

本节把前 4 个动作串成一条完整的工程流水线：在 Ubuntu 宿主机编写并交叉编译一个 C++ 程序，通过 `file` 校验目标架构，再在 i.MX6ULL 终端运行验证，最后完成阶段 0 终极验收。

---

## <span class="blue"> 第 1 步：编写验证程序 [B]

在 Ubuntu 宿主机的 `~/robot_work` 目录下创建 `hello_robot.cpp`（完整文件）：

```cpp
// 文件名：~/robot_work/hello_robot.cpp（完整，阶段 0 闭环验证程序）
#include <iostream>
#include <sys/utsname.h>

int main() {
    struct utsname info;
    if (uname(&info) == 0) {
        std::cout << "Hello Robot! Running on " << info.sysname
                  << " " << info.release << " (" << info.machine << ")"
                  << std::endl;
    } else {
        std::cerr << "uname() failed." << std::endl;
        return 1;
    }
    return 0;
}
```

---

## <span class="blue"> 第 2 步：交叉编译与架构校验 [B]

在 Ubuntu 宿主机执行编译（工具链前缀以你实际安装的版本为准）：

```bash
cd ~/robot_work
arm-linux-gnueabihf-g++ -O2 hello_robot.cpp -o hello_robot
```

无输出且退出码为 `0` 即编译成功。接着校验产物架构，确认它确实是 ARM 二进制而非 x86_64：

```bash
file hello_robot
```

预期输出包含 `ELF 32-bit LSB executable, ARM, EABI5 version 1 (SYSV)`。

---

## <span class="blue"> 第 3 步：在 i.MX6ULL 上运行验证 [B]

切回开发板串口终端（确保 `/mnt` 已挂载到 Ubuntu 的 `~/robot_work`）：

```bash
/mnt/hello_robot
```

预期输出类似：

```text
Hello Robot! Running on Linux 4.1.15 (armv7l)
```

> ⚠️ **最常见报错预警**：如果运行时提示 `not found`、`GLIBCXX_3.4.xx not found` 或 `libc.so.6: version GLIBC_2.xx not found`，说明**宿主机的交叉编译器版本高于开发板根文件系统里的动态库版本**。<BR>
> 1. 临时验证：加 `-static` 静态链接重编（`arm-linux-gnueabihf-g++ -static hello_robot.cpp -o hello_robot`），先跑通流程；<BR>
> 2. 彻底解决：核对板子 `/lib` 下的 `libc`/`libstdc++` 版本，换用与出厂系统匹配的交叉编译器（详见本书 [2.3 节 sysroot 与搜索路径](../../01-系统启动与运行/第2章 交叉编译与工具链/2.3.1_什么是_sysroot.md) 与 [2.4.2 版本匹配与冲突解决](../../01-系统启动与运行/第2章 交叉编译与工具链/2.4.2_版本匹配与冲突解决.md)）。

---

## <span class="blue"> 阶段 0 终极验收清单 [B]

全部打勾后，阶段 0 正式收官，可以放心下单 **SO-ARM101 单臂**，开启阶段 1（Linux 串口总线驱动与机械臂控制）：

- [ ] **硬件就绪**：线材补齐，i.MX6ULL 安全上电，4.3 寸屏正常点亮
- [ ] **串口就绪**：能稳定通过串口登录 `root` Shell，并摸清板载内核版本与 `/dev/ttymxc*` 节点
- [ ] **网络就绪**：板子与 Ubuntu `ping` 互通，`/mnt` 成功挂载 NFS 目录
- [ ] **编译闭环**：`hello_robot` 交叉编译成功并在板端打印 `armv7l` 系统信息

---

## <span class="blue"> 实战踩坑与验收日志（自己填充） [B]

### 验收实测输出粘贴区

```text
# 粘贴你在 i.MX6ULL 上实际运行 /mnt/hello_robot 的输出与日期
```

### 踩坑记录表

| 日期 | 现象 / 报错信息 | 排查过程与根因 | 最终解决办法 |
|---|---|---|---|
| `YYYY-MM-DD` | *示例：板端执行报 /lib/libstdc++.so.6: version `GLIBCXX_3.4.21' not found* | *Ubuntu 装了新版 gcc-arm，板子出厂库较老* | *改用正点原子配套的 gcc-linaro-4.9.4 工具链* |
| | | | |
