# B-D.10.1 PCIe 基础与物理层：真实 NVMe 读取与异常定位

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：25 分钟

## <span class="blue"> 本节导读

[上一页](B-D.10.1_PCIe基础与物理层_transaction.md)已经沿一次 32 位 Memory Read 走完 Request 和 Completion。<br>
本页换成一笔新的复合操作：CPU 要求同一块 NVMe SSD 把 4 KB 数据送入主机内存。它不是前面的 VS 寄存器读取，而是把命令、门铃、DMA、完成队列和中断连接起来。

主实例仍使用教学构造的 Gen4 RC—NVMe 链路，Endpoint 为 `0000:62:00.0`，BAR0 为 16 KB、64 位、non-prefetchable 内存窗口，PCI 域地址为 `0x00000000f4000000`。

先走完 4 KB 读取的正常路径；再处理它的前提失效：完成项没有正常写回来时，怎样用命令和证据把断点定位到具体一层。

本节覆盖：`nvme_queue_rq()` 的命令准备、提交队列与门铃、设备 DMA、完成队列与中断、请求解除映射，以及 Completion 异常时的 `lspci`、sysfs、`setpci` 和日志取证。

---

## <span class="blue">  从一次 VS 读取扩展到一笔 4 KB NVMe 读取

这笔 4 KB 读取仍使用同一条 RC—NVMe 链路，但角色分配变了：VS 读取是"CPU 问、设备答"的一问一答；NVMe 读取是"CPU 下单、设备送货"， CPU 只负责把命令放进主机内存并按一下门铃，4 KB 数据的实际搬运由设备作为 Bus Master 用 DMA 完成，完成后再由中断把结果领回来。

整条链路只有一条主线，三个执行者接力：

```text
① 提交：CPU（进程上下文，nvme 驱动）
   块层 ──nvme_mq_ops.queue_rq──► nvme_queue_rq()
                                    ├─► nvme_prep_rq()      组 NVMe 命令 + DMA 映射用户缓冲区
                                    ├─► nvme_sq_copy_cmd()  memcpy 命令 → 主机内存 SQ（纯内存写，不上链路）
                                    └─► nvme_write_sq_db() ─► writel 写门铃 = Posted MMIO 写
② 执行：设备硬件（SSD，Bus Master）
   DMA 读 SQ 取命令（Memory Read + Completion，下行）→ 从 NAND 读出 4 KB
   → DMA 写数据回主机内存（Posted Memory Write，上行，可拆多个 TLP）
   → 写完成项 CQE 到主机内存 CQ → 发 MSI 中断（本质也是一笔 Memory Write）

③ 收尾：CPU（中断上下文，nvme 驱动）
   nvme_irq() → nvme_poll_cq() → nvme_handle_cqe()（按 command_id 找回原请求）
   → nvme_ring_cq_doorbell()（MMIO 写 CQ 门铃，告诉设备完成项已取走）
   → nvme_pci_complete_rq()
         ├─► nvme_pci_unmap_rq()  解除 DMA 映射
         └─► nvme_complete_rq()   向块层完成 I/O → read() 返回
```

### 提交阶段：CPU 只下单，不搬数据

`nvme_queue_rq()` 不是 `read()` 直接调用的：块层把 I/O 请求递到驱动注册的 [`nvme_mq_ops`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_mq_ops" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1665-1678"}，由它的 `.queue_rq` 回调进入驱动。进入后先调用 `nvme_prep_rq()` 准备命令，其中 `nvme_setup_cmd()` 组出 NVMe 读命令，`nvme_map_data()` 把用户缓冲区做 DMA 映射（设备即将直接往这块内存写数据）；随后把命令复制到主机内存中的 Submission Queue（提交队列），再写门铃。逐行说明写在下面 [`pci.c:893-899`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="893-899"} 片段的注释里：

```c
/* drivers/nvme/host/pci.c，Linux v6.6，nvme_queue_rq() 节选 */
ret = nvme_prep_rq(dev, req);        /* 组命令 + DMA 映射；req 即块层 I/O 请求 */
if (unlikely(ret))                   /* 分支预测提示：失败罕见，不改变"非零即返回" */
        return ret;                  /* 准备失败，退回块层 */

spin_lock(&nvmeq->sq_lock);          /* 保护提交队列状态（锁机制归并发与同步章节） */
nvme_sq_copy_cmd(nvmeq, &iod->cmd);  /* iod->cmd：该请求的 NVMe 命令，memcpy 进主机内存 SQ */
nvme_write_sq_db(nvmeq, bd->last);   /* bd->last：批内最后一件才必写门铃，之前可合并延后 */
spin_unlock(&nvmeq->sq_lock);
```

`nvme_sq_copy_cmd()` 写的是主机内存中的队列，是一次普通 `memcpy`，不产生任何链路事务。<BR>
提交阶段唯一碰链路的地方在 [`nvme_write_sq_db()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_write_sq_db()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="471-486"}，最终落在这一行：

```c
/* nvme_write_sq_db() 节选；条件路径见完整函数 */
writel(nvmeq->sq_tail, nvmeq->q_db); /* q_db = 门铃寄存器；Posted 写，不等任何回程 */
```

它是 Posted Memory Write，与 VS 的 Non-Posted 读取形成直接对照：写门铃不要求任何 Completion 回来，CPU 按下去就继续，这正适合"通知一下"的语义。

### 执行阶段：设备接管，DMA 搬数据

门铃之后 CPU 就下班了，由硬件继续走完总链的②：

1. SSD 通过 DMA 从主机内存读取提交队列中的命令， 设备主动发起 Memory Read，主机返回 Completion，数据方向与 VS 读取正好相反。再从闪存介质（NAND）取出目标数据。
2. SSD 通过 DMA 把 4 KB 数据写入主机内存。线上表现为一个或多个上行 Posted Memory Write TLP，具体分包取决于设备允许的最大包载荷和实际实现，不能把 4 KB 想成必须装进一个 TLP。
3. SSD 把完成项写入主机内存中的 Completion Queue（完成队列），再发送 MSI 中断消息。

> Completion : Non-Posted 请求的规定回程，一个携带数据或状态的应答 TLP，上一页已沿 VS 读取讲过

这个过程说明 Endpoint 不只是被动响应者：它也能作为 **Bus Master（总线主，能够主动发起内存读写事务的一方）**读取命令、搬移数据并报告完成。

命令下行与数据、完成通知上行使用同一条 Link 的不同方向通道，因此带宽按方向分别计算。

### 收尾阶段：中断找回原请求并清理资源

MSI 中断把 CPU 拉回这条链。<br>
`nvme_irq()` 调用 [`nvme_poll_cq()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_poll_cq()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1058-1077"}，后者逐个取出完成项并交给 [`nvme_handle_cqe()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_handle_cqe()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1012-1050"}。这里有一个关键问题：设备只回报一个 `command_id`，驱动凭什么知道是哪个 `req`？

答案是提交时命令里写入了块层分配的标识，完成项原样带回，`nvme_handle_cqe()` 用 `nvme_find_rq()` 按它找回原始请求， "下单"和"领货"之间不需要共享队列之外的任何约定。

取完完成项后，驱动还要 `writel` 写一次 CQ 门铃（`nvme_ring_cq_doorbell()`），把已消费的完成项归还设备。它和提交阶段的 SQ 门铃对称：同样是一次 Posted MMIO 写，也是收尾阶段唯一一次碰链路的地方。最后 [`nvme_pci_complete_rq()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_pci_complete_rq()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="977-981"} 完成请求，逐行说明写在注释里：

```c
/* drivers/nvme/host/pci.c，Linux v6.6，完成路径节选 */
static void nvme_pci_complete_rq(struct request *req)
{
        nvme_pci_unmap_rq(req);      /* 解除 DMA 映射（映射是提交阶段 nvme_prep_rq 建的） */
        nvme_complete_rq(req);       /* 向块层完成 I/O，一路回到 read() 返回 */
}
```

主机软件随后从已经写入的主机内存中取得 4 KB 数据。<br>
到这里，一次 4 KB 读取的正常路径就走完了。

---

## <span class="blue"> Completion 没有正常返回时，用命令和证据定位

上一节走完的 4 KB 读取建立在一个没有言明的前提上：按下门铃之后，设备最终会把完成项写回主机内存。

这一节处理前提失效的情况：请求发出后，CPU 等到的不是数据，而是错误状态，或者长时间的沉默。此时软件手里只有"结果没来"这一条信息，断点却可能在命令、配置、链路、设备任何一环。

本节沿用同一个教学实例，演示怎样从这一种观察出发，用命令逐层排除，把断点收敛到具体一层。

### 软件只能观察到三种结局

一笔 Non-Posted 请求发出去，软件能看到的归宿只有三种：Completion 正常回来、Completion 带着错误状态回来、规定时间内根本没等到 Completion。前两种是"回来了"，最后一种是"没回来"，两类情况的定位思路完全不同。

![32 位地址的 Memory Read Request 与 Completion with Data 头部字段对照，Requester ID 和 Tag 用于匹配](svg/10.1-pcie-memory-read-tlp-headers.svg)

前两种结局对应 Completion TLP 头里一个 3 bit 的 Completion Status 字段（CplSts）的取值：000 表示成功，001 是 Unsupported Request（UR，不支持的请求），010 是 Completer Abort（CA，完成者中止）。<BR>
UR 表示 Completer 不支持或不能接受该请求，CA 表示 Completer 因自身原因无法完成。

> 这个字段由 Completer 的硬件事务层填写，线上可见，编码取值出自 PCI-SIG PCIe Base Specification，印刷页码待规范库核验后补注。

第三种结局（超时）不是状态码，而是 Requester 侧的定时器机制：规定时间内没等到任何 Completion，就按超时处理。软件读不到上述状态本身，看到的是它们的后果。

CPU 发起的读取若收到 UR/CA，Root Complex 把它转成 CPU 异常（ARM64 通常报 SError/external abort，x86 为 MCE）；设备发起的 DMA 读若收到 UR/CA，Root Complex 回给设备、设备中止该笔传输，主机侧从 AER 寄存器状态和 dmesg 的 pcieport 日志间接看到；超时的软件痕迹是 dmesg 的 timeout 日志和 AER 的 Timeout 状态位。

| 观察结果 | 能确认的事实 | 不能直接确认的原因 |
|---|---|---|
| Successful Completion | 这笔事务由 Completer 成功完成 | 不能据此证明整个链路长期稳定 |
| Unsupported Request | Completer 表示不支持或不能接受该请求 | 不能仅凭状态判断是地址、窗口使能还是设备实现问题 |
| Completer Abort | Completer 表示自己无法完成该请求 | 不能直接判断是设备逻辑、链路还是主机配置 |
| Completion Timeout | 请求者在规定时间内没有等到对应 Completion | 不能排除 CPU 侧地址、映射、设备命令寄存器配置或电源管理问题 |

Completion Timeout 只说明"没有正常等到回程结果"。Endpoint 没有响应、链路中断、设备处于低功耗、BAR 或内存空间访问使能配置错误、地址映射错误和 Root Port 处理异常都可能参与其中。具体 CPU／SoC 对超时访问的返回方式也不同，不能把所有平台都写成永久卡死。

教学场景从这里开始：同一链路、同一 SSD，一笔读取发出后，驱动报告 I/O 超时（或请求长时间不完成）。<BR>
排查之前先取证：保留当时的 BDF（Bus:Device.Function，总线:设备:功能号）、目标地址、链路两端状态和错误日志。反复重试不会修复问题，只会覆盖证据。

下面三步按"先确认前提、再核对配置、后查看历史"的顺序进行。命令中的设备仍是本页教学实例，输出仅用于演示字段对应关系。

### 第一步：确认设备这个前提还在

CPU 等不到完成项时，第一件事不是猜链路，而是确认设备还被系统正常枚举：BAR 窗口存在、Memory Space 已使能、驱动已绑定。这些前提缺一，问题根本走不到链路和设备那一层，后续取证全是白费。

```bash
# 查看指定 PCI 设备的极详细信息
# -D：显示完整域编号 Domain，避免省略 0000
# -s 0000:62:00.0：只筛选地址为 0000:62:00.0 的这个 PCI 设备
# -nn：同时显示数字 ID 和名称，例如 [8086:1234]
# -vv：输出非常详细的信息：能力、电源管理、PCIe 链路、驱动等
lspci -D -s 0000:62:00.0 -nnvv
```

```text
0000:62:00.0 Non-Volatile memory controller [0108]: Example NVMe Controller [1234:5678] (prog-if 02 [NVM Express])
        Control: I/O- Mem+ BusMaster+ SpecCycle- MemWINV- VGASnoop- ParErr- Stepping- SERR- FastB2B- DisINTx-
        Region 0: Memory at f4000000 (64-bit, non-prefetchable) [size=16K]
        LnkCap: Port #0, Speed 16GT/s, Width x4
        LnkSta: Speed 16GT/s, Width x4
        Kernel driver in use: nvme
```

这一份输出可以同时核对五件事：设备类别对不对（NVMe 控制器）、BAR 窗口在不在（Region 0，16 KB、64 位、non-prefetchable）、Memory Space 是否使能（Mem+）、链路当前状态（LnkSta）和驱动绑定（Kernel driver in use）。

`Mem+` 与驱动绑定不能单独证明某次 DMA 或 VS 读取已经成功；但如果 Region 0 缺失、窗口与预期不同或驱动未绑定，应先把这些前提补正，而不是反复执行 MMIO 或继续往下猜。

### 第二步：核对地址与使能位的原始值

前提都在，下一步核对"软件以为的地址"与"硬件实际配置的使能"是否一致。先看内核资源视图：

```bash
cat /sys/bus/pci/devices/0000:62:00.0/resource
```

```text
0x00000000f4000000 0x00000000f4003fff 0x0000000000140204
0x0000000000000000 0x0000000000000000 0x0000000000000000
...
```

第一行给出内核资源树中的起止地址和 flags，第二行全 0 对应被 64 位 BAR0 占用的下一个槽位。

flags 是资源属性位，不是地址；本例可分解为 64 位 Memory、`IORESOURCE_SIZEALIGN`（按对齐尺寸计算资源大小）和 BAR 的 64 位类型位，完整定义见 B-D.10.2 与 Linux `include/linux/ioport.h`。

`resource` 描述的是内核资源视图，不是把配置空间原样打印出来。

再看配置空间里的 Command 寄存器原值：

```bash
# 读取 PCI 设备 0000:62:00.0 配置空间偏移 0x04 处的 16 位值（通常是 Command Register）
setpci -s 0000:62:00.0 04.w
```

```text
0006
```

`0x0006＝bit 2＋bit 1`，对应 `BusMaster+ Mem+`。<BR>
bit 1（Memory Space Enable）没置位时，设备不会响应任何内存窗口访问，此时的超时与设备本身无关，问题在枚举和配置；应回到这一层修复，而不是把 Completion Timeout 直接归责给 Endpoint。

### 第三步：查看链路与日志里的历史

配置都正确，最后才轮到链路。LnkSta 的当前读取值与本端能力一致，只能说明这一刻的速率和宽度，不能排除历史重训或链路错误：

```bash
# 查看 0000:62:00.0 的 PCIe 链路能力与当前链路状态
# LnkCap: 设备支持的最高速度/宽度；LnkSta: 当前实际协商速度/宽度
lspci -D -s 0000:62:00.0 -vv | grep -E "LnkCap:|LnkSta:"
```

```text
LnkCap: Port #0, Speed 16GT/s, Width x4, ...
LnkSta: Speed 16GT/s, Width x4, TrErr- Train- ...
```

还要读取上游 Root Port 的对应字段，并检查 AER（Advanced Error Reporting，高级错误报告）和主控日志：

```bash
dmesg | grep -Ei "nvme|pcieport|aer|completion|timeout"
```

实际日志可能因平台、驱动和日志级别而不同，本页不伪造统一的错误行。<br>
没有匹配输出只表示当前过滤条件没有命中，不能证明没有错误；应保留完整日志，分别查找 Completion Timeout、UR、CA、链路重训、意外移除和电源状态变化。

三步走完，每一层要么被证据排除，要么被定位。<br>
恢复动作取决于证据：重新建立有效配置、等待设备恢复可访问状态，或在驱动和系统参与下执行复位与重新枚举。

---

## <span class="blue"> 本节总结

一笔真实 NVMe 读取不是单个 TLP，而是软件与硬件接力：`nvme_prep_rq()` 准备命令和映射，`nvme_sq_copy_cmd()` 复制命令，门铃通知设备，设备通过 DMA 取命令并写回数据，完成队列和中断再让驱动找到原请求并解除映射。

Completion Status、UR、CA 和 Completion Timeout 提供不同的观察结果。超时就只表示没有按时等到对应 Completion，不能直接锁定 Endpoint；BAR、Memory Space、地址映射、链路状态和电源条件都需要用相应证据继续核对。

### 速查表

| 对象 | 本页应记住的含义 |
|---|---|
| `nvme_prep_rq()` | 准备命令并建立数据映射 |
| 提交队列与门铃 | 命令放入主机内存，门铃通知设备 |
| 设备 DMA | 设备主动读取命令、搬移数据，不需 CPU 逐字节搬运 |
| 完成队列与 MSI | 报告完成并通知驱动继续处理 |
| `nvme_pci_complete_rq()` | 先解除请求映射，再向上完成请求 |
| UR／CA | Completer 返回的不同异常状态，不等于超时 |
| Completion Timeout | 没有按时等到 Completion，原因仍需跨层取证 |

### 本节自查

??? details "Q1. 一笔 4 KB NVMe 读取中，哪些动作由 Linux 函数完成，哪些由设备硬件完成？"
    `nvme_prep_rq()` 准备命令和映射，`nvme_sq_copy_cmd()` 复制队列命令，`nvme_write_sq_db()` 写门铃；设备随后通过 DMA 取命令、读取 NAND 并写回数据。完成队列由驱动通过 `nvme_poll_cq()` 等路径处理，`nvme_pci_complete_rq()` 解除映射并向上完成请求。

??? details "Q2. Completion Timeout 为什么不能直接证明是 Endpoint 硬件故障？"
    它只证明请求者没有按时收到对应 Completion。BAR／Memory Space 配置、地址映射、设备电源状态、链路中断、Root Port 和 Endpoint 都可能参与其中，需要结合 `lspci`、sysfs、`setpci`、链路两端状态和日志继续定位。

继续阅读 B-D.10.2：配置空间、BDF 和 BAR 怎样让系统发现设备并分配这些 MMIO 与 DMA 访问所需的资源。
