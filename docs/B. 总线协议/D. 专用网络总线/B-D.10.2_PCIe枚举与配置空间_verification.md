# B-D.10.2 PCIe 枚举与配置空间：枚举结果核验

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：15 分钟

## <span class="blue"> 本节导读

[上一页](B-D.10.2_PCIe枚举与配置空间_resources.md)已经完成配置空间读取和 BAR 资源分配，再前一页则完成配置访问与总线扫描。本页不再引入新的分配机制，只回答一个操作问题：**在目标机上，怎样用只读工具确认眼前这台设备就是刚才分析的对象？**

主实例仍为 `0000:62:00.0`，BAR0 为 `0xf4000000～0xf4003fff`。以下主实例输出均按相应工具格式构造，用于演示字段对应关系，**不是项目实测回显**；另有一段真实 SATA 多 Domain 记录，只用于演示设备选择器。

本页覆盖：`lspci` 的配置字段与操作系统信息、sysfs `resource` 的内核资源视图、`setpci` 的原始偏移读取，以及三种证据怎样互相印证。

---

## <span class="blue"> 用只读工具核对同一份枚举结果

三种工具提供不同的观察面。读取前先固定完整 Domain:BDF，再分别核对配置字段、内核资源记录和原始寄存器值：

| 工具 | 直接提供的信息 | 证据边界 |
|---|---|---|
| `lspci` | 配置字段解码、ID 数据库名称和操作系统状态 | 不能单独证明 DMA 完成或线上 TLP 细节 |
| sysfs `resource` | 内核资源树中的起止地址和资源标志 | 不是 4 KB 配置空间的原始转储 |
| `setpci` | 指定配置偏移的原始寄存器值 | 不能单独证明业务操作或链路长期稳定 |

### `lspci`：把配置字段和操作系统信息一起解码

```bash
lspci -D -s 0000:62:00.0 -nnvv
```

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

首行同时含三类信息：`0000:62:00.0` 是当前软件地址，`[0108]` 与 `prog-if 02` 来自 Class Code，名称则还需 pciutils 的 ID 数据库。这里的 `Example NVMe Controller` 只是教学占位名，不表示 `pci.ids` 中存在这条记录。

`Region 0` 与上一页分配的 BAR0 完全一致：地址 `0xf4000000`、16 KB、64 位、non-prefetchable。没有独立的 Region 1，因为 BAR1 已作为高 DWORD 使用。`[40]→[50]→[70]` 与上一页的传统 Capability 链一致；MSI-X 表和 PBA（Pending Bit Array，待处理位数组）的偏移落在 BAR0 窗口内，但“表位于 BAR0”不表示这些表项被装进配置空间。

`Mem+` 和 `BusMaster+` 分别表示 Memory Space Enable 与 Bus Master Enable 已置位；`Kernel driver in use` 和 MSI-X `Enable+` 则反映驱动接管后的状态。这些字段描述当前配置与绑定结果，不能倒写成枚举器刚发现设备时就已完成这些配置。

pciutils v3.10.0 的 `lspci.c` 和 `ls-caps.c` 分别实现了上述输出生成、Capability 解码和 `-D`／`-s` 处理。

??? details "实机对照：多 Domain 机器上先修正选择器"

    项目保存的 2026-11-27 实机记录来自另一台多 Domain 主机，设备类型也不是主实例的 NVMe。记录先保留了缺少 `-s` 的用法错误：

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

    `0000:a0:00.0` 是设备选择条件，不是直接追加的位置参数。随后，记录中的无 Domain 选择同时命中了两个域：

    ```bash
    lspci -vvv -s e3:00.0
    ```

    ```text
    0000:e3:00.0 SATA controller: ... (prog-if 01 [AHCI 1.0])
            ...
    0001:e3:00.0 SATA controller: ... (prog-if 01 [AHCI 1.0])
            ...
    ```

    这两行是实际记录的节选，省略号表示删去其余字段。它们只证明该命令在该机器上选中了两个 Function，不提供主实例的任何 NVMe 数值。

    在这台机器上应把选择写完整：

    ```bash
    lspci -D -s 0000:e3:00.0 -vvv
    ```

    `-D` 要求始终显示 Domain，完整 `-s` 则把选择限定到一个 Domain。原始记录没有保存这条修正命令的完整回显，因此本节不伪造输出；可验证的结论是选择器语法和原记录中的两台同名 BDF 设备。

### sysfs `resource`：读取内核资源树的当前结果

在主实例假设的简单 1:1 地址转换下，读取：

```bash
cat /sys/bus/pci/devices/0000:62:00.0/resource
```

教学输出只列前两行：

```text
0x00000000f4000000 0x00000000f4003fff 0x0000000000140204
0x0000000000000000 0x0000000000000000 0x0000000000000000
...
```

每行依次是起始地址、结束地址和内核资源标志。第一行与 BAR0 分配结果一致；第二行全 0，对应被 64 位 BAR0 占用的下一个槽位。首读先确认这两个字段关系，需要排查资源属性时再展开 flags。

??? details "标志回查：本例 flags 0x140204 的位含义"

    本例 flags `0x140204` 可拆为 `IORESOURCE_MEM_64 (0x100000)`、`IORESOURCE_SIZEALIGN (0x40000)`、`IORESOURCE_MEM (0x200)` 和 BAR 类型位 `0x4`。其中，`IORESOURCE_SIZEALIGN` 表示按对齐尺寸解释 `resource_size(res)`；这个值由 `start` 和 `end` 计算，`struct resource` 并没有独立的 `size` 成员。其余三项分别表示 64 位内存资源、Memory 类型以及 BAR 的 64 位类型位。其他软件路径还可能加入未设置、忙、只读等状态位，所以应解码当前值，不要背一个通用常量。

    这些标志值来自 Linux v6.6 的 `include/linux/ioport.h`；`drivers/pci/pci-sysfs.c` 的 `resource_show()` 逐行输出 `start end flags`。

同目录下的 `vendor`、`device`、`class` 提供身份字段，`config` 提供二进制配置空间访问，`driver` 符号链接表示当前绑定关系。写 `config`、`remove` 或 `rescan` 会改变系统状态，不属于本节的只读验证。

### `setpci`：按偏移核对原始寄存器

`setpci` 的 `.b/.w/.l` 分别表示 1、2、4 字节。下面仍是主实例的教学预期值，不是实机结果。首读用两次读取核对身份和 BAR0；Command 与 Capability 首指针留在后面按需回查。

读取 Vendor ID／Device ID 组合 DWORD：

```bash
setpci -s 0000:62:00.0 00.l
```

```text
56781234
```

低 16 位 `0x1234` 是 Vendor ID，高 16 位 `0x5678` 是 Device ID，与 `lspci` 首行的 `[1234:5678]` 一致。

再读取 BAR0 低 DWORD：

```bash
setpci -s 0000:62:00.0 10.l
```

```text
f4000004
```

清除低 4 位后得到 `0xf4000000`，属性 `0x4` 表示 64 位 Memory、non-prefetchable，与 `lspci` 的 `Region 0` 一致。到这里，工具解码、原始配置字段和 BAR 分配推演已经形成闭环。

??? details "继续回查 Command 与传统 Capability 首指针"

    读取 Command：

    ```bash
    setpci -s 0000:62:00.0 04.w
    ```

    ```text
    0006
    ```

    `0x0006＝bit 2＋bit 1`，与上方 `lspci` 输出中的 `BusMaster+ Mem+` 一致，I/O Space 未使能。

    读取传统 Capability 首指针：

    ```bash
    setpci -s 0000:62:00.0 34.b
    ```

    ```text
    40
    ```

    它指向 `lspci` 显示的第一个 `[40]` 节点。

> 🔴 本节只使用 `setpci` 读操作。不要向正在使用的 BAR、Command、Capability 或桥窗口写值，也不要手动执行“写全 1 测大小”：这些动作可能让硬件状态与内核资源树失步。需要故障注入时，应在可恢复实验环境中设计独立实验，并同时准备状态备份、停止条件和恢复验收。

---

## <span class="blue"> 本节总结

工具验证要分清来源：`lspci` 同时混合配置字段、ID 数据库和操作系统信息，sysfs `resource` 展示内核资源树，`setpci` 读取指定偏移。三者可以互相印证，却都不能单独证明 DMA、NVMe 读写或链路长期稳定。需要写配置或重新扫描时，任务已经离开本页的只读验证边界。

### 速查表

| 对象 | 本页应记住的含义 |
|---|---|
| `lspci` | 解码配置字段，并结合 ID 数据库和操作系统状态；不证明线上 TLP 或 DMA 细节 |
| sysfs `resource` | 展示内核资源树的起止地址和标志，不是配置空间原始转储 |
| `setpci` | 按偏移读取原始寄存器；`.b/.w/.l` 分别对应 1／2／4 字节 |
| 交叉验证 | 身份、BAR 和 Capability 可相互核对，配置状态不等于业务操作成功 |
| 写操作边界 | 不向在用的 BAR、Command、Capability 或桥窗口写值，不手动写全 1 测大小 |

### 本节自查

??? details "Q1. `lspci` 同时显示 `BusMaster+`、`MSI-X: Enable+` 和 `Kernel driver in use`，能否据此证明一次 DMA 已成功？"
    不能。这些字段分别说明 Bus Master 使能、MSI-X 当前配置和驱动绑定状态。一次 DMA 是否成功还需要该操作的映射、完成状态、数据结果及相应日志，不能把配置状态当作事务完成证据。

??? details "Q2. `setpci ... 10.l` 读回 `f4000004`，怎样与 `lspci` 的 Region 0 对照？"
    清除低 4 位属性后得到基地址 `0xf4000000`；属性 `0x4` 表示 64 位 Memory、non-prefetchable。它应与 `lspci` 的 `Memory at f4000000 (64-bit, non-prefetchable) [size=16K]` 一致，大小则来自上一页的 BAR 探测与内核资源记录。

??? details "Q3. 为什么不能在学习 BAR 大小时，直接对在用的 BAR 写全 1？"
    写全 1 是枚举器在受控条件下执行的探测，还需要保存和恢复原值，并在适当情况下处理解码状态。对在用设备手动写 BAR 可能让硬件状态与内核资源树失步；本页只用 `setpci` 读操作，故障注入应另在可恢复环境中设计。

继续阅读 [B-D.10.3 PCIe Linux 驱动与 DMA](B-D.10.3_PCIe%20Linux驱动与DMA.md)：驱动怎样在 `probe()` 中取得并启用这些 BAR、DMA 和中断资源，以及失败时怎样清理。
