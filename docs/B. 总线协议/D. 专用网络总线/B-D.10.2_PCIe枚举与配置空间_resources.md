# B-D.10.2 PCIe 枚举与配置空间：配置空间与资源分配

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：25 分钟

## <span class="blue"> 本节导读

[上一页](B-D.10.2_PCIe枚举与配置空间.md)已经让 Linux 发现 Root Port 和 NVMe，并建立总线与设备对象。接下来还要读取配置空间内部的身份、Header、Capability 和 BAR，回答：**这些对象怎样取得具体配置，NVMe 的 16 KB BAR0 又怎样变成可以访问的地址窗口？**

主实例继续使用 `0000:62:00.0`。教学构造保持为 Vendor ID／Device ID `0x1234／0x5678`，BAR0 申请 16 KB、64 位、non-prefetchable 内存窗口，最终分到 PCI 域地址 `0x00000000f4000000`；因此 10.1 的 VS 读取地址是 `0xf4000000＋0x08＝0xf4000008`。这些数值不是实测结果。

本页覆盖：4 KB 配置空间、Type 0／1 Header、PCI 软件兼容边界、Capability 与 MSI／MSI-X 配置面、BAR 大小探测与资源写回、桥窗口包含关系，以及重新插入后的对象生命周期。

---

## <span class="blue"> 配置空间把身份、资源和能力放在哪里

每个 PCIe Function 可拥有 4 KB 配置空间。前 256 字节保留传统 PCI 布局，其中前 64 字节是标准 Header；`0x40～0xff` 可挂传统 Capability 链表；`0x100～0xfff` 用于 Extended Capability。Linux v6.6 的 `include/uapi/linux/pci_regs.h` 对这些长度、偏移和字段宏给出了统一定义。

读下图时，先看顶部三个地址区间，再看底部两种 Header 的相同起点和不同职责。图中只列本页要跟随的字段，保留区和其他寄存器没有因此被删除或改写。

![PCIe 4 KB 配置空间及 Type 0 和 Type 1 Header 的关键字段对照](svg/10.2-pcie-config-space.svg)

主实例的 NVMe 使用 Type 0 Header，几个字段直接回答枚举要解决的问题：

| 偏移 | 字段 | 本例中的作用 |
|---|---|---|
| `0x00／0x02` | Vendor ID／Device ID | 报告设备身份；本例分别为 `0x1234／0x5678` |
| `0x04` | Command | bit 0 允许 I/O 空间响应，bit 1 允许 Memory 空间响应，bit 2 允许 Bus Master；三者职责不同 |
| `0x06` | Status | bit 4 表示存在传统 Capability 链表，bit 3 记录中断状态；不能把状态位当成使能位 |
| `0x08～0x0b` | Revision ID／Class Code | Class Code 由 Base Class、Sub-Class、Programming Interface 组成；本例 `0x010802` 表示 NVMe 编程接口类别 |
| `0x0e` | Header Type | bit 7 是多功能标志，低 7 位为 0 表示 Type 0、为 1 表示 Type 1 |
| `0x10～0x24` | BAR0～BAR5 | 六个 32 位槽位；64 位 BAR 会占用相邻两个槽位 |
| `0x2c～0x2f` | Subsystem Vendor／Device ID | 进一步区分具体板卡或子系统身份 |
| `0x34` | Capabilities Pointer | 指向第一个传统 Capability 的字节偏移 |
| `0x3c／0x3d` | Interrupt Line／Pin | 提供传统 INTx 兼容信息，不能据此判断当前实际使用 MSI 还是 MSI-X |

Root Port 和 Switch 端口使用 Type 1 Header。它们仍有 ID、Command、Status 等公共字段，但只保留两个普通 BAR 槽位，并用 `0x18～0x1a` 和后续窗口寄存器描述下游。Header Type 为 1 不等于“这个设备正在发送 Type 1 Configuration TLP”；前者是布局，后者是事务类型。

### PCI 软件兼容不等于旧驱动可以驱动任意新设备

PCIe 保留了 PCI 的发现与配置模型：设备仍通过总线、设备、功能号寻址，配置空间中仍有 BAR 等标准结构，操作系统仍能用相似的机制发现设备并分配资源。

配置空间的兼容布局也有明确边界：PCI 时代的标准配置空间为 256 字节，PCIe 保留前 256 字节的兼容布局，同时把可寻址配置空间扩展为 4 KB，以容纳 PCIe 扩展能力。

这种兼容回答的是“系统软件能否沿用发现与配置模型”，不是“任意旧设备驱动能否操作任意新硬件”。设备驱动仍然依赖：

- 厂商 ID／设备 ID（Vendor ID／Device ID）等身份匹配；
- 设备自己的寄存器、队列和命令接口；
- 驱动对该接口版本和硬件行为的支持。

一块 2003 年的 PCI 网卡与一块当代 PCIe 网卡可以拥有相似的总线配置模型，却不需要拥有相同的设备接口。因此，旧驱动只有在目标硬件本来就是它所支持的设备或兼容设备时才可能继续工作，不能把总线兼容扩大成设备兼容。

> 💡 `lspci` 的厂商和设备名称不是配置空间里的字符串。配置空间提供 ID，pciutils 再结合 `pci.ids` 等数据库解码名称；`Kernel driver in use`、NUMA node 和 IOMMU group 则来自操作系统。把这些字段都写成“直接读自配置空间”会掩盖证据来源。

### Capability 是可选能力的可遍历组织方式

传统 Capability 节点的前两个字节分别是 8 位 Capability ID 和 8 位 Next Pointer。遍历前先检查 Status bit 4，再从 `0x34` 取得首节点偏移；每个 Next Pointer 指向下一节点，0 表示结束。节点长度随能力类型变化，不能假定所有节点都一样长。

本例构造的传统链为：

```text
Status.Cap＝1
0x34 → 0x40：Power Management，ID＝0x01，Next＝0x50
0x50 → MSI-X，ID＝0x11，Next＝0x70
0x70 → PCI Express，ID＝0x10，Next＝0x00
```

`0x100` 起是另一套 Extended Capability 组织方式：首 DWORD 中含 16 位 ID、4 位版本号和指向下一个节点的偏移字段。AER 的 Extended Capability ID 为 `0x0001`，详细错误判读归 B-D.10.4。

PCI Express Capability 中的 LnkCap／LnkSta 分别描述本端能力和当前链路状态。二者不一致只提供继续检查的理由，不能由单一字段直接判定训练失败；高速链路的完整证据组仍归 10.4。

### MSI 与 MSI-X：能力存在不等于已经启用

MSI 和 MSI-X 都在 Capability 中声明设备支持的中断方式及当前配置。首读先分清 `Enable`、向量数量和表位置：这些字段回答“设备支持什么、当前怎样配置”，向量是否分配成功、驱动选择了哪种模式以及每个队列怎样使用中断，则由 B-D.10.3 的驱动路径回答。两者都是正常选择，实际采用哪种模式取决于设备能力和驱动需求。

??? details "字段回查：MSI／MSI-X 的向量数量与表结构"

    MSI Capability 内含 Message Address、Message Data 和控制字段。一个 Function 最多可声明 32 个 MSI 向量，申请数量为 2 的幂；`Enable` 和各数量字段要分开读。

    MSI-X Capability 的 Table Size 字段采用“实际向量数减 1”的编码，因此最多表示 2048 个向量。Capability 内的 Table BIR／Offset 和 PBA BIR／Offset 指向某个 BAR 窗口中的 MSI-X Table 与 Pending Bit Array。BIR（BAR Indicator）指出使用哪个 BAR，Offset 给出表在该窗口内的偏移；每个 16 字节表项含独立地址、数据和 Vector Control。表不在配置空间的 Capability 节点内部。

---

## <span class="blue"> BAR0 怎样从 16 KB 需求变成可访问窗口

BAR 同时承担两项任务：探测前，设备通过只读属性位和地址掩码声明需求；分配后，系统把窗口起点写回同一组槽位。CPU 之后访问这段 PCI 域地址，RC 和沿途桥才能把 Memory 请求路由到该 Function。

### 先读属性，再解释地址

Memory BAR 的低 4 位不是地址：

- bit 0 为 0 表示 Memory，为 1 表示 I/O；
- Memory BAR 的 bits `[2:1]` 共同表示地址类型，`00` 为 32 位，`10` 为 64 位，旧式 below-1-MB 类型不在本节展开；
- bit 3 是 Prefetchable 属性；
- 64 位 Memory BAR 的下一个槽位提供地址高 32 位，不再是一份独立 BAR。

![Memory BAR 属性位、64 位组合方式和本例 16 KB 数值推演](svg/10.2-pcie-bar-layout.svg)

**Prefetchable 是对访问语义的声明，不只是性能提示。**它要求读取没有副作用，并允许适用的写合并。读清除状态寄存器、读取后弹出 FIFO（First In First Out，先进先出队列）数据等窗口不能仅因“想提速”就标成可预取。这个解释与 [AMD PG213 的 BAR 说明](https://docs.amd.com/r/en-US/pg213-pcie4-ultrascale-plus/PF-BARs-Tab){: target="_blank" rel="noopener noreferrer"}一致；Linux 的 `IORESOURCE_PREFETCH` 注释也概括为“No side effects”。

### 写全 1 的目的是找出最低有效地址位

Linux v6.6 在 `drivers/pci/probe.c` 的 `__pci_read_base()` 中执行 BAR 探测。下面是从该函数摘出的核心顺序，版本和文件路径与正文一致：

```c
/* drivers/pci/probe.c，Linux v6.6，BAR 探测节选 */
pci_read_config_dword(dev, pos, &l);   /* 保存当前 BAR 值 */
pci_write_config_dword(dev, pos, l | mask);
pci_read_config_dword(dev, pos, &sz);  /* 读取设备实现的地址掩码 */
pci_write_config_dword(dev, pos, l);   /* 恢复原值 */
```

完整函数还会在适当情况下暂时关闭 I/O／Memory 解码，处理 64 位高 DWORD、异常全 1 和无效 BAR，并恢复 Command。这里的写全 1 是枚举器执行的受控探测，不建议读者在已工作的设备上用配置空间访问工具 `setpci` 复现；该工具的只读用法见下一页。

本例 BAR0 为 16 KB、64 位、non-prefetchable。探测时两个 DWORD 的教学读回值为：

```text
高 DWORD（BAR1）       0xffffffff
低 DWORD（BAR0）       0xffffc004
清除低 DWORD 属性位     0xffffc000
合并后的地址掩码        0xffffffffffffc000
```

`0x04` 表示 bits `[2:1]＝10b`、bit 3 为 0。对合并掩码按固定位宽取反再加 1：

```text
~0xffffffffffffc000＋1＝0x0000000000004000＝16384 字节
```

最低有效地址位是 bit 14，因此窗口大小为 `2^14`。这条推演也解释了为什么 BAR 基地址必须按窗口大小对齐：低 14 位在分配后仍必须为 0。

### 分配后写回基地址，并建立内核资源记录

教学分配选择 PCI 域地址 `0x00000000f4000000`。写回结果是：

```text
BAR1＝0x00000000                 地址 bits 63:32
BAR0＝0xf4000004                 基地址 bits 31:4＋原属性 0x4
完整窗口＝[0xf4000000, 0xf4003fff]
VS 地址＝窗口起点＋0x08＝0xf4000008
```

`drivers/pci/setup-res.c` 的 `pci_std_update_resource()` 先通过 `pcibios_resource_to_bus()` 把内核资源地址转换成设备的 PCI 域地址，再写回 BAR 并读回检查。`drivers/pci/probe.c` 中的反向转换则使用 `pcibios_bus_to_resource()` 建立 CPU 侧资源记录。

因此，**BAR 原始值、CPU 物理资源地址和映射后的内核虚拟地址是三个不同对象**。在设备树主控场景中，`ranges` 等属性可以参与描述 PCI 域到父总线地址的转换；驱动应读取 `pci_dev.resource[]` 或使用 `pci_resource_start()` 取得资源侧地址，再用 `pci_iomap()` 等接口建立访问映射。直接把 BAR 原始值当成任何平台都适用的 CPU 地址，会绕过这层转换。

### BAR 还必须落在上游桥的 Memory 窗口内

Type 1 Header 的 Primary／Secondary／Subordinate 解决配置事务的下游范围。设备真正使用 BAR 后，桥还要凭 Memory Base／Limit 和可预取 Memory Base／Limit 等窗口判断：某个 Memory 请求是否位于自己的下游。

因此，分配 NVMe BAR0 时不能只保证“这个数没有和另一块卡重复”，还要保证它落在上游桥已覆盖的窗口内。Linux 的 `drivers/pci/setup-bus.c` 负责汇总和分配桥窗口，`drivers/pci/setup-res.c` 再把具体资源转换成 PCI 域地址并写回 BAR。桥窗口和 BAR 是同一笔资源分配的两个层次，不是两份互不相干的地址表。

下图从外向内读：主控先提供可用资源，Root Port 的 Memory Base／Limit 再限定下游范围，BAR0 必须完整落在其中，VS 才是该窗口内的一个具体地址。为便于核对，本例把桥窗口构造为 `0xf4000000～0xf40fffff`；这个数值同样是教学假设，不是实机分配结果。

![主控资源、Root Port Memory 窗口、NVMe BAR0 与 VS 地址的包含关系](svg/10.2-pcie-bridge-window.svg)

图中 `0xf4000008` 能依次通过桥窗口和 BAR0 检查；`0xf5000000` 虽落在图示主控资源范围内，却不在该 Root Port 的下游窗口内，因此该桥不应转发。它只能说明包含判断失败，不能单独证明实际系统的唯一故障原因。

若资源窗口不足、对齐不满足或桥窗口无法覆盖请求，Linux 会把资源标为未分配并记录错误；`pci_enable_resources()` 遇到未分配或未认领的 BAR 会返回 `-EINVAL`，而不是把失败隐藏成一次正常的 MMIO 读取。此时应检查主控窗口、桥窗口和资源冲突日志，不能反复改写 BAR 直到“看起来有地址”。

---

## <span class="blue"> 重新插入后，旧对象和旧地址不能继续沿用

热插拔把“枚举一次”变成对象生命周期问题。支持热插拔的平台检测到设备移除后，热插拔服务和 PCI Core 要停止并移除旧设备对象；新设备插入后，还要重新完成供电、时钟、复位、链路训练和扫描。物理在位信号与 Slot Capabilities／Slot Status 只能证明各自的状态，不能代替重新枚举结果。

重新扫描时，系统重新读取身份、建立 `pci_dev`、探测 BAR 并分配或恢复资源。即使 BDF 和 BAR 数值碰巧与上次相同，也应把它们视为本次枚举的新结果；驱动还需重新经历移除和 `probe()`，旧映射、DMA 和中断状态不能自动沿用。平台不支持完整热插拔时，意外拔卡更不能承诺仅靠重新训练就能恢复。

本节只负责重新枚举和资源对象边界。驱动的 `remove()`、异常恢复归 B-D.10.3；受控插拔、意外移除和 `pciehp` 日志的实操归 B-D.10.4。上述内容不构成热插拔、目标机命令或仪器测量结果。

---

## <span class="blue"> 本节总结

配置空间把身份、资源和能力组织成软件可遍历的字段。Header Type 描述布局，Configuration TLP 的 Type 描述访问路由，两者不能混用；PCI 软件兼容也只覆盖发现与配置模型，不保证旧驱动认识新设备。

BAR 的关键不是背“写全 1”口诀，而是沿同一寄存器看清两次角色变化：探测时读回地址掩码，分配后写入对齐的窗口起点。主实例由 16 KB 掩码得到 `0xf4000000～0xf4003fff`，10.1 的 VS 读取因此落在 `0xf4000008`。BAR 原始值、CPU 资源地址和映射后的虚拟地址仍需分别处理，设备重新插入后也不能沿用旧对象和旧映射。

### 速查表

| 对象 | 本页应记住的含义 |
|---|---|
| Type 0／1 Header | 普通 Function 与桥的配置布局，不等于事务类型 |
| BAR 属性 | Memory 的 bits `[2:1]` 表示 32／64 位，bit 3 表示 Prefetchable |
| 64 位 BAR | 相邻两个 DWORD 共同表示一个窗口，高槽位不是独立 BAR |
| 大小探测 | 保存原值→写全 1→读掩码→恢复原值；枚举器负责受控执行 |
| 地址转换 | BAR 原始值、CPU 资源地址和内核虚拟地址是不同对象 |
| 桥窗口 | BAR 必须完整落在上游桥覆盖的 Memory 窗口内 |
| Capability | 传统链从 `0x34` 出发；Extended Capability 从 `0x100` 起组织 |
| 重新枚举 | 新插入设备重新建立对象和资源，旧映射、DMA 与中断状态不能自动沿用 |

### 本节自查

??? details "Q1. 为什么 Header Type＝1 不能解释成“这个端口正在发送 Type 1 配置包”？"
    Header Type 是配置空间 `0x0e` 中的布局标识，值为 1 表示该 Function 使用桥布局。Type 0／1 Configuration TLP 则是一次配置访问的事务类型，由当前访问路径和目标总线决定，两者属于不同维度。

??? details "Q2. 某 64 位 Memory BAR 探测时低 DWORD 读回 `0xffffc004`，怎样得到类型和大小？"
    属性 `0x4` 表示 bits `[2:1]＝10b`，即 64 位，bit 3 为 0，所以 non-prefetchable。清除属性并与其他 DWORD 合并后，本例地址掩码为 `0xffffffffffffc000`；取反加 1 得 `0x4000`，即 16 KB。还需读取高 DWORD，不能只凭低 DWORD 完成所有 64 位情形。

??? details "Q3. 为什么把 BAR 原始值直接当成 CPU 可访问地址会破坏可移植性？"
    BAR 保存的是 PCI 域基地址。主控和固件可能把它转换为不同的 CPU 资源地址，驱动还需要建立适当的内核映射。应使用 PCI 资源记录和 `pci_resource_start()`、`pci_iomap()` 等接口，而不是绕过地址转换和资源状态。

??? details "Q4. PCIe 保留 PCI 软件模型，是否意味着旧 PCI 网卡驱动可以直接驱动当代 PCIe 网卡？"
    不意味着。兼容的是设备发现、配置空间和 BAR 等总线模型。具体驱动仍须匹配设备 ID，并支持目标网卡自己的寄存器、队列和命令接口；只有硬件本身相同或明确兼容时才可能沿用。

继续阅读：[枚举结果核验](B-D.10.2_PCIe枚举与配置空间_verification.md)，用只读工具交叉核对该 Function 的身份、BAR、Capability 和驱动绑定状态。
