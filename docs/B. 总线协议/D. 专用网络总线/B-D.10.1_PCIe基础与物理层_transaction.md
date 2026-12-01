# B-D.10.1 PCIe 基础与物理层：事务与软件模型

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：30 分钟

## <span class="blue"> 本节导读

[上一页](B-D.10.1_PCIe基础与物理层.md)已经让同一条 Gen4 RC—NVMe 链路完成训练并进入 L0。链路可用之后，软件最关心的不再只是有没有波形，而是：一次寄存器读怎样从一条 Linux 访问变成 PCIe 事务，数据又怎样通过完成包（Completion）返回。

本页沿一笔最小操作回答这个问题：CPU 对 NVMe 的 BAR0 寄存器窗口执行一次 **32 位内存读（Memory Read）**，读取窗口内偏移 `0x08` 的 VS（Version）寄存器，最后得到 `0x00010400`。

主实例继续使用教学构造，不绑定真实板卡：NVMe Endpoint 为 `0000:62:00.0`，BAR0 是 16 KB、64 位、non-prefetchable 内存窗口，已分到 PCI 域地址 `0x00000000f4000000`；控制器报告 NVMe 1.4。枚举和 BAR 映射已经完成，分配过程归 B-D.10.2。地址和返回值用于演示，不是实测结果。

![aa](images/10.1-bdf.png)

`0000:62:00.0` 用 Domain:BDF（Domain:Bus.Device.Function）定位一个 Function。Function 是拥有独立配置空间和驱动绑定关系的功能单元，BDF 分别给出总线、设备和功能号。<br>
PCI 域地址由 RC 和沿途桥用于路由 Memory 请求，不必然等于 CPU 物理地址；`non-prefetchable` 表示不应以预取方式访问这个寄存器窗口，避免预取引入寄存器副作用，详细属性位归 B-D.10.2。

本节覆盖：配置空间与 BAR 窗口的区别、`readl()` 的软件起点、PCIe 三层分工、Memory Read 与 Completion 的完整往返、请求字段、链路校验与重传，以及 Posted 与 Non-Posted 的完成模型。

先连续走完一次正常 VS 读取，再按需放大字段和可靠性细节。真实 NVMe 复合读取和 Completion 异常取证移到[下一页](B-D.10.1_PCIe基础与物理层_nvme.md)；PCI 软件模型与旧驱动兼容边界归 B-D.10.2。

---

## <span class="blue"> 先把访问对象落到两个地址空间

“读取偏移 `0x08`”本身没有说明读的是哪里。配置空间和 BAR 窗口都按偏移组织寄存器，但用途不同：

- **配置空间**保存 PCIe 统一规定的身份、Header、BAR、Capability 等字段，`setpci` 可以按配置偏移读取；
- **BAR 窗口**是设备通过 BAR 暴露给软件的寄存器或数据区域，窗口内部布局由相应设备协议定义。本例的 VS 就是 NVMe 规范定义的控制器寄存器，与 FPGA 厂商在自定义 BAR 窗口中放置寄存器是同一类关系。

![配置空间与 NVMe BAR0 窗口中同名偏移的区别](svg/10.1-pcie-address-spaces.svg)

图中左侧的 BAR0 槽位只负责描述窗口，右侧才是窗口内部的寄存器。<br>
窗口起点的 CAP（Controller Capabilities，控制器能力）描述控制器能力，VS 则报告控制器支持的 NVMe 规范版本，本页只展开 VS。

![aa](images/10.1-configspace.png)

Type 0 Header 是 Endpoint 等普通 Function 使用的配置头布局，Type 1 Header 是 Root Port 或 Switch 端口等桥使用的布局。

### 驱动里的同一个动作

Linux v6.6 的 NVMe 驱动在 `nvme_pci_configure_admin_queue()` 中直接读取 VS。<br>
下面是 [`drivers/nvme/host/pci.c:1726-1727`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1726-1727"} 的真实节选：

```c
dev->subsystem = readl(dev->bar + NVME_REG_VS) >= NVME_VS(1, 1, 0) ?
                         NVME_CAP_NSSRC(dev->ctrl.cap) : 0;
```

`dev->bar` 是驱动已经建立的 BAR0 映射起点，`NVME_REG_VS` 在 `include/linux/nvme.h` 中定义为 `0x0008`。<br>
因此，`readl(dev->bar + NVME_REG_VS)` 与后文“验证回查”中的 `pcimem .../resource0 0x08 w` 描述的是同一个目标：BAR0 内部偏移 `0x08` 的 32 位 NVMe 版本寄存器。`NVME_VS(1, 1, 0)` 组合出用于比较的版本号，`NVME_CAP_NSSRC(...)` 检查另一项控制器能力。

> BAR（Base Address Register，基址寄存器）：配置空间中描述设备地址窗口的寄存器。BAR 原始值、CPU 侧资源地址和映射后的内核虚拟地址不是同一个对象；驱动应使用 PCI 资源接口和合适的映射接口，不把 BAR 原始值直接当成虚拟地址。

<!-- -->

> MMIO（Memory-Mapped I/O，内存映射输入输出）：CPU 用访问内存地址的方式访问设备寄存器。对软件而言是一次 load 或 `readl()`，对 PCIe 而言则需要由 RC 生成 Memory Read 事务。可移植驱动通过 `readl()`／`writel()` 访问 `__iomem` 指针，不用普通指针解引用代替这些访问接口。

---

## <span class="blue"> 先建立三层分工，再跟随同一个包

上一节只说明软件要读 BAR0＋`0x08`，还没有说明这个请求怎样到达设备。<br>
PCIe 把这件事拆给三层，各层回答的问题不同：

| 层 | 在本笔 VS 读取中回答的问题 | 对应对象 |
|---|---|---|
| 事务层 | 读哪里、读多少、结果属于哪笔请求 | Memory Read Request、Completion、地址和请求匹配 |
| 数据链路层 | 这段 Link 上是否收对，损坏怎样重发，对端是否有接收空间 | 序列号、链路校验、确认、重传、接收信用 |
| 物理层 | 包怎样变成线上符号并经 Lane 发出 | 编码、串化、Gen4 x4 Link |

> TLP（Transaction Layer Packet，事务层数据包）：PCIe 表达内存读写、配置读写、消息和 Completion 等事务的基本数据包。头部描述事务类型、地址、长度和路由所需信息，某些 TLP 还携带数据载荷。

三层不是三个可以任意调换顺序的名词。<br>
发送侧先由事务层形成 TLP，再由数据链路层添加逐跳传输信息，最后由物理层发送；接收侧按相反顺序还原。

下面仍沿同一个 VS 读取，不更换地址、设备或返回值。

---

## <span class="blue"> 先给全路：一次 VS 读取怎样返回 0x00010400

交互图从真实 `readl()` 开始，逐步展开地址、Request、链路封装、Endpoint 和 Completion。<br>
使用“下一步”可以停在某一层核对，播放只用于串联状态，不代替后面的文字推演。

<div class="interactive-demo">
  <iframe
    src="../html/10.1-pcie-mmio-transaction.html"
    title="一次 NVMe VS 读取：从 MMIO 到 Completion"
    loading="lazy"
    style="width:100%;height:620px;border:0;"
  ></iframe>
</div>

静态路径先压缩成两次方向相反的传输。<br>
RC 与 Endpoint 之间的每一段都经过事务层、数据链路层和物理层，不是绕过这些层次的一对一直接连接。

```mermaid
sequenceDiagram
    autonumber
    participant CPU as CPU／驱动
    participant RC as Root Complex
    participant EP as NVMe Endpoint
    CPU->>RC: readl(BAR0＋0x08)
    Note over RC: 目标地址＝0xF4000008，生成 Memory Read Request
    RC->>EP: Requester ID＋Tag＋地址＋Length＝1 DW
    Note over RC,EP: 发送侧链路层封装和物理层编码，接收侧解码并校验
    Note over EP: 地址命中 BAR0＋0x08，读取 VS
    EP-->>RC: Completion TLP，携带相同 Requester ID／Tag 和 VS 数据
    Note over RC,EP: 回程同样按发送封装、物理传输、接收校验处理
    RC-->>CPU: MMIO 读完成，得到 0x00010400
```

缺少第二段，CPU 的这次读取就不能正常完成。<br>
链路层的接收确认只针对这段 Link，Completion 才完成这笔 Non-Posted 事务，两者不能互相替代。

### 1. CPU 发起 MMIO 读

驱动对已经映射的 BAR0 窗口执行 `readl(dev->bar + NVME_REG_VS)`。CPU 不需要组装 TLP，它看到的是一次地址访问；RC 负责把访问转换为 PCIe Memory Read Request。

本例只读 4 字节，因此正常时只需一个携带 4 字节数据的 Completion。更大的 Memory Read 可能由多个 Completion 分段返回，不能用本例推成所有读取都只有一个回程包。

### 2. RC 在事务层生成 Request TLP

Memory Read Request 不携带 VS 数据，因为数据尚且在设备中。它至少要携带：

- 地址与长度：目标是 `0xf4000008`，`Length=1 DW`，对应 4 字节；
- Requester ID：标识请求者，并参与 Completion 的回程路由；
- Tag：在同一个请求者的多个未完成事务中标识这一笔请求。

这里要分开三个动作：

1. Request 按目标地址沿下游路径找到目标 Endpoint；
2. Completion 按 Requester ID 沿回程找到原请求者；
3. 请求者再用 Tag 找到本地挂起的那笔读取。

本例 RC 与 NVMe 直连，没有 Switch 逐跳选择；经过桥或 Switch 时所需的地址窗口和总线范围归 B-D.10.2。

Tag 也不是设备的永久身份：RC 发出请求前登记挂起状态并分配 Tag；收齐 Completion，或请求因超时等原因终止后，清除挂起状态并按实现规则回收 Tag。原请求尚未终止时，不能把同一 Tag 再分给另一笔请求。

### 3. 数据链路层完成这一段 Link 的正常交接

发送侧为 TLP 添加 Sequence（链路序号）和 LCRC（Link CRC，链路循环冗余校验），接收侧据此检查这段 Link 上的包是否按序、完整地到达。这里的正常路径只要求知道：链路层负责逐跳交接，不能把它的接收确认当成 NVMe 已经返回 VS。

若校验失败，发送侧可以重发仍保存在重传缓冲区中的包；接收信用则限制发送方不能越过对端的可用接收空间。完整的失败重传和信用更新放在正常路径之后，读者可以先完成这次 VS 读取，再回来展开。

### 4. 物理层把包变成线上符号

物理层完成编码、串化和发送。Gen4 使用 128b/130b，4 条 Lane 协同传输这条 Link 的数据；接收端再完成相反过程。

上一页计算的 Gen4 x4 理论带宽描述这里的传输能力，但它不能说明 VS 读取需要多长时间。一次 4 字节寄存器读还包含包头、链路控制和往返延迟，不能用 `4 ÷ 7.877 GB/s` 推算完整耗时。

### 5. Endpoint 命中 BAR0＋0x08

Endpoint 接收并校验包后，事务层根据事务类型和地址识别：这是一次 Memory Read，目标落在自己的 BAR0 窗口内，偏移为 `0x08`。

NVMe 控制器随后读取 VS。教学假设控制器支持 NVMe 1.4，各字段为：

```text
VS[31:16] = 0x0001  Major Version
VS[15:08] = 0x04    Minor Version
VS[07:00] = 0x00    Tertiary Version
合并结果  = 0x00010400
```

如果地址不落在有效窗口，或设备不能完成该请求，结果就不再是这条正常路径；[下一页](B-D.10.1_PCIe基础与物理层_nvme.md)会在真实 NVMe 读取之后处理这类异常。

### 6. Endpoint 返回 Completion TLP

Endpoint 生成 Completion TLP，写入原请求的 Requester ID 和 Tag，并携带 `0x00010400`。Completion Status 表示事务是否成功完成；只有 Successful Completion 才对应本例的正常 VS 返回。

回程同样经过数据链路层和物理层。RC 收到 Completion 后，用 Requester ID／Tag 找到此前挂起的 MMIO 读，再把数据交回 CPU。

### 7. CPU 得到结果

CPU 的 32 位读取最终得到 `0x00010400`。软件可以据此判断设备报告的 NVMe 版本，但不能仅凭这个值推断 SSD 的实际读写速度、健康状态或链路速率。

至此，正常路径形成完整闭环：

```text
readl(dev->bar + NVME_REG_VS)
→ RC 生成 Memory Read Request TLP
→ Endpoint 命中 BAR0＋0x08
→ Completion TLP 携带 VS
→ CPU 得到 0x00010400
```

真实驱动最直接的软件观察点是这次 MMIO 读取的返回值，具体驱动访问归 B-D.10.3；普通 `lspci` 主要呈现配置空间和能力状态，不能证明本例线上 Request／Completion 的细节。<br>

---

## <span class="blue"> 放大同一笔事务：字段与逐跳封装

### Request 与 Completion 的字段怎样配合

下图把 Request 和 Completion 展开到 DW（Double Word，双字，4 字节）级。<br>
BAR0 的 64 位属性描述窗口可表达的地址范围，并不要求每笔请求都使用 4DW 头；本例实际目标地址 `0xf4000008` 仍在 32 位地址范围内，因此 Request 使用 3DW 头。

> “32 位读取”指数据宽度，“32 位地址”指地址格式，两者也不是同一个概念。

![32 位地址的 Memory Read Request 与 Completion with Data 头部字段对照，Requester ID 和 Tag 用于匹配](svg/10.1-pcie-memory-read-tlp-headers.svg)

读图时先看两侧头部的总长度都是 12 B。左侧 Request 的 DW1 提供 Requester ID／Tag，DW2 提供目标地址，后面没有数据；右侧 Completion 的 DW1 给出 Completer ID、Completion Status 和 Byte Count，DW2 复制原请求的 Requester ID／Tag，最后才是 4 字节 VS 数据。R 表示保留位，字段下方的数字是位宽。

**Fmt／Type** 共同决定包类型、头部长度以及是否带数据；**First BE／Last BE** 标记首末 DW 中哪些字节有效；**Completer ID** 标识返回 Completion 的设备；**BCM** 是 Byte Count Modified，本例为 0；**Lower Address** 记录返回数据起始地址的低位，不承担 Requester ID／Tag 的匹配职责。

*布局依据：AMD WP350 v1.2 第 4 页 Figure 3；Completion 字段另经 [AMD PG213](https://docs.amd.com/r/en-US/pg213-pcie4-ultrascale-plus/Requester-Completion-Descriptor-Format){: target="_blank" rel="noopener noreferrer"} 核对。改绘图用于本例，不是抓包。*

再看封装层次：上面的字段图只展开事务层组装的 TLP，下图展开同一份内容在一段 Link 上被数据链路层封装后的样子。Sequence 是 2 字节的链路序号，LCRC 是 4 字节的逐段链路校验，ECRC 则是 4 字节的可选端到端校验。

<svg viewBox="0 0 1000 370" xmlns="http://www.w3.org/2000/svg" style="max-width:1000px;width:100%">
<title>TLP 头部、数据、ECRC 与逐段 Link 封装的字节长度</title>
<text x="500" y="26" text-anchor="middle" font-size="15" fill="currentColor">事务层组装的 TLP（框宽仅示意，字段内标字节数）</text>
<rect x="35" y="55" width="460" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/>
<text x="265" y="86" text-anchor="middle" font-size="15" fill="currentColor">Header＝12 B</text>
<text x="265" y="112" text-anchor="middle" font-size="12" fill="currentColor">本例 Request／Completion 均为 3DW</text>
<rect x="495" y="55" width="290" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/>
<text x="640" y="86" text-anchor="middle" font-size="15" fill="currentColor">Data＝0 B／4 B</text>
<text x="640" y="112" text-anchor="middle" font-size="12" fill="currentColor">Request 无数据／Completion 携带 VS</text>
<rect x="785" y="55" width="180" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="5 3"/>
<text x="875" y="86" text-anchor="middle" font-size="15" fill="currentColor">ECRC＝4 B</text>
<text x="875" y="112" text-anchor="middle" font-size="12" fill="currentColor">可选端到端校验</text>
<line x1="500" y1="145" x2="500" y2="182" stroke="currentColor" stroke-width="1.5"/>
<polygon points="500,182 493,169 507,169" fill="currentColor"/>
<text x="500" y="169" text-anchor="middle" font-size="12" fill="currentColor">数据链路层在每段 Link 上添加 Sequence 与 LCRC</text>
<rect x="20" y="200" width="140" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/>
<text x="90" y="231" text-anchor="middle" font-size="14" fill="currentColor">Sequence＝2 B</text>
<text x="90" y="257" text-anchor="middle" font-size="12" fill="currentColor">逐段 Link 序号</text>
<rect x="160" y="200" width="400" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/>
<text x="360" y="231" text-anchor="middle" font-size="15" fill="currentColor">TLP Header＝12 B</text>
<text x="360" y="257" text-anchor="middle" font-size="12" fill="currentColor">来自事务层</text>
<rect x="560" y="200" width="240" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/>
<text x="680" y="231" text-anchor="middle" font-size="14" fill="currentColor">Data＝0 B／4 B</text>
<text x="680" y="257" text-anchor="middle" font-size="12" fill="currentColor">Request／Completion</text>
<rect x="800" y="200" width="90" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-dasharray="5 3"/>
<text x="845" y="231" text-anchor="middle" font-size="13" fill="currentColor">ECRC＝4 B</text>
<text x="845" y="257" text-anchor="middle" font-size="12" fill="currentColor">可选</text>
<rect x="890" y="200" width="90" height="78" rx="4" fill="none" stroke="currentColor" stroke-width="1.5"/>
<text x="935" y="231" text-anchor="middle" font-size="14" fill="currentColor">LCRC＝4 B</text>
<text x="935" y="257" text-anchor="middle" font-size="12" fill="currentColor">逐段 Link 校验</text>
<text x="500" y="330" text-anchor="middle" font-size="13" fill="currentColor">Sequence＝2 B，LCRC＝4 B；它们是链路层封装，不是事务层 Header 字段</text>
</svg>

Memory Read Request 只有头部，没有 VS 数据；Completion 才在本例的 Data 位置携带 4 字节 VS。Sequence 和 LCRC 服务于每一段 Link，不能把它们画成所有路径共享不变的端到端字段。

??? details "深入：链路校验、重传与流控"

    > DLLP（Data Link Layer Packet，数据链路层数据包）：数据链路层自身使用的控制包，用于 TLP 的 ACK／NAK、流控和电源管理等，不承载本例的 VS 用户数据。

    发送侧在 TLP 外增加序列号和 LCRC（Link CRC，链路循环冗余校验），接收侧据此检查这段 Link 上是否出现损坏。TLP 还可以选择携带端到端循环冗余校验（ECRC），它与 LCRC 不是一回事：

    | 校验 | 作用范围 | 本页需要区分的重点 |
    |---|---|---|
    | LCRC | 每一段 PCIe Link | 数据链路层用它检查链路传输是否损坏，Switch 的每一跳分别处理 |
    | 可选 ECRC | 请求者与最终完成者之间 | 用于端到端完整性检查，不替代逐跳 LCRC |

    > ACK／NAK：接收方对链路包确认或否认的 DLLP。ACK 表示相应 TLP 已在这段 Link 上被正确接收，NAK 表示需要重传；ACK 不表示设备业务操作已经成功。

    <!-- -->

    > Replay buffer（重传缓冲区）：发送侧保存尚未得到确认的 TLP 的缓冲区。收到 NAK 或出现需要重放的条件时，发送侧可以重新发送保存的包；收到相应 ACK 后，这些包才能从缓冲区清除。

    下面用 `SEQ=5` 演示一次校验失败后的重传。这里仍是 Request 或 Completion 在一段 Link 上的传输过程，不是 NVMe 重新执行一次 VS 读取。

    ```mermaid
    sequenceDiagram
        participant S as 发送端
        participant R as 接收端
        S->>R: TLP，SEQ=5
        Note over R: LCRC 校验失败
        R-->>S: NAK
        Note over S: Replay Buffer 中仍保留 SEQ=5
        S->>R: 重发 TLP，SEQ=5
        Note over R: 本次 LCRC 校验通过
        R-->>S: ACK，AckNak_SEQ_NUM=5
        Note over S: 清除 Replay Buffer 中截至 SEQ=5 的包
    ```

    完整过程是：接收方发现 `SEQ=5` 的 LCRC 校验失败后返回 NAK；发送方从 Replay Buffer 取出同一 TLP，仍以 `SEQ=5` 重发，因为它还是同一份链路层数据；接收方本次校验通过并返回 ACK；发送方收到 ACK 后才清除对应缓冲。

    序号有两个容易混淆的位置：接收端内部的 `NEXT_RCV_SEQ` 在正确接收 `SEQ=5` 后更新为 6，表示下一期望；线上 ACK DLLP 的 `AckNak_SEQ_NUM` 使用 `NEXT_RCV_SEQ-1`，因此本例填 5。它确认截至 `SEQ=5` 已正确接收的 TLP，发送端据此清除 `SEQ=5` 及此前仍未确认的 TLP。

    <!-- -->

    > 流控信用（Flow Control Credit）：接收方把可用接收缓冲空间通告为信用，发送方只有拥有足够信用时才能发送相应类别的 TLP。接收方释放缓冲后继续用 DLLP 更新信用，避免发送方仅凭自身速度把对端缓冲压满。

    以本例下行 Request 为例，Endpoint 先通告自己可接收这类请求的信用；RC 发出 Request 后扣减本地记录的可用信用；Endpoint 把 Request 交给事务层并释放对应接收缓冲后，再用 UpdateFC DLLP 通告新增信用。反方向的 Completion 使用 Completion 类别的信用，不与 Request 共用同一类别。信用只回答对端是否有接收空间，不代替 ACK 的正确接收确认。

    本例的 Request 和 Completion 都受这些机制约束。它们提供的是**逐段链路的传输可靠性**，不能保证设备永不出错，也不能代替事务层的成功／失败状态。

---

## <span class="blue"> Posted 与 Non-Posted：从真实读写动作看完成模型

看同一块 NVMe 上的两个软件动作：前面已经完成的 VS 读取，以及用于对照的提交队列门铃写。<br>
第二个动作只用于比较完成模型，详细复合读取放在下一页：

```c
/* VS 读：请求者需要等待 Completion */
readl(dev->bar + NVME_REG_VS);

/* 提交队列门铃写：设备通知动作不要求 Completion */
writel(nvmeq->sq_tail, nvmeq->q_db);
```

`nvmeq->sq_tail` 是提交队列尾指针，`q_db` 指向该队列的门铃寄存器；门铃用来通知设备队列中有新命令。

- 第一行是 Non-Posted（非投递型）Memory Read，因为请求者必须等待 Completion，不能靠“包已经发到线上”推断读取成功。
- 第二行来自真实 `nvme_write_sq_db()`，是 Posted（投递型）Memory Write，不要求 Completion。
- 返回 Completion 的一方称为 Completer（完成者），本例就是 NVMe Endpoint。

访问配置空间的 Configuration Read／Write 也属于 Non-Posted：配置读需要 Completion 带回数据，配置写虽然不带回数据，也要用 Completion 报告完成状态。<br>
MSI／MSI-X（Message Signaled Interrupt，消息信号中断）则通常由设备向预定地址写入预定数据，线上表现为 Posted Memory Write，由中断相关硬件接收并转化为中断。

| 软件动作或事务 | 类型 | 正常结果 |
|---|---|---|
| `readl()` 读 BAR 窗口 | Non-Posted Memory Read | Completer 返回携带数据的 Completion |
| `setpci` 配置读／配置写 | Non-Posted Configuration Read／Write | 配置读带回数据，配置写也报告完成状态 |
| `writel()` 写门铃或其他 Memory 窗口 | Posted Memory Write | 不要求 Completion，写入错误需要通过其他机制发现 |
| MSI／MSI-X | 通常表现为 Posted Memory Write | 中断相关硬件接收消息并转化为中断 |

Posted 不等于“一定可以忽略错误”，Non-Posted 也不等于“一定卡死”。两者描述的是事务完成模型，不是可靠性等级。

DMA（Direct Memory Access，设备主动读写主机内存）和 MSI／MSI-X 只是用于对照的第二类操作，其配置面和驱动代码分别归 B-D.10.2、B-D.10.3。

---

## <span class="blue"> 用只读工具复核同一笔 VS 读取

正常路径已经闭合，下面才把同一次访问换回命令视图。<br>
它们用于核对两个地址空间和教学预期值，不改变前面的 Request／Completion 机制。

??? details "验证回查：用 setpci 与 pcimem 分清同名偏移"

    先读 BAR0 低 DWORD。`.l` 表示 32 位配置访问：

    ```bash
    setpci -s 0000:62:00.0 10.l
    ```

    ```text
    f4000004
    ```

    这是主实例的教学预期值，不是实机回显。<br>
    清除低 4 位属性后得到窗口基址 `0xf4000000`，属性 `0x4` 表示 64 位 Memory、non-prefetchable。

    再读配置空间的 `0x08`：

    ```bash
    setpci -s 0000:62:00.0 08.l
    ```

    ```text
    01080200
    ```

    这里的 `0x08` 属于 Type 0 Header：最低字节是 Revision ID，较高的三个字节组成 Class Code。<br>
    Class Code 是描述设备类别和编程接口的字段，`0x010802` 在本例表示 NVMe 编程接口类别。它不是 VS。

    如果目标机已经安装 `pcimem`，且当前平台支持 sysfs BAR 映射，可以在受控环境中用下面的形式读取 BAR0＋`0x08`：

    ```bash
    pcimem /sys/bus/pci/devices/0000:62:00.0/resource0 0x08 w
    ```

    教学预期输出的关键行是：

    ```text
    0x0008: 0x00010400
    ```

    `resource0` 对应内核资源树中的 BAR0，`0x08` 是这个窗口内的偏移，`w` 表示一次 4 字节读取。未安装时，官方源码可用 `git clone https://github.com/billfarrow/pcimem.git` 取得，并在支持 POSIX `mmap()` 的 Linux 环境中用 `make` 构建；本页没有在实际 Linux 目标机上编译或运行该工具。

    > 🔴 `pcimem` 只作受控调试手段。虽然不带数据参数时执行读取，但官方实现仍用 `O_RDWR` 打开资源，并以 `PROT_READ | PROT_WRITE` 建立映射。实际使用前必须核对完整 Domain:BDF、目标 BAR 和平台支持情况，不能在不了解寄存器语义时读写生产设备，更不能用本页虚构的 BDF 直接替换目标机设备。

---

## <span class="blue"> 本节总结

一次 Memory Read 不是 CPU 与设备寄存器之间的一条无形直线，而是同一笔 Non-Posted 事务中 Request 和 Completion 两次方向相反的 TLP 传输。VS 位于 NVMe 的 BAR0＋`0x08`，不是 PCIe 配置空间的 `0x08`；`readl()`、`setpci` 和 `pcimem` 因而不能混为同一种访问。

Requester ID／Tag 负责回程路由与请求匹配，LCRC、ACK／NAK、Replay 和流控负责逐段 Link 的可靠传输，Completion Status 才表示事务本身是否成功。Posted Memory Write 不要求 Completion，Non-Posted 读取则必须等结果返回，两者描述的是完成模型，不是可靠性等级。

PCI 保留的是发现与配置模型，不等于旧驱动可以操作任意新硬件；这一边界在 B-D.10.2 的配置空间部分继续说明。

### 速查表

| 对象 | 本页应记住的含义 |
|---|---|
| 配置空间 `0x08` | Revision ID／Class Code，属于 Type 0 Header |
| BAR0＋`0x08` | NVMe VS，属于 NVMe 控制器寄存器窗口 |
| `readl()` | 驱动访问 `__iomem` 的接口，本例产生 Non-Posted Memory Read |
| TLP／DLLP | 事务层数据包／数据链路层控制包 |
| Requester ID／Tag | 回程路由与挂起请求匹配，不是永久设备身份 |
| Non-Posted／Posted | 需要 Completion／不要求 Completion |
| ACK | 只确认这段 Link 接收正确；`SEQ=5` 后 ACK 字段为 5 |
| 流控信用 | 表示接收缓冲空间，不代替 ACK 或 Completion |

### 本节自查

??? details "Q1. 为什么配置空间 `0x08` 与 BAR0＋`0x08` 不是同一个寄存器？"
    前者位于 PCIe Type 0 Header，保存 Revision ID／Class Code；后者位于 NVMe 控制器的 BAR0 内存窗口，是 NVMe 规范定义的 VS。`setpci ... 08.l` 访问前者，`pcimem .../resource0 0x08 w` 或 `readl()` 访问后者。

??? details "Q2. 为什么读取 BAR0＋`0x08` 需要 Request 和 Completion 两次方向相反的传输？"
    Memory Read 是 Non-Posted 事务。Request 只描述要读哪个地址、读多长，VS 数据仍在 Endpoint 中；Endpoint 必须通过 Completion 把数据和完成状态送回，CPU 的读取才能正常完成。

??? details "Q3. 正确接收 `SEQ=5` 后，为什么 ACK 字段仍然是 5，而不是下一期望的 6？"
    接收端内部 `NEXT_RCV_SEQ` 更新为 6，但线上 ACK DLLP 的 `AckNak_SEQ_NUM` 使用 `NEXT_RCV_SEQ-1`，因此本例填 5。它确认截至 5 已正确接收的 TLP，发送端据此清除对应 Replay Buffer 内容。

??? details "Q4. `readl()` 与 `writel(nvmeq->sq_tail, nvmeq->q_db)` 分别对应哪种完成模型？"
    VS 的 `readl()` 是 Non-Posted Memory Read，需要等待 Completion；门铃 `writel()` 是 Posted Memory Write，不要求 Completion。ACK 是否存在不能改变这个事务层区别。

继续阅读：[真实 NVMe 读取与异常定位](B-D.10.1_PCIe基础与物理层_nvme.md)，看一笔新的 4 KB 读取怎样组合命令、DMA、Completion 和中断，以及异常时怎样取证。
