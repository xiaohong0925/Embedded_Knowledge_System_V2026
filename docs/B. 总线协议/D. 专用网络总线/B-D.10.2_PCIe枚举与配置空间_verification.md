# B-D.10.2 PCIe 枚举与配置空间：枚举结果核验

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：15 分钟

## <span class="blue"> 本节导读

前两页已经沿同一台 NVMe `0000:62:00.0` 走完了整套枚举机制：[第一页](B-D.10.2_PCIe枚举与配置空间.md)用 ECAM 和深度优先扫描建起总线树与 `pci_dev`，[第二页](B-D.10.2_PCIe枚举与配置空间_resources.md)读出配置空间并把 16 KB BAR0 分配进 `0xf4000000～0xf4003fff`。本页不再引入新的分配算法，只回答一个每天上板都会遇到的实操问题：**在目标机终端里，怎样用只读工具交叉确认“眼前这台设备、这块地址窗口、这条 Capability 链”确实就是刚才分析的结果？**

本页继续使用教学主实例 `0000:62:00.0`（Vendor/Device `0x1234/0x5678`，BAR0 `0xf4000000～0xf4003fff`，1:1 地址转换假设）；以下主实例命令输出均按对应工具的真实格式构造，用于演示字段对应关系，**不是某台实机的采集回显**。折叠区里另附一段项目实机保存的多 Domain SATA 终端记录，仅用于演示多域设备选择器错误与修正。

本页覆盖：

- `lspci`、sysfs `resource` 与 `setpci` 背后各自读取哪一层真源、
- `lspci -D -s ... -nnvv` 的参数直觉、分段解读与多 Domain 选择器修正、
- sysfs `resource`（`resource_show()`）的内核资源账本与 `flags` 拆解、
- `setpci` 按偏移只读原始寄存器的字节序读法与写操作安全红线，
- 以及三种视图的联动交叉验证与共同证据边界。

---

## <span class="blue"> 先看清三种只读工具各自从哪一层取数

在 Linux 终端里核验 PCIe 枚举结果，工程师最常用三件工具：`lspci`、sysfs 的 `resource` 文件和 `setpci`。它们并不是重复打印同一份数据，而是站在**用户态到硬件的不同截面上**：

- **`setpci`** 通过内核导出的 `/sys/bus/pci/devices/<BDF>/config`（或传统 `/proc/bus/pci`）接口，直接让内核 PCI Core 经 ECAM 读取**硬件 4 KB 配置空间**里指定偏移的原始字节；
- **sysfs `resource`** 不去读硬件配置寄存器，而是由 Linux v6.6 `drivers/pci/pci-sysfs.c:159-182` 的 `resource_show()` 直接打印内核内存里的 **`pci_dev->resource[]` 资源账本**；
- **`lspci`** 则把三处信息拼在一起展示：从硬件配置空间读出原始字段并解码、用本地 `pci.ids` 文本数据库把十六进制 ID 翻译成厂商／设备英文名，再叠加 Linux 内核的驱动绑定、NUMA 节点和 IOMMU 分组状态。

理解了这三条取值链路，再看下面这张三层观察面对照图，就能一眼分清“哪条字段来自硬件、哪条来自内核、哪条来自本地数据库”，以及三者怎样在主实例 `0000:62:00.0` 上互相闭环：

![同一台 NVMe（0000:62:00.0）在 setpci、sysfs resource 与 lspci 三层只读视图下的数据来源与交叉闭环](svg/10.2-pcie-verify-cross-check.svg)

上板核验时，统一先固定完整的 `Domain:Bus:Device.Function` 坐标，再按“全景解码 → 内核账本 → 原始偏移”的顺序依次核对。

---

## <span class="blue"> 第一步：`lspci` 把配置字段与操作系统状态一起解码

日常核对单个 PCIe 设备，最稳妥的一条只读命令是：

```bash
lspci -D -s 0000:62:00.0 -nnvv
```

先看懂四个高频参数为什么一起用：`-D` 强制始终打印 4 位 Domain（防止多主桥主机漏看域号）；`-s 0000:62:00.0` 按完整坐标精确筛选目标 Function；`-nn` 同时输出可读英文名和方括号里的原始十六进制 ID（例如 `[0108]`、`[1234:5678]`）；`-vv` 展开 `Control`、所有 BAR 大小、完整 Capability 链表和 `Kernel driver in use`。

执行后得到主实例的预期输出如下：

```text
0000:62:00.0 Non-Volatile memory controller [0108]: Example NVMe Controller [1234:5678] (prog-if 02 [NVM Express])
        Control: I/O- Mem+ BusMaster+ SpecCycle- MemWINV- VGASnoop- ParErr- Stepping- SERR- FastB2B- DisINTx-
        Region 0: Memory at f4000000 (64-bit, non-prefetchable) [size=16K]
        Capabilities: [40] Power Management version 3
        Capabilities: [50] MSI-X: Enable+ Count=4 Masked-
                Vector table: BAR=0 offset=00002000
                PBA: BAR=0 offset=00003000
        Capabilities: [70] Express (v2) Endpoint, MSI 00
                LnkCap: Port #0, Speed 16GT/s, Width x4
                LnkSta: Speed 16GT/s, Width x4
        Kernel driver in use: nvme
```

按行逐段对照前两页的结论：

1. **首行（身份与类别）**：`0000:62:00.0` 是枚举分配的软件坐标；`[0108]` 与 `prog-if 02` 来自配置空间偏移 `0x08～0x0b` 的 Class Code `0x010802`；`[1234:5678]` 来自偏移 `0x00／0x02` 的 Vendor ID／Device ID。文字名 `Example NVMe Controller` 只是教学占位名，实机上的厂商英文名均来自本地 `pci.ids` 数据库查表，而非硬件配置空间里的字符串。
2. **`Control` 行（Command 开关）**：`Mem+` 与 `BusMaster+` 对应 `0x04 Command` 寄存器的 bit 1 与 bit 2 已置位，说明设备已允许响应 BAR 内存访问，并允许作为主控发起 DMA；`I/O-` 说明老式 I/O 解码关闭。
3. **`Region 0` 行（BAR0 窗口）**：与上一页分配完全吻合，基地址 `0xf4000000`、64 位、non-prefetchable、大小 `16K`。输出里没有独立的 `Region 1`，正是因为 64 位 BAR0 占用了相邻高槽位 BAR1。
4. **`Capabilities` 行（传统链表与 MSI-X）**：`[40] → [50] → [70]` 与上一页沿 `0x34` 遍历出的传统链逐节点一致。MSI-X 的 `Vector table`（BAR0 + `0x2000`）与 `PBA`（Pending Bit Array，待处理位数组，BAR0 + `0x3000`）再次印证：MSI-X 向量表存放在 BAR0 内存窗口内，不在配置空间里。`[70]` 下的 `LnkCap` 与 `LnkSta` 均为 `16GT/s Width x4`（Gen4 x4）。
5. **末行（内核运行态）**：`Kernel driver in use: nvme` 与 `MSI-X: Enable+` 是**驱动完成 `probe()` 接管后**才出现的状态，不要倒写成“枚举器刚扫出设备时就已经打开”。

上述解码、Capability 遍历与 `-D`／`-s` 选择器逻辑对应 pciutils v3.10.0 的 `lspci.c` 与 `ls-caps.c`。多 Domain 主机上若漏写 `-s` 或省略 Domain，极易看错设备，下面折叠区保留了项目实机的排坑记录：

??? details "实机对照：多 Domain 主机上漏写 `-s` 与省略 Domain 的真实输出"

    项目保存的 2026-11-27 实机记录来自另一台双主桥多 Domain 服务器，目标设备是 SATA 控制器而非本页主实例的 NVMe。记录里先触发了漏写 `-s` 的常见用法错误：

    ```bash
    lspci -vvv 0000:a0:00.0
    ```

    ```text
    Usage: lspci [<switches>]
    ...
    Selection of devices:
    -s [[[[<domain>]:]<bus>]:][<slot>][.[<func>]]   Show only devices in selected slots
    ...
    ```

    `lspci` 要求把坐标作为 `-s` 的参数传入，不能直接当作位置参数追加。补上 `-s` 但省略 Domain 后，命令在多 Domain 机器上同时命中了两台同名 BDF 的设备：

    ```bash
    lspci -vvv -s e3:00.0
    ```

    ```text
    0000:e3:00.0 SATA controller: ... (prog-if 01 [AHCI 1.0])
            ...
    0001:e3:00.0 SATA controller: ... (prog-if 01 [AHCI 1.0])
            ...
    ```

    这两行是实机记录脱敏后的节选（省略号表示隐去厂商名和其余字段）。在这台机器上，正确做法是始终写全 Domain 并加上 `-D`：

    ```bash
    lspci -D -s 0000:e3:00.0 -vvv
    ```

    原始记录未保存该修正命令的回显，此处只提供修正语法，不伪造实机输出。

---

## <span class="blue"> 第二步：sysfs `resource` 核对内核资源树账本

`lspci` 看完解码结果后，再用 sysfs 直接核对 Linux 内核 `pci_dev->resource[]` 的真实记录：

```bash
cat /sys/bus/pci/devices/0000:62:00.0/resource
```

在主实例假设的 1:1 地址转换下，前两行输出为：

```text
0x00000000f4000000 0x00000000f4003fff 0x0000000000140204
0x0000000000000000 0x0000000000000000 0x0000000000000000
...
```

这份文件由 Linux v6.6 `drivers/pci/pci-sysfs.c:159-182` 的 `resource_show()` 逐槽位打印，每行三列依次为**起始地址（start）、结束地址（end）和内核资源标志（flags）**：

- **第 1 行（BAR0）**：`start = 0xf4000000`，`end = 0xf4003fff`，直接相减加 1 得到窗口长度 `0xf4003fff - 0xf4000000 + 1 = 0x4000 = 16 KB`，与上一页 BAR0 探测和分配结果完全一致；
- **第 2 行（BAR1）**：整行全 `0`，因为它已作为 64 位 BAR0 的高 32 位槽位被占用，不再拥有独立的资源条目。

同目录下还有几个常用的只读核验文件：`vendor`、`device`、`class` 分别给出十六进制身份；`driver` 符号链接指向当前绑定的内核驱动目录；`config` 则是 4 KB 配置空间的二进制视图。注意该目录下也存在 `remove`、`rescan` 等可写控制节点，写这些文件会触发设备摘除或重新扫描，不属于本页的只读核验范围。

??? details "标志回查：第 3 列 flags `0x140204` 的逐位拆解（`include/linux/ioport.h`）"

    对照 Linux v6.6 `include/linux/ioport.h:39-55`，本例 flags `0x140204` 由四个位段按位或拼成：

    - `0x100000`：`IORESOURCE_MEM_64`，64 位内存资源；
    - `0x040000`：`IORESOURCE_SIZEALIGN`，按窗口尺寸对齐（`struct resource` 本身没有独立的 `size` 字段，长度由 `end - start + 1` 计算）；
    - `0x000200`：`IORESOURCE_MEM`，Memory 地址空间；
    - `0x000004`：来自 BAR 低 4 位的 64 位类型位（`bits [2:1] = 10b`）。

    实机排查中还可能看到 `IORESOURCE_PREFETCH (0x2000)`，或在分配失败时看到 `IORESOURCE_UNSET (0x20000000)`；排障时应按位解码当前值，不要死记单一常量。

---

## <span class="blue"> 第三步：`setpci` 按偏移核对原始硬件寄存器

前两步核对了软件解码和内核资源树，最后用 `setpci` 直接按十六进制偏移抽查硬件配置空间的原始值，确认底层寄存器与上层视图没有失步。`setpci` 的宽度后缀 `.b`、`.w`、`.l` 分别表示读取 **1 字节、2 字节、4 字节**。

先读取偏移 `0x00` 的 4 字节（Vendor ID 与 Device ID 组合 DWORD）：

```bash
setpci -s 0000:62:00.0 00.l
```

```text
56781234
```

PCIe 配置空间按**小端序**存储：32 位读回值 `0x56781234` 的低 16 位（偏移 `0x00～0x01`）是 Vendor ID **`0x1234`**，高 16 位（偏移 `0x02～0x03`）是 Device ID **`0x5678`**，与 `lspci` 首行的 `[1234:5678]` 逐字节对上。

再读取偏移 `0x10` 的 BAR0 低 32 位寄存器：

```bash
setpci -s 0000:62:00.0 10.l
```

```text
f4000004
```

清除低 4 位只读属性 `0x4`（64 位、non-prefetchable Memory），得到基地址 **`0xf4000000`**，与 `lspci` 的 `Region 0` 和 sysfs `resource` 第 1 行完全一致。这里顺便能看出**为什么不能只靠 `setpci` 一家**：只读 `10.l` 只能拿到“起点 `0xf4000000` 和属性 `0x4`”，却**看不出窗口长度是 16 KB**；长度必须结合 sysfs `resource` 的 `end - start + 1` 或 `lspci` 的 `[size=16K]` 交叉确认。

??? details "按需抽查：用 `setpci` 核对 Command (`04.w`) 与 Capability 首指针 (`34.b`)"

    读取偏移 `0x04` 的 16 位 Command 寄存器：

    ```bash
    setpci -s 0000:62:00.0 04.w
    ```

    ```text
    0006
    ```

    `0x0006 = (1 << 2) | (1 << 1)`，对应 bit 2（Bus Master）与 bit 1（Memory Space）同时置位，bit 0（I/O Space）为 0，与 `lspci` 的 `Control: I/O- Mem+ BusMaster+` 完全吻合。

    读取偏移 `0x34` 的 1 字节 Capabilities Pointer：

    ```bash
    setpci -s 0000:62:00.0 34.b
    ```

    ```text
    40
    ```

    与 `lspci` 中传统 Capability 链的首个节点 `[40] Power Management` 对齐。

> 🔴 本页所有 `setpci` 命令均为只读核验。**严禁向正在运行的设备的 BAR、Command、Capability 或上游桥窗口写入数值，更不要手动对在用 BAR 执行“写全 1 测大小”**：这会绕过内核 PCI Core 的解码保护与锁，导致硬件译码窗口与内核资源树彻底失步，轻则设备失联，重则引发总线地址碰撞死机。如确需故障注入，应在可恢复实验环境中单独设计备份、停止条件和恢复验收。

---

## <span class="blue"> 交互工作台：三视图联动核验与 flags／小端序解码

下面的交互工作台把刚才三份输出放进同一屏幕。在第一个标签页点击 6 个核验维度，可以实时观察 `lspci`、sysfs `resource` 和 `setpci` 哪几行互相对应，以及每一项的真源和证据边界；切换到第二个标签页可以动手勾选 `resource` 第 3 列 flags 或拆解 `setpci` 的小端序原始字节。

<div class="interactive-demo">
  <iframe
    src="../html/10.2-pcie-verification-workbench.html"
    title="PCIe 三视图交叉核验台与 resource flags／setpci 解码器"
    loading="lazy"
    style="width:100%;height:690px;border:0;"
  ></iframe>
</div>

三件工具全部核对完毕后，一定要守住它们的**共同证据边界**：它们共同证明的是“设备已被枚举、资源已分配、Capability 与驱动已就位”这一静态配置面，**不能单独证明一次业务 DMA 已成功完成、NVMe 读写无误或高速链路长期稳定**。

要验证业务 I/O 与链路错误，需要进入后续驱动日志、中断计数、AER 错误寄存器与协议取证。

---

## <span class="blue"> 本节总结

核验 PCIe 枚举结果不是背几条命令参数，而是分清数据来源并做交叉闭环：`setpci` 只读抽查硬件 4 KB 配置空间的原始偏移，sysfs `resource` 导出内核资源树的起止地址与标志，`lspci -D -nnvv` 则把硬件解码、`pci.ids` 名称和操作系统绑定态汇成全景。

三份输出在身份、BAR0 和 Capability 上互相印证，才算真正确认枚举落位；同时牢记只读边界，不把配置就绪当成业务 DMA 成功的证明，也不对在用设备手动写 BAR。

### 速查表

| 工具／概念 | 本页应记住的核心用法与证据边界 |
|---|---|
| `lspci -D -s <D:B:D.F> -nnvv` | 全景解码（配置空间＋`pci.ids`＋内核驱动态）；多域主机必加 `-D` 与完整 Domain |
| sysfs `resource` | `drivers/pci/pci-sysfs.c` `resource_show()` 导出 `start end flags`；长度按 `end - start + 1` 计算，64 位 BAR 下一槽位全 0 |
| `setpci -s <BDF> <off>.b/.w/.l` | 按偏移只读 1／2／4 字节原始配置值，按小端序拆解；单读 BAR 偏移看不出窗口长度 |
| 三视图互证 | `setpci 00.l`/`10.l` ↔ `resource` 行 0 ↔ `lspci` 首行与 `Region 0`，交叉排除数据库或软件视图偏差 |
| 共同边界与红线 | 仅证明静态配置与绑定态，不证明业务 DMA 成功；严禁对在用设备用 `setpci` 写 BAR 或手动写全 1 |

### 本节自查

??? details "Q1. `lspci` 同时显示 `BusMaster+`、`MSI-X: Enable+` 和 `Kernel driver in use: nvme`，能否据此证明这台 NVMe 的一次 DMA 读取已经成功？"
    不能。这三项只说明配置空间的 Bus Master 与 MSI-X 已使能，且内核已把设备绑定给 `nvme` 驱动，属于静态配置与绑定态证据。一次业务 DMA 是否成功还需要观察具体 I/O 请求的完成队列状态、数据结果、中断计数或内核错误日志，不能用配置状态代替事务成功证据。

??? details "Q2. `setpci -s 0000:62:00.0 10.l` 读回 `f4000004`，它能告诉我们什么、又不能告诉我们什么？怎样与另外两件工具闭环？"
    `f4000004` 清除低 4 位后得到 BAR0 起始基地址 `0xf4000000`，低 4 位 `0x4`（`0100b`）说明这是 64 位、non-prefetchable Memory BAR；但仅凭只读 `10.l` **无法知道窗口大小是 16 KB**。需对照 sysfs `resource` 第 1 行 `0xf4000000 0xf4003fff`（相减加 1 得 `0x4000 = 16 KB`）和第 2 行全 0，再与 `lspci` 的 `Region 0: Memory at f4000000 (64-bit, non-prefetchable) [size=16K]` 互相印证。

??? details "Q3. 为什么在学习 BAR 大小探测时，严禁在运行中的 Linux 系统上直接用 `setpci` 对 NVMe 的 BAR0 写 `0xffffffff`？"
    因为内核枚举器执行“写全 1 测大小”前必须先保存原值、临时关闭 `Command` 的 Memory／I/O 解码并持锁防止并发访问，探测完立刻恢复原值与解码。在运行中的设备上手动用 `setpci` 写全 1 会绕过这些保护，不仅会让设备短暂抢占高端地址引发总线碰撞，还会导致硬件 BAR 状态与内核资源树失步。

继续阅读：[B-D.10.3 PCIe Linux 驱动与 DMA](B-D.10.3_PCIe%20Linux驱动与DMA.md)，看驱动怎样在 `probe()` 中认领并启用这些 BAR、DMA 掩码和 MSI-X 中断资源，以及失败时怎样清理。
