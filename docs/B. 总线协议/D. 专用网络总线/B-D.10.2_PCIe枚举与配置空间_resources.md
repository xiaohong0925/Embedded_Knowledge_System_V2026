# B-D.10.2 PCIe 枚举与配置空间：配置空间与资源分配

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：25 分钟

## <span class="blue"> 本节导读

[上一页](B-D.10.2_PCIe枚举与配置空间.md)已经用 Domain:BDF、ECAM 和深度优先扫描帮 Linux 找到了 Root Port `0000:60:01.2` 与 NVMe `0000:62:00.0`，并建起总线树和设备对象。

但此时内核手里只有“设备存在”这一步，还没把硬件寄存器窗口分配好。<BR>
本页紧接主线，回答两个核心问题：**配置空间怎样把身份、中断和扩展能力组织起来？NVMe 的 16 KB BAR0 又是怎样探测出大小、写回基地址、落进上游桥窗口，最终变成 10.1 里的 `0xf4000008`？**

主实例继续使用 `0000:62:00.0`，以下参数统一为本页教学构造（不代表某台实机测量结果）：

- Vendor ID／Device ID 为 `0x1234／0x5678`，BAR0 申请 16 KB、64 位、non-prefetchable 内存窗口，最终分配到 PCI 域地址 `0x00000000f4000000`（窗口 `[0xf4000000, 0xf4003fff]`）；
- 上游 Root Port `60:01.2` 的下游 Memory 桥窗口为 `0xf4000000～0xf40fffff`（1 MB）。
- 因此 10.1 事务页的 NVMe VS 寄存器地址正好是 `0xf4000000＋0x08＝0xf4000008`。

本页覆盖：

- 4 KB 配置空间的三段账本与 Type 0／Type 1 Header 分叉、
- Capability 链表组织方式、MSI／MSI-X 配置面与 PCI 软件兼容边界、
- BAR 低位硬连线只读 `0` 的硬件直觉与“写全 1 测大小”全流程、
- PCI 域地址／CPU 物理资源地址／内核虚拟地址的三层关系，
- 上游桥 1 MB Memory 窗口过滤，以及热插拔重新枚举的对象生命周期。

---

## <span class="blue"> 4 KB 配置空间怎样组织身份、Header 与可选能力

上页的 ECAM 空间账本已经算清：系统为每个 PCIe Function 预留了整整 **4 KB（4096 字节）**的配置空间。

**为什么是 4 KB，而不是传统并行 PCI 的 256 字节？**<BR>
因为 PCIe 新增了高级错误报告（AER）、虚拟化（SR-IOV）、高速链路均衡与重定时控制等大量可选特性，256 字节早已装不下；同时为了不破坏旧系统的发现模型，PCIe 选择把前 256 字节原样保留给传统 PCI 布局，再把 `0x100～0xfff` 这 3840 字节留给 PCIe 扩展能力。<BR>
Linux v6.6 的 `include/uapi/linux/pci_regs.h` 统一定义了这些长度、偏移和字段宏。

> 读下图时，先看顶部 4 KB 的三段区间划分与传统 256 B 边界，再对比下方 Type 0 与 Type 1 两种 64 B 标准 Header：灰蓝行是所有设备共用的公共身份区，青绿与紫色行则是普通设备和桥各自专用的资源与路由区。

![PCIe 4 KB 配置空间三段账本及 Type 0 与 Type 1 Header 关键字段语义对照](svg/10.2-pcie-config-space.svg)

### 先看前 64 字节：Type 0 与 Type 1 Header 的分叉

前 64 字节（`0x00～0x3f`）采用固定偏移，枚举器一上电就能盲读出最基本的身份信息。其中 `0x00～0x0f` 是所有 PCIe Function 完全一致的公共区；从 `0x10` 开始，由偏移 `0x0e` 的 **Header Type（低 7 位）**决定后面 48 字节的排版：

- **Header Type = 0（Type 0 Header）**：供 NVMe、网卡、显卡等普通 Endpoint 使用，留足 **6 个 32 位 BAR 槽位**（`0x10～0x24`）用于声明自身寄存器或显存窗口；
- **Header Type = 1（Type 1 Header）**：供 Root Port 和 Switch 端口等桥设备使用，只保留 2 个 BAR 槽位（`0x10／0x14`），把剩余空间用来存放 `Primary／Secondary／Subordinate Bus Number`（`0x18～0x1a`）以及下游 I/O 和 Memory 转发窗口（`0x1c～0x33`）。

> ⚠️ 切勿把 **Header Type 0／1** 和上页讲的 **Type 0／1 Configuration TLP** 混为一谈。前者是配置空间前 64 字节的寄存器排版格式，后者是线上配置请求包的路由类型：访问一个 `Header Type = 1` 的桥本身，照样可能使用 Type 0 配置包；反过来，访问下游 `Header Type = 0` 的 NVMe，在穿过上游桥之前线上走的是 Type 1 配置包。


主实例的 NVMe `0000:62:00.0` 使用 Type 0 Header，最关键的寄存器字段及其软件后果如下：

| 偏移 | 字段 | 主实例取值与软件含义 |
|---|---|---|
| `0x00／0x02` | Vendor ID／Device ID | 硬件真实身份；本例为 `0x1234／0x5678`，驱动靠它和 Class Code 匹配设备 |
| `0x04` | Command | 控制设备的响应总开关：bit 0 允许 I/O 响应，bit 1 允许 Memory 窗口响应，bit 2（Bus Master）允许设备主动向主机内存发起 DMA 请求；三者职责独立 |
| `0x06` | Status | 只读／写 1 清状态位：bit 4 为 `1` 表示存在传统 Capability 链表，bit 3 记录传统中断挂起状态；不要把状态位当成使能位 |
| `0x08～0x0b` | Revision ID／Class Code | 3 字节 Class Code 依次表示大类／子类／编程接口；本例 `0x010802` 对应存储控制器（`01`）、非易失存储（`08`）、NVM Express 接口（`02`），下一页的 `lspci` 会直接解码出 `[0108]` 与 `prog-if 02` |
| `0x0e` | Header Type | bit 7 为多功能标志（1 表示该 Device 下有多个 Function），低 7 位为 `0` 表示 Type 0、为 `1` 表示 Type 1 |
| `0x10～0x24` | BAR0～BAR5 | 6 个 32 位基址寄存器槽位；本例 BAR0 为 64 位窗口，占用 BAR0 与 BAR1 两个相邻槽位 |
| `0x2c～0x2f` | Subsystem Vendor／Device ID | 区分同一主控芯片被不同板卡厂做成的具体模组或子系统 |
| `0x34` | Capabilities Pointer | 指向传统 Capability 单向链表的首个节点字节偏移；本例为 `0x40` |
| `0x3c／0x3d` | Interrupt Line／Pin | 传统 INTx 引脚兼容信息；现代 NVMe 普遍走 MSI-X，不能凭这两字节判断当前实际中断模式 |

### 再看 `0x40` 与 `0x100`：为什么可选能力做成单向链表

前 64 字节之后，不同设备拥有的功能千差万别：有的支持热插拔和 SR-IOV，有的只有基本电源管理。

如果给每一种功能都分配固定偏移，4 KB 很快就会被空洞占满。PCIe 的解法是把可选功能组织成**单向链表**：用不到的能力不占空间，节点长度也按自身需要决定。

> Capability（能力结构）：PCI／PCIe 配置空间中用于声明某项可选硬件特性（如电源管理、MSI-X、PCIe 链路状态、AER 错误报告）的自描述寄存器块。多个 Capability 通过“偏移指针”首尾相连，供系统软件按 ID 动态遍历发现。

4 KB 配置空间里共存着两套独立的链表：

1. **传统 Capability 链（`0x40～0xff`，192 字节）**：遍历前先检查 `Status` 寄存器的 `bit 4` 是否为 `1`，再从 `0x34` 读出首节点偏移。每个节点的前两个字节固定为 **8 位 Capability ID** 和 **8 位 Next Pointer**（`0x00` 表示链表结束）。主实例 NVMe 的传统链如下：

```text
Status.Cap (bit 4) = 1
  └─ 0x34 (Cap Ptr) → 0x40：Power Management，ID = 0x01，Next = 0x50
                       └─ 0x50：MSI-X，ID = 0x11，Next = 0x70
                                └─ 0x70：PCI Express，ID = 0x10，Next = 0x00（链尾）
```

2. **Extended Capability 链（`0x100～0xfff`，3840 字节）**：不经过 `0x34`，而是固定从偏移 **`0x100`** 起步（需要通过 ECAM 才能访问）。每个节点的开头是一个 32 位头（`include/uapi/linux/pci_regs.h` 的 `PCI_EXT_CAP_ID`／`VER`／`NEXT` 宏）：低 16 位为 Extended Capability ID，bits `[19:16]` 为 4 位版本号，高 12 位 bits `[31:20]` 为下一节点的 4 字节对齐偏移（为 `0` 表示结束）。例如高级错误报告 AER 的扩展 ID 为 `0x0001`，其详细判读归 B-D.10.4。

其中，位于传统链 `0x70` 的 **PCI Express Capability（ID = `0x10`）** 存放了 10.1 见过的 `LnkCap／LnkSta`（本端链路能力与当前训练状态）。需要记住一条判断边界：二者数值不同只说明需要继续排查，不能凭单一寄存器就断定链路训练失败，高速链路的完整证据组留在 B-D.10.4。

### MSI 与 MSI-X：为什么 MSI-X 要把向量表搬进 BAR0

传统并行 PCI 依赖物理中断引脚（INTx），在 PCIe 串行链路上已经由消息中断 **MSI** 和 **MSI-X** 取代。二者都在传统 Capability 链表中声明自身能力与 `Enable` 控制位，但结构上有一个软件工程师最该记住的直觉差异：

- **MSI（ID = `0x05`）** 最多支持 32 个中断向量，共用同一个地址与基础数据，配置信息全部放在配置空间的 Capability 节点里；
- **MSI-X（ID = `0x11`）** 面向多核高并发设备（如多队列 NVMe），最多支持 **2048 个独立中断向量**，每个向量表项占 16 字节（含独立的 64 位目标地址、数据与屏蔽位），光向量表最大就需要 \(2048 \times 16~\text{B} = \textbf{32 KB}\)，**4 KB 的配置空间根本装不下！**

因此，MSI-X 在配置空间里只放一个 12 字节的“索引目录”：记录 `Enable`、向量数，以及用 **BIR（BAR Indicator，BAR 编号）** 和 **Offset** 指出真正的 **MSI-X Table** 与 **PBA（Pending Bit Array，待处理位数组）** 存放在哪一个 BAR 窗口内。本例 NVMe 的 MSI-X 向量表就放在 BAR0 偏移 `0x2000` 处，PBA 放在 BAR0 偏移 `0x3000` 处。

需要分清配置面与运行面：读出 MSI／MSI-X Capability 只能确认“设备支持哪些向量、当前是否使能”；系统能否成功分配中断向量、驱动选哪种模式以及怎样把每个 NVMe I/O 队列绑定到具体中断，属于 B-D.10.3 的驱动路径。

??? details "字段回查：MSI／MSI-X 的编码细节（Linux v6.6 `pci_regs.h`）"

    - **MSI**：`PCI_MSI_FLAGS`（节点内偏移 `0x02`）包含 `Enable`（bit 0）、设备声明的最大申请数 `QMASK`（bits `[3:1]`，编码为 \(2^n\)，上限 32）与软件实际启用的数量 `QSIZE`（bits `[6:4]`），两者要分开读；随后依次存放 32 位或 64 位 Message Address、Message Data 及可选屏蔽位。
    - **MSI-X**：`PCI_MSIX_FLAGS`（偏移 `0x02`）的低 11 位 `QSIZE` 采用**“实际向量数减 1”**编码，取值 `0～2047` 对应 `1～2048` 个向量；bit 15 为 `Enable`，bit 14 为 `Function Mask`。偏移 `0x04` 与 `0x08` 分别保存 Table 与 PBA 的位置，其低 3 位为 `BIR`（`0～5` 对应 BAR0～BAR5），高 29 位与 8 字节对齐后构成窗口内偏移。每个 16 字节表项依次为 `Lower Addr (0x0)`、`Upper Addr (0x4)`、`Data (0x8)` 和 `Vector Control (0xc)`。

### 顺带理清：PCI 软件兼容不等于旧驱动能驱动任意新设备

看到这里就能明白 PCIe 常说的“向后兼容 PCI 软件模型”到底兼容了什么：它兼容的是**前 256 字节的配置头布局、Domain:BDF 寻址以及 BAR 发现和资源分配这套总线框架**。操作系统和固件因此可以用同一套枚举骨架把新旧设备都纳入管理。

但总线模型兼容，**绝不等于**旧驱动可以直接操作任意新设备。驱动真正接管硬件还依赖三件事：Vendor ID／Device ID 或 Class Code 匹配、设备私有的业务寄存器和队列协议，以及驱动对该硬件版本行为的支持。一块 2003 年的 PCI 网卡和一块当代 PCIe 网卡可以共享同样的 Type 0 Header 和 BAR 探测流程，但业务寄存器布局完全不同；只有当硬件本身属于该驱动明确支持的兼容型号时，旧驱动才能继续工作。

> 💡 顺带提醒一件事：下一页用 `lspci` 看到的厂商和设备英文名称**并不是存在配置空间里的字符串**。配置空间里只有 16 位数字 ID，`lspci` 是靠本地 `pci.ids` 数据库翻译出名字；而 `Kernel driver in use`、NUMA node 和 IOMMU group 则来自 Linux 内核的运行状态。不要把整屏 `lspci` 输出都当成“直接读自硬件配置空间”。

---

## <span class="blue"> BAR0 怎样从 16 KB 需求变成可访问窗口

扫完身份和能力之后，枚举器要解决本页最核心的工程问题：**NVMe 控制器里的业务寄存器（比如 10.1 读取的 VS 寄存器）并不在配置空间里，软件怎样知道它需要多大一段内存地址窗口，又怎样把分配好的基地址交回给硬件？** 承担这项双向沟通的寄存器就是 **BAR**。

> BAR（Base Address Register，基地址寄存器）：位于 Type 0 Header 偏移 `0x10～0x24`（共 6 个 32 位槽位）的配置寄存器。它在枚举期扮演双重角色：探测阶段向软件报告设备需要的地址空间类型与大小；分配阶段保存系统为该窗口分配的 PCI 域起始基地址，供设备硬件做地址译码。

### 第一步：先读低 4 位属性，分清 32/64 位与 Prefetchable

拿到一个 Memory BAR 时，**低 4 位（bits `[3:0]`）是由硬件焊死的只读属性位，不参与表示地址**：

- **bit 0（空间类型）**：`0` 表示映射到 **Memory 空间**（MMIO，现代 PCIe 设备的主流）；`1` 表示老式 **I/O 空间**（此时地址掩码用 bits `[31:2]`，bit 1 保留，不套用下面两位）。
- **bits `[2:1]`（地址宽度）**：`00b` 表示 32 位地址（只占当前 1 个槽位，只能落在 4 GB 以下）；`10b` 表示 **64 位地址**，此时紧邻的下一个槽位（`BAR n+1`）用来存放高 32 位地址，**不再是一个独立的 BAR**（旧式 `01b` below-1-MB 类型已淘汰，本节不展开）。
- **bit 3（Prefetchable，可预取属性）**：`1` 表示可预取，`0` 表示不可预取。

**Prefetchable 是对硬件访问语义的硬承诺，而不是“开了就能提速”的性能开关。** 

标为可预取意味着：

1. 第一，CPU 或桥提前多读几个字节（读预取）**不能改变设备内部状态**（无读取副作用）；
2. 第二，上游桥和控制器在规范允许时可以把多次相邻写操作合并（写合并）。

像“读一次就自动清零的中断状态寄存器”或“每读一次就弹出一个数据的 FIFO（First In First Out，先进先出队列）”，如果错误标成 Prefetchable，预取读会悄悄把还没处理的数据或状态冲掉。

这与 [AMD PG213 的 BAR 说明](https://docs.amd.com/r/en-US/pg213-pcie4-ultrascale-plus/PF-BARs-Tab){: target="_blank" rel="noopener noreferrer"}以及 Linux v6.6 `include/linux/ioport.h` 对 `IORESOURCE_PREFETCH` 的注释（`No side effects`）完全一致。

### 第二步：为什么“写全 1”能测出大小并强制对齐？

很多教程把 BAR 探测简写成一句口诀“写 `0xFFFFFFFF` 再取反加 1”，读者背完了还是不知道为什么它能工作。其实背后只有一个非常朴素的**硬件电路设计**：

假如一块 NVMe 需要 **16 KB（\(2^{14} = \text{0x4000}\) 字节）** 的寄存器窗口，那么在访问这块窗口时，地址的**低 14 位（bits `[13:0]`）是用来选择窗口内部哪一个寄存器的偏移量**（比如 VS 寄存器偏移 `0x08`），而**高 50 位（bits `[63:14]`）才用来决定窗口的起始基地址**。

因此，芯片设计者在做这个 64 位 BAR 寄存器时：
- **只给高位（bits `[63:14]`）做了可写触发器**，用来存软件分配的基地址；
- **把低位中的 bits `[13:4]` 在电路上直接硬连线接地（只读恒为 `0`）**，bits `[3:0]` 硬连线为只读属性 `0x4`（`0100b`，即 64 位、不可预取、Memory）。

明白了这条物理事实，三条看似神奇的规律会同时打通：

1. **为什么写全 1 能读出大小**：软件往 BAR 写入全 1（`0xFFFFFFFF`）后，能存住 `1` 的位正是硬件做了触发器的基地址高位；写进去却立刻变回 `0` 的低位，正好暴露出窗口内部偏移占了多少位！
2. **为什么窗口大小必为 2 的幂**：从 bit 0 到某个最低可写位 bit \(N\) 之间全部硬连线为 `0`，窗口尺寸必然是 \(2^N\)（如 \(2^{14} = 16~\text{KB}\)）。
3. **为什么 BAR 基地址必须按窗口大小自然对齐**：因为硬件把 bits `[13:4]` 焊死成了 `0`，哪怕软件试图写入一个未按 16 KB 对齐的地址（例如 `0xf4001000`），低 14 位根本写不进去，基地址天然只能是 `0x4000` 的整数倍。

把这套原理落到主实例 NVMe 的 64 位 BAR0（占用 BAR0 与 BAR1 两个槽位），**完整安全探测必须先关闭解码再写全 1**（否则写入 `0xFFFFFFFF` 的瞬间，设备可能把高端内存地址误认成自己的窗口，导致总线地址碰撞）：

1. **保存原值并临时关解码**：读出并保存 `Command` 与 BAR0／BAR1 的原值，清除 `Command` 的 Memory／I/O 解码使能位；
2. **对 BAR0 写全 1 并读回，再恢复原值**：写入 `0xFFFFFFFF`，硬件保留高位可写位、低 10 位 `[13:4]` 仍为 `0`、属性位保持 `0x4`，因此读回 **`0xffffc004`**；
3. **对 BAR1 写全 1 并读回，再恢复原值**：因 `bits [2:1] = 10b` 是 64 位 BAR，继续对相邻槽位 BAR1 写 `0xFFFFFFFF`，高 32 位全部可写，读回 **`0xffffffff`**；
4. **清除低 4 位属性并合并，取反加 1 算尺寸**：

```text
高 DWORD（BAR1 读回）      0xffffffff
低 DWORD（BAR0 读回）      0xffffc004
清除低 4 位只读属性        0xffffc000
合并为 64 位地址掩码       0xffffffff_ffffc000
按 64 位取反加 1           ~0xffffffff_ffffc000 + 1 = 0x00000000_00004000 = 16,384 字节（16 KB）
```

5. **恢复 `Command` 解码位**：探测结束，硬件回到原状，软件已经拿到“64 位、不可预取、16 KB 内存窗口”的完整需求单。

下图把 BAR 的位段结构、上述探测读回以及随后的分配写回放在同一视图中，方便对照每个比特的角色变化：

![Memory BAR 属性位、硬件硬连线 0 探测读回与主实例 16 KB 分配写回全过程](svg/10.2-pcie-bar-layout.svg)

### 动手联动：BAR 探测步进、掩码计算器与 Capability 链表沙盘

下面的交互沙盘把本页两个最容易在脑中“绕晕”的过程合在一处：第一个标签页上半区单步回放 `__pci_read_base()` 探测与写回全流程，下半区可自由切换 BAR 大小、32/64 位、对齐错误和目标地址，实时检验自然对齐与两层地址过滤；第二个标签页可单步游走主实例的传统 Capability 链（`0x34→0x40→0x50→0x70`）、MSI-X 跳指 BAR0 表以及 `0x100` 扩展能力头。

<div class="interactive-demo">
  <iframe
    src="../html/10.2-pcie-bar-capability-lab.html"
    title="PCIe BAR 掩码探测、桥窗口校验与 Capability 链表沙盘"
    loading="lazy"
    style="width:100%;height:740px;border:0;"
  ></iframe>
</div>

### 落到 Linux v6.6：探测代码与“三层地址”写回机制

看懂了上面的硬件过程，再看 Linux v6.6 的真实实现就非常顺畅。BAR 探测位于 `drivers/pci/probe.c` 的 `__pci_read_base()`（第 176～250 行）；下面节选了完整安全流程的核心骨架（已核对本地 v6.6 源码）：

```c
/* drivers/pci/probe.c:187-250，Linux v6.6，__pci_read_base() 核心流程节选 */
if (!dev->mmio_always_on) {
    pci_read_config_word(dev, PCI_COMMAND, &orig_cmd);
    if (orig_cmd & PCI_COMMAND_DECODE_ENABLE)
        /* 探测前先关闭 I/O 与 Memory 解码，避免写全 1 时发生地址碰撞 */
        pci_write_config_word(dev, PCI_COMMAND, orig_cmd & ~PCI_COMMAND_DECODE_ENABLE);
}

pci_read_config_dword(dev, pos, &l);           /* 1. 保存低 32 位原值 */
pci_write_config_dword(dev, pos, l | mask);    /* 2. 写入全 1（mask = ~0） */
pci_read_config_dword(dev, pos, &sz);          /* 3. 读回硬件地址掩码（本例 0xffffc004） */
pci_write_config_dword(dev, pos, l);           /* 4. 立刻恢复低 32 位原值 */

/* 若为 64 位 BAR，再按相同顺序探测相邻高槽位 pos + 4（本例 BAR1 读回 0xffffffff） */
if (res->flags & IORESOURCE_MEM_64) {
    pci_read_config_dword(dev, pos + 4, &l);
    pci_write_config_dword(dev, pos + 4, ~0);
    pci_read_config_dword(dev, pos + 4, &sz);
    pci_write_config_dword(dev, pos + 4, l);
}

if (!dev->mmio_always_on && (orig_cmd & PCI_COMMAND_DECODE_ENABLE))
    pci_write_config_word(dev, PCI_COMMAND, orig_cmd); /* 5. 恢复原 Command 解码状态 */
```

完整函数还会处理读回全 `0xffffffff`（设备无响应或异常）和未实现 BAR（读回全 0）等错误路径，并调用 `pci_size()` 算出最终长度。注意这里的写全 1 是枚举器在关闭解码前提下执行的受控操作，**严禁对正在运行的设备用 `setpci` 手动写全 1 复现**；`setpci` 的安全只读核验见下一页。

接下来，整棵总线树扫描完成后，内核会为 BAR0 分配 PCI 域基地址 `0x00000000f4000000` 并写回硬件槽位：

```text
写回 BAR1（0x14） = 0x00000000          （高 32 位地址 bits [63:32]）
写回 BAR0（0x10） = 0xf4000004          （低 32 位基地址 0xf4000000 ＋ 只读属性 0x4）
生效的 PCI 域窗口 = [0xf4000000, 0xf4003fff]
VS 寄存器 PCI 地址 = 0xf4000000 + 0x08 = 0xf4000008
```

这里必须把**三层地址对象**彻底分开，这是嵌入式 ARM／RISC-V SoC 与 x86 移植时最容易踩坑的地方：

1. **BAR 原始值（PCI 域总线地址）**：写在硬件 BAR 寄存器里的地址，供 RC、桥和 Endpoint 在 PCIe 链路上做 TLP 路由与译码（本例 `0xf4000000`）；
2. **CPU 物理资源地址（`struct resource`）**：CPU 物理地址空间中看到的窗口起点。x86 平台上两者常常 1:1 相等，但许多嵌入式 SoC 的 PCIe 主控带内部地址转换单元（ATU，Address Translation Unit），并在设备树的 `ranges` 属性（描述子总线地址与父总线 CPU 物理地址映射偏移的规则表）里配置了非零偏移，此时 CPU 看到的物理地址与 BAR 里的值并不相同；
3. **内核虚拟地址（`void __iomem *`）**：开启 MMU 后，驱动调用 `pci_iomap()` 建立页表映射得到的虚拟指针，`readl()` 真正传入的是它。

Linux v6.6 正是用这对双向转换函数维护第 1 层与第 2 层的映射：

- 探测建账时，`drivers/pci/probe.c:287` 调用 `pcibios_bus_to_resource()` 把 PCI 域总线地址转成 CPU 物理资源地址，记入 `pci_dev.resource[]`；
- 分配写回时，`drivers/pci/setup-res.c:56-123` 的 `pci_std_update_resource()` 先调用 `pcibios_resource_to_bus()` 把内核资源地址转回 PCI 域地址，**并且对 64 位 BAR 会先暂时关闭 `Command.Mem` 解码（防止先写完低 32 位、还没写高 32 位时产生“半截地址撕裂”冲突）**，依次写回 BAR0、BAR1 并读回校验，最后恢复解码。

因此，写驱动时**绝不能直接读取 BAR 原始值去访问内存**，而应统一经由 `pci_resource_start()` 取得资源侧地址，再用 `pci_iomap()` 映射后访问。

### 第三步：BAR 还必须完整落入上游桥的 1 MB Memory 窗口

配好 NVMe 的 BAR0 之后，CPU 访问 `0xf4000008` 就能直接到 SSD 了吗？还差上游桥那一关。

上页讲过，Type 1 桥用 `Primary／Secondary／Subordinate` 三个总线号决定**配置事务（Configuration TLP）**往哪条下游总线送；但设备真正开始工作后，CPU 访问 BAR0 发出的是 **Memory 读写事务（Memory TLP）**，桥靠的不是总线号，而是配置头偏移 `0x20～0x23` 的 **Memory Base／Memory Limit**（不可预取内存窗口）和 `0x24～0x2f` 的 **Prefetchable Memory Base／Limit**（可预取内存窗口）。

> 💡 为什么本例 NVMe 的 BAR0 只有 16 KB，Root Port `60:01.2` 的桥窗口却开成了 `0xf4000000～0xf40fffff` 整整 **1 MB**？<BR>
> 翻开 Linux v6.6 `drivers/pci/setup-bus.c:608-625` 的 `pci_setup_bridge_mmio()` 就一目了然：Type 1 桥的 `PCI_MEMORY_BASE`（16 位）与 `PCI_MEMORY_LIMIT`（16 位）硬件上**只编码地址的高 12 位（bits `[31:20]`）**，Base 低 20 位默认补 `0x00000`，Limit 低 20 位默认补 `0xFFFFF`。这意味着普通桥的 Memory 转发窗口天然以 **1 MB（\(2^{20}\)）为最小对齐粒度**：下游哪怕只有一个 16 KB 的 BAR，上游桥也至少要开出 1 MB 的转发窗。

在 Linux v6.6 中，`drivers/pci/setup-bus.c` 的 `pci_bus_size_bridges()`／`pci_bus_assign_resources()` 会自底向上汇总每座桥下游全部设备的 BAR 需求、向上按 1 MB 对齐配置桥窗口，再由 `drivers/pci/setup-res.c` 把各个 BAR 地址写回设备。桥窗口和 BAR 是同一套资源分配算法的两个层次，绝不是两张互不相干的地址表。

下图从外向内展示这四层包含关系与两条对照路径（绿色放行 vs 红色拦截）：

![主控资源池、Root Port 1 MB Memory 桥窗口、NVMe 16 KB BAR0 与 VS 地址的两层过滤关系](svg/10.2-pcie-bridge-window.svg)

对照图中两条地址流向：

- **命中路径 `0xf4000008`**：第 1 关落入 Root Port 桥窗口 `[0xf4000000, 0xf40fffff]`，桥把 Memory Read TLP 转发到下游 `Bus 0x62`；第 2 关落入 NVMe BAR0 `[0xf4000000, 0xf4003fff]` 且 `Command.Mem = 1`，NVMe 认领并返回 VS 寄存器值。
- **桥窗外对照 `0xf5000000`**：即使它位于主控可用资源池内，也不在 Root Port `60:01.2` 的转发窗口中，该桥不会把它送往 `Bus 0x62`（注：该对照仅用于演示包含检查失败，不能仅凭单一地址未响应就推断实机上的唯一故障原因）。

如果遇到主控资源池耗尽、自然对齐不满足或上游桥窗口放不下下游 BAR，Linux 不会偷偷塞一个错误地址进去，而是把对应 `struct resource` 标记为 `IORESOURCE_UNSET`（未分配）并打印日志。当驱动后续尝试启用设备时，`drivers/pci/setup-res.c:478-508` 的 `pci_enable_resources()` 会检查到 `IORESOURCE_UNSET` 或 `!r->parent`（未认领），直接返回 **`-EINVAL`** 拦住启动流程。遇到这类报错，应按日志排查主控窗口、桥窗口预留和资源冲突，切忌手动强改 BAR 寄存器。

---

## <span class="blue"> 重新插入后，旧对象和旧地址为什么不能沿用

前面两页都围绕“开机静态枚举一次”展开。但只要涉及支持热插拔的插槽（如服务器 U.2 NVMe 盘位或外部 PCIe 扩展盒），“枚举”就不再是一次性开机动作，而是一个**随插拔重建的对象生命周期**：

1. **拔除阶段（释放旧对象）**：槽位检测到设备移除后，热插拔服务（如 `pciehp`）与 PCI Core 通知驱动执行 `remove()`，解除 MMIO 映射与中断绑定，回收旧 `pci_dev` 占用的总线号和 BAR 资源账本；
2. **新卡插入阶段（重新走完物理与枚举闭环）**：新设备插入后，硬件必须重新完成供电、参考时钟、复位释放和 LTSSM 链路训练进入 L0，随后 PCI Core 在该槽位对应的下游总线上重新发起扫描：重读 Vendor／Device ID、新建 `pci_dev`、重新探测 BAR 尺寸并从上游桥窗口中分配资源；
3. **重新绑定阶段（新状态生效）**：即使新插回的是同一块 SSD、拿到的 BDF 和 BAR0 地址碰巧还是 `0000:62:00.0` 与 `0xf4000000`，软件侧也必须把它当成**全新的设备对象与全新映射**，让驱动重新经历 `probe()` 初始化队列、DMA 和 MSI-X 中断，绝不能复用拔出前遗留的虚拟地址指针或中断状态。

同样需要注意证据与平台边界：10.1 提到的物理在位信号（`PRSNT#`）和配置空间的 `Slot Capabilities／Slot Status` 只说明各自层面的在位状态，不能代替“重新枚举已完成”；在不支持热插拔的普通板卡上意外拔卡，也不能指望仅靠链路重新训练就能自动恢复。驱动侧的 `remove()` 与异常清理归 B-D.10.3，受控插拔与 `pciehp` 实战日志归 B-D.10.4。

---

## <span class="blue"> 本节总结

配置空间的 4 KB 布局兼顾了历史兼容与未来扩展：前 64 B 标准 Header 按 Type 0／Type 1 分叉出 Endpoint 资源与桥路由职责，`0x40` 起的传统 Capability 链和 `0x100` 起的扩展 Capability 链把可选功能按需挂接起来；PCI 软件兼容保证的是这套总线发现与配置模型，而不是让旧驱动直接兼容新设备。

BAR 探测的本质是硬件把低位偏移硬连线为只读 `0`，这一设计同时决定了“先关解码写全 1 读掩码”“大小必为 2 的幂”和“基地址必须自然对齐”。主实例 NVMe 经 16 KB 探测得到 `0xf4000000～0xf4003fff`，并完整落入 Root Port 1 MB 粒度的桥窗口 `0xf4000000～0xf40fffff`，10.1 的 VS 寄存器读取由此落在 `0xf4000008`。

工程中始终要分清 BAR 原始值、CPU 物理资源地址和内核虚拟地址这三层对象，并在设备热插拔重新枚举后彻底重建对象与映射。

### 速查表

| 核心概念 | 本页应记住的机制与判断 |
|---|---|
| 4 KB 配置空间 | `0x00～0x3f`（64 B Header）＋`0x40～0xff`（192 B 传统 Capability）＋`0x100～0xfff`（3840 B 扩展 Capability） |
| Type 0／1 Header | 前 64 B 的寄存器排版（Endpoint 6 BAR vs 桥总线号与转发窗），不要与线上 Type 0／1 配置包混用 |
| Capability 双链表 | 传统链看 `Status[4]` 从 `0x34` 走 8 位 `Next`；扩展链固定从 `0x100` 走 12 位 `Next`（需 ECAM 访问） |
| MSI vs MSI-X | MSI（最多 32 向量）全在配置空间；MSI-X（最多 2048 向量×16 B=32 KB）在配置空间只留目录，向量表放 BAR 窗口 |
| BAR 硬件直觉 | 窗口低 \(N\) 位硬件硬连线为 `0` → 写全 1 读回掩码、`~mask+1` 得 \(2^N\) 尺寸、基址强制按 \(2^N\) 自然对齐 |
| 安全探测与写回 | 探测前与 64 位 BAR 写回前均由内核短暂关闭 `Command` 解码防地址碰撞／撕裂，禁止用 `setpci` 手动写全 1 |
| 三层地址对象 | BAR 原始值（PCI 域总线地址）≠ CPU 物理资源地址（`pci_resource_start`）≠ 内核虚拟地址（`pci_iomap`） |
| 桥窗口与失败保护 | Type 1 桥 Memory Base／Limit 按 1 MB 粒度编码；BAR 未分配或未认领时 `pci_enable_resources()` 返回 `-EINVAL` |
| 重新枚举边界 | 热插拔后旧对象与旧映射失效，即使 BDF／BAR 数值巧合相同，也须按新对象重走 `probe()` |

### 本节自查

??? details "Q1. 为什么 Header Type = 1 不能解释成“这个端口正在发送 Type 1 配置包”？"
    Header Type 是配置空间偏移 `0x0e` 的寄存器排版标识，低 7 位为 1 表示该 Function 是桥设备，使用包含 `Primary／Secondary／Subordinate` 与桥窗口的 Type 1 Header。Type 0／1 Configuration TLP 则是线上配置访问的事务路由类型，取决于当前路径与目标总线关系，二者属于完全不同的维度。

??? details "Q2. 为什么往 64 位 BAR0 写入全 1 后读回 `0xffffc004`（高槽位读回 `0xffffffff`），就能同时推出窗口大小为 16 KB 且基地址必须按 16 KB 对齐？"
    低 4 位 `0x4`（`0100b`）是只读属性，表示 64 位、non-prefetchable Memory BAR。清除低 4 位并合并高 DWORD 得到地址掩码 `0xffffffff_ffffc000`，说明 `bits [13:4]` 在硬件电路上硬连线只读为 `0`，最低可写地址位是 bit 14；取反加 1 得 `0x4000`（\(2^{14} = 16~\text{KB}\)）。正因为低 14 位无法写入非零值，分配给该 BAR 的基地址天然只能是 16 KB 的整数倍。

??? details "Q3. 为什么本例 NVMe 的 BAR0 只有 16 KB，Root Port `60:01.2` 的上游桥窗口却需要开出 1 MB？把 BAR 原始值直接当 CPU 物理地址访问又会出什么问题？"
    第一，Type 1 桥的 `Memory Base (0x20)` 与 `Memory Limit (0x22)` 在硬件上只编码地址的高 12 位（bits `[31:20]`），因此普通 Memory 桥窗口的最小硬件对齐粒度就是 1 MB，必须完整覆盖下游 16 KB 的 BAR0。第二，BAR 里存的是 PCI 域总线地址，在带地址转换（如设备树 `ranges` 非零偏移）的嵌入式 SoC 上，它与 CPU 物理资源地址并不相等，且开启 MMU 后还必须映射到内核虚拟地址；驱动应通过 `pci_resource_start()` 和 `pci_iomap()` 访问，而不是直接使用 BAR 原始值。

??? details "Q4. 既然 PCIe 保留了 PCI 的配置空间与 BAR 模型，旧 PCI 网卡驱动能否直接驱动当代 PCIe 网卡？为什么 MSI-X 要把中断向量表放到 BAR 窗口里而不是留在配置空间里？"
    第一，不能。PCIe 兼容的是设备发现、配置空间和 BAR 分配这套总线框架，但具体驱动仍需匹配设备 ID 并操作目标网卡私有的业务寄存器和队列协议，只有明确兼容的硬件才能沿用旧驱动。第二，MSI-X 最多支持 2048 个独立向量，每项 16 字节共 32 KB，4 KB 的配置空间根本放不下，因此配置空间只保留 12 字节目录（含 BIR 与 Offset），把向量表和 PBA 放在 BAR 映射的内存窗口中。

继续阅读：[枚举结果核验](B-D.10.2_PCIe枚举与配置空间_verification.md)，用只读工具 `lspci`、sysfs 和 `setpci` 交叉核对该 Function 的身份、BAR、Capability 和驱动绑定状态。
