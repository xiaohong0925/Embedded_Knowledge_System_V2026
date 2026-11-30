# B-D.10.1 PCIe 基础与物理层：真实 NVMe 读取与异常定位

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：25 分钟

## <span class="blue"> 本节导读

[上一页](B-D.10.1_PCIe基础与物理层_transaction.md)已经沿一次 32 位 Memory Read 走完 Request 和 Completion。本页换成一笔新的复合操作：CPU 要求同一块 NVMe SSD 把 4 KB 数据送入主机内存。它不是前面的 VS 寄存器读取，而是把命令、门铃、DMA、完成队列和中断连接起来。

主实例仍使用教学构造的 Gen4 RC—NVMe 链路，Endpoint 为 `0000:62:00.0`，BAR0 为 16 KB、64 位、non-prefetchable 内存窗口，PCI 域地址为 `0x00000000f4000000`。这些数值用于演示，不是实机结果；枚举和资源分配过程归 B-D.10.2。

先走完 4 KB 读取的正常路径，再讨论 Unsupported Request、Completer Abort 和 Completion Timeout。异常部分只建立观察结果与证据边界，不把单一字段直接写成根因。

本节覆盖：`nvme_queue_rq()` 的命令准备、提交队列与门铃、设备 DMA、完成队列与中断、请求解除映射，以及 Completion 异常时的 `lspci`、sysfs、`setpci` 和日志取证。

---

## <span class="blue"> 从一次 VS 读取扩展到一笔 4 KB NVMe 读取

这笔 4 KB 读取仍使用同一条 RC—NVMe 链路，但目标已经从“取得一个寄存器值”变成“完成一次块设备 I/O”。下面按软件准备、设备接管和完成清理的顺序跟随它。

### 软件先准备命令和 DMA 映射

Linux v6.6 的 `nvme_queue_rq()` 先调用 `nvme_prep_rq()` 准备命令，其中会建立相应的数据映射；随后把命令复制到主机内存中的 Submission Queue（提交队列），再写门铃。下面按执行顺序给出 [`pci.c:893-899`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="893-899"} 的真实片段，省略与当前动作无关的队列状态检查：

```c
/* drivers/nvme/host/pci.c，Linux v6.6，nvme_queue_rq() 节选 */
ret = nvme_prep_rq(dev, req);
if (unlikely(ret))
        return ret;

spin_lock(&nvmeq->sq_lock);
nvme_sq_copy_cmd(nvmeq, &iod->cmd);
nvme_write_sq_db(nvmeq, bd->last);
spin_unlock(&nvmeq->sq_lock);
```

`unlikely(ret)` 只是分支预测提示，不改变“`ret` 非零就返回”的含义。`req` 是块层 I/O 请求，`iod->cmd` 保存该请求对应的 NVMe 命令；`bd->last` 指示本批次的最后一个请求，用来决定何时写门铃。`spin_lock()`／`spin_unlock()` 保护队列状态，锁机制本身归并发与同步章节，当前重点是两条队列动作。

`nvme_sq_copy_cmd()` 写的是主机内存中的队列，不需要 CPU 把 4 KB 数据逐字节搬到设备。[`nvme_write_sq_db()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_write_sq_db()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="471-486"} 最终通过下面的 MMIO 写通知设备：

```c
/* nvme_write_sq_db() 节选；条件路径见完整函数 */
writel(nvmeq->sq_tail, nvmeq->q_db);
```

这里的 `q_db` 指向门铃寄存器。它是 Posted Memory Write，与 VS 的 Non-Posted 读取形成直接对照。

### 设备接管后，DMA 不再由 CPU 逐笔搬运

门铃之后由硬件继续：

1. SSD 通过 DMA 从主机内存读取提交队列中的命令，再从闪存介质（NAND）取出目标数据。这里的 DMA 读需要设备发起 Memory Read，并接收主机返回的 Completion。
2. SSD 通过 DMA 把 4 KB 数据写入主机内存。线上表现为一个或多个上行 Posted Memory Write TLP，具体分包取决于设备允许的最大包载荷和实际实现，不能把 4 KB 想成必须装进一个 TLP。
3. SSD 把完成项写入主机内存中的 Completion Queue（完成队列），再发送 MSI 中断消息。

这个过程说明 Endpoint 不只是被动响应者：它也能作为 **Bus Master（总线主，能够主动发起内存读写事务的一方）**读取命令、搬移数据并报告完成。命令下行与数据、完成通知上行使用同一条 Link 的不同方向通道，因此带宽按方向分别计算。

### 中断路径找到原请求并清理资源

驱动在中断或轮询路径检查完成队列。`nvme_irq()` 调用 `nvme_poll_cq()`，后者通过 `nvme_handle_cqe()` 找到对应请求；最终 [`nvme_pci_complete_rq()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_pci_complete_rq()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="977-981"} 先执行 `nvme_pci_unmap_rq()`，再向上完成请求：

```c
/* drivers/nvme/host/pci.c，Linux v6.6，完成路径节选 */
static void nvme_pci_complete_rq(struct request *req)
{
        nvme_pci_unmap_rq(req);
        nvme_complete_rq(req);
}
```

主机软件随后从已经写入的主机内存中取得 4 KB 数据。队列格式、门铃地址计算、DMA 映射细节和驱动错误清理归 B-D.10.3。本页只要求能把复合操作拆回真实软件动作、Memory Read、Memory Write、Completion 和中断消息，而不是背一张名词表。

---

## <span class="blue"> Completion 没有正常返回时，用命令和证据定位

Non-Posted 请求可能正常完成，也可能返回错误状态，或者在超时前没有任何 Completion 回来。

Unsupported Request（UR，不支持的请求）表示 Completer 不支持或不能接受该请求；Completer Abort（CA，完成者中止）表示 Completer 因自身原因无法完成。它们与“根本没有等到 Completion”的超时不是同一种观察。

| 观察结果 | 能确认的事实 | 不能直接确认的原因 |
|---|---|---|
| Successful Completion | 这笔事务由 Completer 成功完成 | 不能据此证明整个链路长期稳定 |
| Unsupported Request | Completer 表示不支持或不能接受该请求 | 不能仅凭状态判断是地址、窗口使能还是设备实现问题 |
| Completer Abort | Completer 表示自己无法完成该请求 | 不能直接判断是设备逻辑、链路还是主机配置 |
| Completion Timeout | 请求者在规定时间内没有等到对应 Completion | 不能直接排除 CPU 侧地址、映射、设备命令寄存器配置或电源管理问题 |

Completion Timeout 只说明“没有正常等到回程结果”。Endpoint 没有响应、链路中断、设备处于低功耗、BAR 或内存空间访问使能配置错误、地址映射错误和 Root Port 处理异常都可能参与其中。具体 CPU／SoC 对超时访问的返回方式也不同，不能把所有平台都写成永久卡死。

面对这类错误，先停止把反复读取当成修复手段，保留当时的 BDF（Bus:Device.Function，总线:设备:功能号）、目标地址、链路两端状态和错误日志，再按下面的顺序取证。命令中的设备仍是本页教学实例，输出仅用于演示字段对应关系。

### 先核对设备、资源和驱动绑定

```bash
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

这段教学节选可以同时核对设备类别、BAR 窗口、Memory Space Enable、链路状态和驱动绑定。`Mem+` 与 `Kernel driver in use` 不能单独证明某次 DMA 或 VS 读取已经成功；如果 `Region 0` 缺失、窗口与预期不同或驱动未绑定，应先处理这些前提，而不是反复执行 MMIO。

### 再交叉核对内核资源和原始 Command 字段

```bash
cat /sys/bus/pci/devices/0000:62:00.0/resource
```

```text
0x00000000f4000000 0x00000000f4003fff 0x0000000000140204
0x0000000000000000 0x0000000000000000 0x0000000000000000
...
```

第一行给出内核资源树中的起止地址和 flags，第二行全 0 对应被 64 位 BAR0 占用的下一个槽位。flags 是资源属性位，不是地址；本例可分解为 64 位 Memory、`IORESOURCE_SIZEALIGN`（按对齐尺寸计算资源大小）和 BAR 的 64 位类型位，完整定义见 B-D.10.2 与 Linux `include/linux/ioport.h`。`resource` 描述的是内核资源视图，不是把配置空间原样打印出来。

```bash
setpci -s 0000:62:00.0 04.w
```

```text
0006
```

`0x0006＝bit 2＋bit 1`，对应 `BusMaster+ Mem+`。如果 bit 1 没有置位，设备不能按本页前提响应 Memory 窗口访问；此时应检查枚举和配置结果，而不是把 Completion Timeout 直接归责给 Endpoint。

### 最后检查链路、AER 和主控日志

```bash
lspci -D -s 0000:62:00.0 -vv | grep -E "LnkCap:|LnkSta:"
```

```text
LnkCap: Port #0, Speed 16GT/s, Width x4, ...
LnkSta: Speed 16GT/s, Width x4, TrErr- Train- ...
```

当前读取值与本端能力一致只能说明这一刻的速率和宽度，不能排除历史重训或链路错误。还要读取上游 Root Port，并检查 AER（Advanced Error Reporting，高级错误报告）和主控日志：

```bash
dmesg | grep -Ei "nvme|pcieport|aer|completion|timeout"
```

实际日志可能因平台、驱动和日志级别而不同，本页不伪造统一的错误行。没有匹配输出只表示当前过滤条件没有命中，不能证明没有错误；应保留完整日志，分别查找 Completion Timeout、UR、CA、链路重训、意外移除和电源状态变化。AER 的详细判读归 B-D.10.4。

恢复动作取决于证据：重新建立有效配置、等待设备恢复可访问状态，或在驱动和系统参与下执行复位与重新枚举。驱动错误恢复归 B-D.10.3，本页不安排直接改写配置寄存器的实验。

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
