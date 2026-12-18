# B-D.10.6 实战：PCIe EP 卡 BAR 访问与 DMA 驱动开发

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[I→M] | 预计阅读时间：30 分钟

## <span class="blue"> 本节导读

经过 [B-D.10.1](B-D.10.1_PCIe基础与物理层.md) 到 [B-D.10.3](B-D.10.3_PCIe%20Linux驱动与DMA.md) 的学习，PCIe 链路、枚举扫描、BAR 映射、DMA 缓存一致性与 MSI-X 的底层机制已经全部就位；[B-D.10.4](B-D.10.4_PCIe进阶Gen456信号完整性与AER.md) 与 [B-D.10.5](B-D.10.5_CXL与PCIe生态扩展.md) 也分别补齐了高速信号排障与 CXL 生态延伸。

现在面对一块插进主板的陌生 FPGA PCIe Endpoint（端点）卡，只拿到一份寄存器手册，怎样从零把 BAR 寄存器访问、DMA 双向搬运、中断联动与异常清理跑通？

本节采用双实例对照：

- **主实例（教学约定）**：FPGA PCIe EP 卡 `0000:01:00.0`（BAR0 起始 `0xf4000000`、64 KB 寄存器窗口、64 项 Coherent 描述符环、4 KB Streaming 数据缓冲、2 向量 MSI-X）；
- **无硬件后备实例（真实开源虚拟硬件）**：**QEMU `edu`** 设备（`1234:11e8`，1 MB BAR0、`0x00` 读出 `0x010000ed`、内部 `0x40000` 缓冲、默认 28-bit DMA 掩码）。

> 💡 证据边界（全节集中声明）：<BR>
> 主实例的寄存器偏移、魔数 `0xCAED0001` 与终端输出日志均为贴合真实格式的教学构造，用于演练通用 EP 卡驱动与排障方法，不绑定特定 FPGA 厂商 IP；文中的 Linux 内核 API 与托管行为核对自 Linux v6.6 源码，QEMU `edu` 寄存器与 28-bit 掩码核对自 QEMU 官方 `hw/misc/edu.c` 与 `docs/specs/edu.txt`。

本节覆盖：

- FPGA EP 卡内部三条软硬件通路与寄存器约定（含 ID 探活、W1C 写 1 清除与门铃的硬件根因）；
- 一次 DMA 搬运的 6 步软硬件协作时间线，以及超时后严禁直接解除映射的安全停机链；
- 完整内核驱动实现、`pcim_enable_device()` 托管边界与 `probe()`/`remove()` 失败清理；
- 从编译、加载到 `sysfs` 触发 DMA 的完整操作链与输出核验；
- 用户态受控调试探针（`devmem` / `resource0` / UIO）的操作边界与防护；
- 以 ID 探活为分水岭的四类联调故障定位路径，以及 QEMU `edu` 无硬件后备验证；
- 真实板卡适配实战：见实战附录 [B-D.10.6-A](B-D.10.6-A_实战附录_X3卡适配记录.md)（真实 FPGA EP 卡的 BAR 布局、MSI-X 16 向量、内核 5.10 适配、寄存器手册勘误与探针代码）。

---

## <span class="blue"> FPGA EP 卡硬件结构与寄存器约定 [I]

在写驱动代码前，先建立硬件侧的物理视图。<BR>
测试测量卡、高速采集卡和 AI 加速卡的 FPGA 逻辑千差万别，但面向 Linux 驱动的 PCIe 接口高度一致：FPGA 内部集成一个 PCIe EP 硬核（负责物理层、链路层和 TLP 事务拆装），对外暴露一个 **BAR0 控制面窗口**，内部挂接 **DMA 引擎**、**卡内 DDR 缓冲** 和 **MSI-X 发生器**。

> 门铃（Doorbell）：<BR>
> 驱动把本次任务的参数写入各配置寄存器后，最后向控制寄存器写入一个“启动位”通知硬件开工。硬件电路把该位的写入动作接成单拍边沿触发脉冲，驱动无需再次写回清零。

<!-- -->

> W1C（Write-1-to-Clear，写 1 清除）：<BR>
> 硬件状态或中断挂起寄存器常用的清位电路。CPU 向某一位写 `1` 时硬件将该位锁存器清零，写 `0` 时硬件保持原值不变。

**为什么绝大多数 PCIe 卡的状态寄存器都做成 W1C，而不是由软件“读出 → 按位与清零 → 写回”？**<BR>
根因在并发电路的竞态窗口：在软件读出 `IRQ_STATUS` 与写回新值的几百纳秒窗口内，硬件可能又拉高了另一位新的中断标志。<BR>
如果采用普通读写寄存器，软件写回旧值掩码就会把刚到达的新中断静默抹掉；采用 W1C 后，软件只需把刚才读出的 `pending` 值原样写回，硬件只清零软件已看到的位，并发新置位的位原封不动，彻底消灭丢中断窗口。

> 读图时先看左侧主机侧内存为何分成 Coherent（描述符环）与 Streaming（数据缓冲）两块，再沿蓝、绿、紫三色箭头核对下行 MMIO、上行 DMA 与上行 MSI-X 的方向差异。

![FPGA PCIe EP 卡内部结构、BAR0 寄存器窗口与三条数据控制通路](images/10.6-pcie-ep-card-arch.svg)

图中的三条通路直接对应软件层的三种动作：

- **下行蓝色通路**：CPU 经 Root Complex 发往 `BAR0`（`0xf4000000`）的 MMIO 读写；
- **上行绿色通路**：FPGA DMA 引擎在 `BusMaster+` 置位后主动发起的内存读写 TLP；
- **上行紫色通路**：DMA 结束后发向中断控制器的 4 字节 MSI-X Posted Write。

下表是主实例 FPGA 的 BAR0 寄存器手册（教学约定，共 64 KB 窗口中的控制段）：

| 偏移 | 寄存器名 | 访问属性 | 位定义与软件作用 |
|:---:|---|:---:|---|
| `0x00` | `ID` | RO | 固定只读魔数 `0xCAED0001`，驱动 `probe()` 探活第一读 |
| `0x04` | `VERSION` | RO | FPGA 比特流版本号（高 16 位主版本，低 16 位次版本） |
| `0x08` | `CTRL` | RW | `bit 0` 全局使能、`bit 1` DMA 启动门铃、`bit 2` DMA 中止（Abort） |
| `0x0C` | `STATUS` | RO / W1C | `bit 0` DMA 忙（RO）、`bit 1` DMA 完成（W1C） |
| `0x10` | `IRQ_STATUS` | W1C | `bit 0` DMA 完成中断挂起位（写 1 清除） |
| `0x14` | `IRQ_ENABLE` | RW | `bit 0` DMA 完成中断使能位（置 1 允许发 MSI-X） |
| `0x20` | `DMA_DESC_LO` | RW | 描述符环总线地址低 32 位 |
| `0x24` | `DMA_DESC_HI` | RW | 描述符环总线地址高 32 位 |
| `0x28` | `DMA_DESC_NUM` | RW | 本次待执行的描述符条目数（1～64） |

**为什么首读 `0x00 ID` 是驱动的排障分水岭？**<BR>
这不是仪式感，而是四层链路的一次联合自检：只有当 PCIe 枚举成功、BAR0 分配到有效物理区间、Root Complex 地址翻译（`ranges`/ATU）正确、且内核页表已把 `0xf4000000` 映射到虚拟地址 `card->bar0` 时，`readl(card->bar0 + 0x00)` 才会准确带回 `0xCAED0001`。<BR>
只要读回全 `0xFFFFFFFF`（事务无响应/翻译失配）或全 `0x00000000`（BAR 未使能或未分配），就无需怀疑后面的 DMA 或中断代码，问题被严格锁定在枚举与地址映射四层之内。

---

## <span class="blue"> 先过程后结构体：一次 DMA 搬运的 6 步时间线与清理红线 [I→M]

在 10.3 已经确立了内存选型账本：64 项描述符环（`64 × 16 B = 1024 B`）由 CPU 与 FPGA 高频交替读写，采用 **Coherent（一致性）DMA** 分配；单次搬运的 4 KB 业务数据缓冲平时需要 CPU L1/L2 Cache 加速，采用 **Streaming（流式）DMA** 映射。

现在不急着看结构体，先按时间线推演一次「主机内存 → FPGA 卡内 DDR」搬运中，驱动 CPU、主机 DRAM 和 FPGA 硬件各自在每一拍做什么：

1. **移交数据所有权（Streaming 映射）**：<BR>
   驱动调用 `dma_map_single(..., DMA_TO_DEVICE)`。在无硬件监听的嵌入式 ARM64 平台上，内核把该 4 KB 缓冲对应的脏 Cache Line 刷回 DRAM（Cache Clean），并返回一个设备可见的总线地址 `data_dma`（开启 IOMMU 时为 IOVA）。从这一刻起，CPU 不得再读写这块缓冲。
2. **填写描述符与刷出写序**：<BR>
   驱动把 `data_dma`（拆成低 32 位与高 32 位）、长度 `4096` 和方向标志按**小端序**写入 Coherent 描述符 `ring[0]`，随后执行一次写内存屏障 `dma_wmb()`，确保描述符内容已经落到设备可见的主存，再往下写 MMIO 寄存器。
3. **写环基址并按门铃**：<BR>
   驱动通过 `writel()` 把描述符环基址 `ring_dma` 与数量 `1` 写入 `BAR0+0x20/0x24/0x28`，最后向 `REG_CTRL` 写入 `CTRL_ENABLE | CTRL_DMA_START`。这是一笔 Posted Memory Write TLP，CPU 发出后即可进入休眠等待完成量。
4. **FPGA 主动发起 DMA TLP**：<BR>
   FPGA 检测到门铃边沿，DMA 引擎凭配置空间已开启的 `BusMaster+` 资格，向上游发 Memory Read TLP 读回 `ring[0]`，解析出 `data_dma` 与长度 `4096`，再连续发起 Memory Read TLP 将 4 KB 数据搬入卡内 DDR 缓冲。
5. **完成置位与 MSI-X 唤醒**：<BR>
   4 KB 全部落盘后，FPGA 置位 `STATUS.DMA_DONE` 与 `IRQ_STATUS.DMA_DONE`，并经 MSI-X 发生器发出 4 字节 Posted Write TLP 触发主机向量 0。内核中断处理函数 `ep_irq_handler()` 读出 `IRQ_STATUS`，用 W1C 写回清除挂起位，调用 `complete()` 唤醒等待线程。
6. **回收所有权（解除映射）**：<BR>
   等待线程醒来后调用 `dma_unmap_single()`。若是反向传输（卡 → 主机，`DMA_FROM_DEVICE`），此步骤内部会执行 Cache Invalidate 作废 CPU 里的旧 Cache Line，之后 CPU 才能读到 FPGA 写入的新数据。

如果一切顺利，6 步构成完美闭环。但真实工程里，**最致命的内核崩溃几乎全部发生在异常路径，尤其是 DMA 超时与模块卸载。**

??? details "🔴 超时路径绝对红线：当 `wait_for_completion_timeout()` 返回 `0` 时，严禁直接调用 `dma_unmap_single()` 后返回。"

    超时只说明主机在规定时间内没收到中断，并不代表 FPGA 已经停止搬运；若此时解除映射并释放缓冲，滞后到达的 DMA 写入 TLP 会直接踩坏已归还给内核的物理页，或在开启 IOMMU 时触发致命 Page Fault。

正确的超时处理必须按四步“先止血、后拆桥”：

1. 向 `REG_CTRL` 写 `CTRL_DMA_ABORT` 命令硬件中止；
2. 紧跟一次 `readl(REG_STATUS)` 强制冲刷前序 Posted Write；
3. 轮询 `STATUS.DMA_BUSY` 确认硬件退出忙态；
4. 调用 `synchronize_irq()` 等在途中断处理完毕，最后才允许 `dma_unmap_single()`。

若极端情况下硬件彻底卡死在 `BUSY` 态，驱动甚至宁可放弃解除映射（少量内存泄漏）并上报 `-EIO`，也不能把正在被硬件踩踏的页框放回内核内存池。

> 读图时先沿上半部 1→6 走通正常闭环，再对照底部红框核对每一步异常时的截断动作。

![一次 DMA 搬运的 6 步软硬件协作时间线与超时卸载清理红线](images/10.6-pcie-dma-ring-sequence.svg)

---

## <span class="blue"> 内核驱动实现与失败清理：落到 Linux v6.6 代码 [M]

把上面的 6 步时间线与清理红线翻译成 Linux v6.6 内核驱动，有两条**必须在动手前核清的源码级事实**：

1. **`pcim_enable_device()` 的托管边界**：<BR>
   核对 Linux v6.6 源码 `include/linux/pci.h:436`（`struct pci_dev` 的 `is_msi_managed` 字段）与 `drivers/cxl/pci.c:606-608` 可知，调用 `pcim_enable_device()` 后，BAR 区域映射（`pcim_iomap_regions()`）与 `pci_alloc_irq_vectors()` 都会挂入 `devres` 随设备拆除自动回收；但 **`dma_alloc_coherent()` 绝不受 `pcim_*` 自动托管**（定义位于 `kernel/dma/mapping.c`），必须在 `probe()` 失败分支与 `remove()` 中显式调用 `dma_free_coherent()`。
2. **中断释放顺序防 UAF（Use-After-Free）**：<BR>
   `devm_request_irq()`（内联定义见 `include/linux/interrupt.h:210-216`）的自动释放发生在 `remove()` 返回**之后**。若 `remove()` 里手动调用了 `dma_free_coherent()` 却用 `devm_request_irq()` 申请中断，中间的时间窗一旦进来中断就会触发 UAF。因此本节驱动显式使用非托管的 `request_irq()` / `free_irq()`，把“停硬件 → 冲刷 → 摘中断 → 释描述符环”的顺序牢牢锁在代码里。

完整可编译驱动与构建脚本已落盘在配套代码目录，先看驱动全路骨架，再逐段放大关键实现：

- 完整源码：[`code/B-D.10.6/ep_card_demo.c`](code/B-D.10.6/ep_card_demo.c){: data-code-viewer="true" data-code-title="ep_card_demo.c · 完整 PCIe EP 卡驱动" data-code-path="code/B-D.10.6/ep_card_demo.c" data-code-lines="1-276"}（276 行，Linux v6.6 API）
- 构建脚本：[`code/B-D.10.6/Makefile`](code/B-D.10.6/Makefile){: data-code-viewer="true" data-code-title="Makefile · 外部内核模块构建脚本" data-code-path="code/B-D.10.6/Makefile" data-code-lines="1-11"}

### 第一段：数据结构、`probe()` 激活与 `goto` 失败清理

下面节选自 `code/B-D.10.6/ep_card_demo.c`（重点关注第 4～7 步分配后的逆序 `goto` 清理链）：

```c
/* 节选自 code/B-D.10.6/ep_card_demo.c：描述符定义与 probe() 失败清理 */
struct ep_desc {
	__le32 addr_lo;
	__le32 addr_hi;
	__le32 len;
	__le32 flags;
} __packed;

static int ep_probe(struct pci_dev *pdev, const struct pci_device_id *id)
{
	struct ep_card *card;
	u32 magic;
	int err;

	card = devm_kzalloc(&pdev->dev, sizeof(*card), GFP_KERNEL);
	if (!card)
		return -ENOMEM;
	card->pdev = pdev;
	init_completion(&card->dma_done);
	mutex_init(&card->dma_lock);
	pci_set_drvdata(pdev, card);

	/* 1. 托管使能设备与 BAR0 映射（pcim 负责失败与 remove 回收） */
	err = pcim_enable_device(pdev);
	if (err)
		return err;
	err = pcim_iomap_regions(pdev, BIT(0), DRV_NAME);
	if (err)
		return err;
	card->bar0 = pcim_iomap_table(pdev)[0];
	if (!card->bar0)
		return -ENOMEM;

	/* 2. ID 探活：验证枚举、BAR 分配、地址翻译与映射四层全通 */
	magic = readl(card->bar0 + REG_ID);
	if (magic != CARD_MAGIC) {
		dev_err(&pdev->dev, "bad magic 0x%08x (expect 0x%08x)\n",
			magic, CARD_MAGIC);
		return -ENODEV;
	}

	/* 3. 开启 BusMaster 并声明 64/32 位 DMA 掩码（32 位失败必须报错返回） */
	pci_set_master(pdev);
	err = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(64));
	if (err) {
		err = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(32));
		if (err)
			return err;
	}

	/* 4. 分配 Coherent 描述符环（不归 pcim 托管，后续失败必须 goto 释放） */
	card->ring_bytes = EP_RING_ENTRIES * sizeof(struct ep_desc);
	card->ring = dma_alloc_coherent(&pdev->dev, card->ring_bytes,
					&card->ring_dma, GFP_KERNEL);
	if (!card->ring)
		return -ENOMEM;

	/* 5. 申请 2 向量 MSI-X，不支持则回退 1 向量 MSI/INTx */
	card->nvec = pci_alloc_irq_vectors(pdev, 2, 2, PCI_IRQ_MSIX);
	if (card->nvec < 0)
		card->nvec = pci_alloc_irq_vectors(pdev, 1, 1,
						   PCI_IRQ_MSI | PCI_IRQ_LEGACY);
	if (card->nvec < 0) {
		err = card->nvec;
		goto err_free_ring;
	}

	/* 6. 非托管 request_irq()，确保清理顺序可控 */
	card->irq0 = pci_irq_vector(pdev, 0);
	err = request_irq(card->irq0, ep_irq_handler, 0, DRV_NAME, card);
	if (err)
		goto err_free_vectors;

	/* 7. 使能硬件中断与全局开关，注册 sysfs 触发接口 */
	writel(IRQ_DMA_DONE, card->bar0 + REG_IRQ_ENABLE);
	writel(CTRL_ENABLE, card->bar0 + REG_CTRL);
	err = device_create_file(&pdev->dev, &dev_attr_dma_selftest);
	if (err)
		goto err_stop_hw;

	return 0;

err_stop_hw:
	ep_hw_quiesce(card);
	free_irq(card->irq0, card);
err_free_vectors:
	pci_free_irq_vectors(pdev);
err_free_ring:
	dma_free_coherent(&pdev->dev, card->ring_bytes,
			  card->ring, card->ring_dma);
	return err;
}
```

这里有三个容易遗漏的工程细节：

1. `struct ep_desc` 用 `__le32` + `__packed` 明确字节序与紧凑布局，避免编译器填充字节或大端平台移植时与 FPGA 位域错位；
2. 64 位 DMA 掩码降级到 32 位后仍须检查返回值，不能假设 32 位一定成功；
3. `err_stop_hw` 分支里先调 `ep_hw_quiesce()` 停硬件并冲刷，再释放中断与描述符环，与 `ep_remove()` 保持同一套安全铁律。

### 第二段：DMA 传输、中断三件套与超时安全停机

下面节选自 `code/B-D.10.6/ep_card_demo.c` 的传输与中断核心路径，逐行对应前文的 6 步时间线：

```c
/* 节选自 code/B-D.10.6/ep_card_demo.c：中断三件套与含超时停机的 DMA 传输 */
static irqreturn_t ep_irq_handler(int irq, void *data)
{
	struct ep_card *card = data;
	u32 pending = readl(card->bar0 + REG_IRQ_STATUS);

	if (!pending)
		return IRQ_NONE;          /* 共享中断下必须放行其他设备 */

	writel(pending, card->bar0 + REG_IRQ_STATUS); /* W1C 写 1 清除 */
	if (pending & IRQ_DMA_DONE)
		complete(&card->dma_done);
	return IRQ_HANDLED;
}

static int ep_dma_transfer(struct ep_card *card, void *buf, size_t len,
			   enum dma_data_direction dir)
{
	struct device *dev = &card->pdev->dev;
	struct ep_desc *d = &card->ring[0];
	dma_addr_t data_dma;
	unsigned long rem;
	u32 flags = DESC_FLAG_VALID |
		    (dir == DMA_TO_DEVICE ? DESC_FLAG_H2C : DESC_FLAG_C2H);
	int ret = 0;

	mutex_lock(&card->dma_lock);

	data_dma = dma_map_single(dev, buf, len, dir);
	if (dma_mapping_error(dev, data_dma)) {
		ret = -ENOMEM;
		goto out_unlock;
	}

	d->addr_lo = cpu_to_le32(lower_32_bits(data_dma));
	d->addr_hi = cpu_to_le32(upper_32_bits(data_dma));
	d->len     = cpu_to_le32(len);
	d->flags   = cpu_to_le32(flags);
	dma_wmb(); /* 确保描述符先对设备可见，再按 MMIO 门铃 */

	reinit_completion(&card->dma_done);
	writel(lower_32_bits(card->ring_dma), card->bar0 + REG_DESC_LO);
	writel(upper_32_bits(card->ring_dma), card->bar0 + REG_DESC_HI);
	writel(1, card->bar0 + REG_DESC_NUM);
	writel(CTRL_ENABLE | CTRL_DMA_START, card->bar0 + REG_CTRL);

	rem = wait_for_completion_timeout(&card->dma_done,
					  msecs_to_jiffies(EP_DMA_TIMEOUT_MS));
	if (rem == 0) {
		writel(CTRL_ENABLE | CTRL_DMA_ABORT, card->bar0 + REG_CTRL);
		(void)readl(card->bar0 + REG_STATUS); /* 冲刷 Posted Write */
		if (!ep_wait_dma_idle(card, 50)) {
			ret = -EIO;
			goto out_unlock; /* 硬件卡死时宁可不解映射，防踩内存 */
		}
		synchronize_irq(card->irq0);
		ret = -ETIMEDOUT;
	}

	dma_unmap_single(dev, data_dma, len, dir);

out_unlock:
	mutex_unlock(&card->dma_lock);
	return ret;
}
```

注意两个关键动作：

- `reinit_completion(&card->dma_done)` 必须在按门铃**之前**执行，防止上一次残留的完成计数让本次 `wait_for_completion_timeout()` 立即误返回；
- `ep_irq_handler()` 保留 `if (!pending) return IRQ_NONE;`：当板卡回退到传统共享 INTx 中断时，若驱动对不属于自己的中断返回 `IRQ_HANDLED`，会导致同线其他外设中断丢失甚至触发内核 `nobody cared` 关闭整条 IRQ 线。

### 第三段：`remove()` 逆序卸载

卸载函数必须严格按“先拆用户入口 → 停硬件并冲刷 → 等忙态归零 → 摘中断 → 关 BusMaster → 释描述符环”的顺序推进（节选自 `code/B-D.10.6/ep_card_demo.c`）：

```c
/* 节选自 code/B-D.10.6/ep_card_demo.c：remove() 严格逆序清理 */
static void ep_remove(struct pci_dev *pdev)
{
	struct ep_card *card = pci_get_drvdata(pdev);

	device_remove_file(&pdev->dev, &dev_attr_dma_selftest);
	ep_hw_quiesce(card);
	ep_wait_dma_idle(card, 50);
	free_irq(card->irq0, card);
	pci_free_irq_vectors(pdev);
	pci_clear_master(pdev);
	dma_free_coherent(&pdev->dev, card->ring_bytes,
			  card->ring, card->ring_dma);
}
```

调用 `ep_hw_quiesce()` 时，内部先 `writel(0, REG_IRQ_ENABLE)` 与 `writel(CTRL_DMA_ABORT, REG_CTRL)`，再紧跟一句 `(void)readl(REG_STATUS)`。<BR>
因为 PCIe 的 `writel()` 是 Posted Write，写完进入片上写缓冲 CPU 就继续执行下一行；只有发起一笔 Non-Posted Read（`readl()`），PCIe 事务排序规则才会强制前面所有写操作真正抵达 FPGA 寄存器，随后执行 `free_irq()` 与 `dma_free_coherent()` 才绝对安全。

---

## <span class="blue"> 构建、加载与验证操作链 [I]

拿到完整代码后，从编译到实测跑通一条完整闭环只需四步：**编译模块 → 加载并核对 `probe()` 探活日志 → 经 `sysfs` 触发一次 4 KB DMA 自测 → 查 `/proc/interrupts` 确认中断计数增长**。<BR>
（本机编译直接用默认 `KDIR`，嵌入式 ARM64 交叉编译只需追加 `ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- KDIR=/path/to/kernel-v6.6`。）

第一步，进入代码目录编译外部内核模块：

```bash
cd code/B-D.10.6 && make
```

```text
make -C /lib/modules/6.6.0/build M=/work/code/B-D.10.6 modules
  CC [M]  /work/code/B-D.10.6/ep_card_demo.o
  MODPOST /work/code/B-D.10.6/Module.symvers
  LD [M]  /work/code/B-D.10.6/ep_card_demo.ko
```

生成 `ep_card_demo.ko` 且零警告即表示头文件、DMA API 与结构体签名与目标内核版本一致。

第二步，加载驱动模块并立即查看内核日志确认 `ID` 探活与 MSI-X 向量数：

```bash
sudo insmod ep_card_demo.ko && dmesg | tail -n 3
```

```text
[  142.310218] ep_card_demo 0000:01:00.0: probed: id=0xcaed0001 ver=0x00010002 nvec=2
```

日志打印 `id=0xcaed0001` 与 `nvec=2`，说明 BAR0 映射、ID 探活、64/32 位 DMA 掩码、Coherent 描述符环分配与 MSI-X 2 向量申请已全部成功。<BR>
若看到 `bad magic 0xffffffff`，直接跳到后文「第二类：BAR 访问错」排查。

第三步，向驱动注册的 `sysfs` 属性写入 `1`，触发一次 4 KB 主机到卡的 DMA 搬运：

```bash
echo 1 | sudo tee /sys/bus/pci/devices/0000:01:00.0/dma_selftest
```

```text
1
```

命令立即返回 `1` 且无 `dmesg` 超时报错，说明 `dma_map_single` → 填描述符 → 按门铃 → FPGA 搬运 → MSI-X 唤醒 → `dma_unmap_single` 六步已完整闭环。

第四步，核对 `/proc/interrupts` 里的中断计数，验证唤醒确实来自硬件 MSI-X 而非误返回：

```bash
grep ep_card_demo /proc/interrupts
```

```text
 74:          1          0          0          0   ITS-MSI 524288 Edge      ep_card_demo
```

向量 `74` 计数从 `0` 变为 `1`，且通道类型为 `ITS-MSI`（x86 平台显示为 `PCI-MSI`），证明 FPGA 确实向主机发出了完成中断并被 `ep_irq_handler()` 正确应答清除。<BR>
测试完毕后执行 `sudo rmmod ep_card_demo` 验证 `ep_remove()` 干净卸载且无 `dmesg` 告警。

---

## <span class="blue"> 用户态受控调试探针：devmem、resource0 与 UIO [I]

在驱动尚未写完、或者需要绕开驱动快速验证“卡到底活没活、寄存器偏移对不对”时，工程师常在用户态直接访问 BAR0。下表对比三条常见路径的适用边界：

| 路径 | 做法 | 适用场景 | 局限与硬边界 |
|---|---|---|---|
| `devmem` 命令 | 按物理地址直接读写 `BAR0+偏移` | 板卡上电首测探活，零代码验证 | 无并发锁、无越界检查；依赖内核未开启 `STRICT_DEVMEM`；须使用 CPU 视角物理地址 |
| sysfs `resource0` | 对 `/sys/bus/pci/devices/<BDF>/resource0` 做 `mmap()` | 用户态脚本或轻量工具批量读寄存器 | 内核自动提供正确物理区间，但拿不到硬件中断；部分发行版受 Secure Boot Lockdown 限制 |
| UIO（`uio_pci_generic`） | 绑定通用 UIO 驱动（源码位于 `drivers/uio/uio_pci_generic.c`），`mmap()` 寄存器 + `read()` 等中断 | 仅需寄存器控制面与低频中断的用户态程序 | **严禁用于正式 DMA 数据面**：用户态无法执行 ARM64 Cache Clean/Invalidate，也无法安全管理 IOMMU 页表映射 |

??? details "⚠️ 用户态写寄存器属于改状态操作，执行前必须满足三项前置条件。"

    1. 确认目标设备尚未绑定内核驱动（若已绑定，先 `echo 0000:01:00.0 > /sys/bus/pci/devices/0000:01:00.0/driver/unbind` 解绑防并发写冲突）；
    2. 核对 `lspci -v -s 0000:01:00.0` 的 `Control:` 行已显示 `Mem+`（否则 BAR 解码器关闭，读回必为全 1）；
    3. 记录修改前的寄存器初值以便恢复。

以主实例 `0000:01:00.0`（BAR0 起始 `0xf4000000`）为例，只读探活与受控写使能的示范如下：

```bash
sudo devmem 0xf4000000 32
```

```text
0xCAED0001
```

读出魔数 `0xCAED0001` 即可在 10 秒内向硬件同事确认 PCIe 链路、BAR 分配与 FPGA 逻辑均处于活态。<BR>
若需进一步测试控制位，先写使能再立即回读核对，测试结束写 `0x0` 恢复初态：

```bash
sudo devmem 0xf4000008 32 0x1 && sudo devmem 0xf4000008 32
```

```text
0x00000001
```

确认寄存器可正常读写后，执行恢复与重新绑定驱动：

```bash
sudo devmem 0xf4000008 32 0x0
echo 0000:01:00.0 | sudo tee /sys/bus/pci/drivers/ep_card_demo/bind
```

```text
0000:01:00.0
```

若需要真正把用户态用于高速 DMA 数据面（如 DPDK 网卡或用户态 NVMe），标准路径不是 UIO，而是依托 IOMMU 隔离与安全地址翻译的 **VFIO** 框架；在嵌入式常规 EP 卡开发里，数据面应统一留在内核态通过标准 DMA API 实现。

---

## <span class="blue"> 联调排障：以 ID 探活为分水岭的四类故障路径 [I→M]

EP 卡联调时最忌讳在驱动代码与 FPGA 逻辑之间盲猜。把现象按层次切成四个互不重叠的故障域，每一类都有明确的收敛顺序：

1. **第一类：枚举失败（`lspci` 看不到设备）**<BR>
   此时驱动 `probe()` 根本不会被调用，软件代码无需查看。<BR>
   按顺序检查：`dmesg | grep -i pci` 查主控驱动日志 → 示波器核对 `REFCLK`（100 MHz）与 `PERST#` 上电复位时序（参考 10.1） → 读取 Root Port 链路状态判断 LTSSM 卡在 `Detect` 还是 `Polling` → 必要时在设备树或配置空间强制降速（如 Gen4 降至 Gen1）保底验证。
2. **第二类：BAR 访问错（`lspci` 可见，但 `ID` 读不对）**<BR>
   问题严格落在 BAR 分配与地址翻译层。先查 `lspci -vv -s 0000:01:00.0` 的 `Control:` 行确认 `Mem+` 置位；<BR>
   读回全 `0xFFFFFFFF` 优先查主控设备树 `ranges` 或 iATU 出站翻译窗口（参考 10.2）；读回全 `0x00000000` 检查 BAR 是否因桥窗口不足而未分到地址；读回随机乱码则转入 10.4 排查信号完整性与 AER 报错。
3. **第三类：DMA 超时或数据错（`ID` 读对，但搬运失败或内容错乱）**<BR>
   先分清是“完全没动”还是“动了但数据错”：<BR>
   **超时没动**优先核对 `lspci -vv` 里的 `BusMaster+` 是否置位、DMA 掩码是否超过物理地址上限、以及 FPGA 门铃偏移与中断使能位是否对得上；**完成但数据错**优先用最小单缓冲验证，依次核对 ARM64 `dma_map_single`/`dma_unmap_single` 方向参数、描述符是否漏转小端（`cpu_to_le32`）以及结构体对齐填充字节。
4. **第四类：性能不达标（功能全通，但吞吐远低于链路理论值）**<BR>
   先读 `/sys/bus/pci/devices/0000:01:00.0/current_link_speed` 与 `current_link_width` 排除物理降速降宽（如 x4 跌成 x1）；<BR>
   再查软件批量粒度（单描述符仅搬 4 KB 且同步等待中断，吞吐会被中断延迟吃掉，量产须把描述符环排满并采用 NAPI/批量完成）；最后查 MSI-X 绑核分布与 AER 可纠正错误计数（参考 10.4 排除重传损耗）。

> 💡 联调期的黄金取证组合：`devmem` 探活 + `lspci -vv` 查 `Mem+/BusMaster+` + 示波器看 `PERST#/REFCLK`。<BR>
> 软硬件双方先用这三件证据把物理链路和地址窗口证清，剩下的问题就全部收敛到寄存器手册与代码的逐位核对。

---

## <span class="blue"> 无硬件后备：QEMU `edu` 真实虚拟设备对照与验证 [I]

手头没有物理 FPGA 卡时，不必空读代码。<BR>
QEMU 内置了一块专门用于教学与驱动框架验证的虚拟 PCI 设备 **`edu`**（Vendor/Device 固定为 `1234:11e8`，实现见 QEMU 官方源码 [`hw/misc/edu.c`](https://gitlab.com/qemu-project/qemu/-/blob/master/hw/misc/edu.c){: target="_blank" rel="noopener noreferrer"} 与规格文档 [`docs/specs/edu.rst`](https://gitlab.com/qemu-project/qemu/-/blob/master/docs/specs/edu.rst){: target="_blank" rel="noopener noreferrer"}），它实现了与主实例同构的最小闭环：BAR0 寄存器探活、单次 DMA 搬运与 MSI/INTx 中断。

下表把主实例 FPGA 的教学约定与 QEMU `edu` 的**真实硬件规格**逐项对照，改写驱动适配 `edu` 时只需替换 ID 表、寄存器偏移与 DMA 掩码：

| 维度 | 主实例 FPGA EP 卡（教学约定） | QEMU `edu`（真实虚拟硬件） |
|---|---|---|
| Vendor : Device ID | `0x10ee:0x7024` | `0x1234:0x11e8` |
| BAR0 窗口与探活 | 64 KB；`0x00` 读出 `0xCAED0001` | 1 MB；`0x00` 读出 `0x010000ed`；`0x04` 写入值按位取反（`~val`）回读 |
| 中断寄存器 | `0x10 IRQ_STATUS`（W1C）、`0x14 IRQ_ENABLE` | `0x24` 只读状态、`0x60` 触发（WO）、`0x64` 应答清零（WO）；支持 INTx 与 1 向量 MSI |
| DMA 组织形式 | 64 项 Coherent 描述符环（`0x20/24/28`） | 单次搬运寄存器：`0x80` src、`0x88` dst、`0x90` count、`0x98` cmd（`bit0` 启动、`bit1` 方向、`bit2` 完成发中断） |
| 卡内 DMA 缓冲区 | 卡内 DDR 缓冲 | 固定在设备偏移 `0x40000`，容量 4 KB（`4096 B`） |
| **DMA 寻址掩码** | 64 位（降级 32 位） | **默认 28 位（`DMA_BIT_MASK(28)`，上限 256 MB）**，可用 `-device edu,dma_mask=...` 覆盖 |

??? details "⚠️ 适配 QEMU `edu` 的头号必踩坑是 28-bit DMA 掩码。"

    `edu` 默认把 `dma_mask` 硬设为 `(1UL << 28) - 1`（`0x0FFFFFFF`，仅能寻址低 256 MB 物理内存）。<BR>
    如果驱动里直接写 `dma_set_mask_and_coherent(dev, DMA_BIT_MASK(64))`，Linux 会把高位物理地址直接传给 `edu`，触发 QEMU 侧 DMA 地址越界断言或静默失败。正确做法是在 `edu` 驱动中显式调用 `dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(28))`，或在启动 QEMU 时通过 `dma_mask=0xffffffff` 放宽虚拟硬件限制。

在宿主机启动带 `edu` 设备的最小虚拟机（以 x86_64 为例，需备好内核镜像与根文件系统）：

```bash
qemu-system-x86_64 -M pc -m 512M -nographic \
  -kernel bzImage -initrd rootfs.cpio.gz \
  -append "console=ttyS0" -device edu
```

进入虚拟机终端后，先用 `lspci` 确认 `1234:11e8` 已被枚举并拿到 BAR0 地址：

```bash
lspci -nn -d 1234:11e8 -vv | head -n 6
```

```text
00:04.0 Unclassified device [00ff]: Device [1234:11e8] (rev 10)
	Control: I/O- Mem+ BusMaster- SpecCycle- MemWINV- VGASnoop- ParErr- Stepping- SERR- FastB2B- DisINTx-
	Status: Cap+ 66MHz- UDF- FastB2B- ParErr- DEVSEL=fast >TAbort- <TAbort- <MAbort- >SERR- <PERR- INTx-
	Interrupt: pin A routed to IRQ 11
	Region 0: Memory at febf0000 (32-bit, non-prefetchable) [size=1M]
```

看到 `Device [1234:11e8]` 与 `Region 0: Memory at febf0000 [size=1M]` 后，即可用 `devmem` 或改好 ID 表与偏移的驱动验证 `0x00` 读出 `0x010000ed`、`0x04` 写入 `0x12345678` 读回 `0xedcba987`（按位取反），再经 `0x80/0x88/0x90/0x98` 把主机内存搬入 `0x40000` 并触发 `0x100` DMA 完成中断。<BR>
先在虚拟环境里把 `dma_map_single`、超时停机和中断清理练熟，拿到真实 FPGA 板卡时就能把全部精力聚焦在物理链路与硬件寄存器差异上。

> 下面的交互沙盘汇总了本节两条核心主线：**模式 A** 按步演示 6 步 DMA 数据流与三种典型故障（漏开 `BusMaster`、超时直接解映射踩内存、接收路径漏 Cache 失效）的现场变化；**模式 B** 切换四类联调故障分水岭，并提供主实例 FPGA 与 QEMU `edu` 的寄存器对照面板。

<div class="interactive-demo">
<iframe src="../html/10.6-pcie-ep-dma-sandbox.html" title="FPGA EP 卡 DMA 数据流、超时清理与联调分水岭交互沙盘" loading="lazy" style="width:100%;height:780px;border:0;"></iframe>
<noscript>
<p>交互沙盘兜底摘要（主实例 <code>0000:01:00.0</code> BAR0 <code>0xf4000000</code>，对照实例 QEMU <code>edu</code> <code>1234:11e8</code>）：</p>
<ul>
<li><strong>正常 6 步 DMA 闭环</strong>：<code>dma_map_single</code>（Cache Clean） → 写小端 Coherent 描述符与 <code>dma_wmb()</code> → 写 <code>DESC_LO/HI/NUM</code> 与 <code>CTRL_DMA_START</code> 门铃 → FPGA 凭 <code>BusMaster+</code> 发起上行 MRd TLP 搬运 4 KB → 置位 <code>IRQ_STATUS</code> 并触发 MSI-X（W1C 清零 + <code>complete()</code>） → <code>dma_unmap_single</code> 回收所有权。</li>
<li><strong>三大故障对照</strong>：漏调 <code>pci_set_master()</code> 表现为 BAR 读写正常但 DMA 静默超时；超时后直接 <code>dma_unmap_single()</code> 会导致在途 DMA 踩内存，必须先写 <code>CTRL_DMA_ABORT</code> + <code>readl()</code> 冲刷 + 等忙态归零 + <code>synchronize_irq()</code>；接收路径漏 Cache Invalidate 会让 ARM64 CPU 读到旧 Cache Line。</li>
<li><strong>联调四类分水岭与 QEMU <code>edu</code></strong>：以 <code>0x00 ID</code> 探活切分“枚举/BAR/翻译”与“DMA/接口”两域；QEMU <code>edu</code> 位于 <code>1234:11e8</code>，<code>0x00=0x010000ed</code>、<code>0x04</code> 按位取反、<code>0x80..0x98</code> 单次 DMA 搬入 <code>0x40000</code>（4 KB），默认 <strong>28-bit DMA mask</strong>。</li>
</ul>
</noscript>
</div>

---

## <span class="blue"> 本节总结

写通一块陌生 FPGA PCIe EP 卡，靠的不是把 10.3 的 API 背成顺口溜，而是守住三道硬边界：

1. **第一道是 `probe()` 首读 `ID` 魔数的分水岭**：它一次把物理枚举、BAR 分配、地址翻译和内核映射四个环节与后面的驱动业务切成两个不相交的问题域；
2. **第二道是 `pcim_enable_device()` 的托管边界与逆序清理铁律**：`dma_alloc_coherent()` 永远需要手动回收，卸载与超时路径必须先停硬件并用 `readl()` 冲刷 Posted Write，再摘中断、最后解映射或释放内存；
3. **第三道是软硬件调试边界**：用 `devmem` 和 QEMU `edu`（盯紧 28-bit 掩码）把活性与驱动框架提前证清，真板联调时就能一针见血锁定寄存器位域差异。

### 速查表

| 关注点 | 核心机制与工程落点 |
|---|---|
| `ID` 探活分水岭 | `readl(bar0 + 0x00)` 核对魔数；全 1 查翻译/`Mem+`，全 0 查 BAR 分配，读对即进入接口层 |
| 寄存器 W1C 根因 | 写 1 清零只清软件已读到的挂起位，避免读-改-写窗口误抹并发新中断 |
| 6 步 DMA 序列 | `dma_map_single` → 填小端描述符 + `dma_wmb()` → 写环基址 + 门铃 → EP 发 TLP → MSI-X W1C 唤醒 → `dma_unmap_single` |
| 超时清理红线 | 严禁超时直接解映射；必须 `ABORT` → `readl()` 冲刷 → 等 `DMA_BUSY` 清零 → `synchronize_irq()` → `dma_unmap_single` |
| `pcim` 托管边界 | `pcim_enable_device()` 托管 BAR 与 `pci_alloc_irq_vectors()`，**不托管 `dma_alloc_coherent()`**；用 `request_irq()` 锁死释放顺序防 UAF |
| 用户态受控探针 | `devmem`/`resource0` 仅作解绑后的调试探针；UIO 止步于控制面，DMA 数据面留在内核态（或 VFIO） |
| 联调四类收敛 | 枚举失败查时钟复位/LTSSM；BAR 错查 `Mem+`/`ranges`；DMA 错查 `BusMaster+`/Cache/小端；性能差查降速/环深度/AER |
| QEMU `edu` 后备 | `1234:11e8`，1 MB BAR0，`0x00=0x010000ed`，`0x04` 按位取反，`0x80..0x98` 搬入 `0x40000`，默认 **28-bit DMA mask** |

### 本节自查

??? details "Q1：`probe()` 里读 `ID` 寄存器返回 `0xFFFFFFFF` 和返回随机乱码，分别指向哪一层的问题？"

    返回 `0xFFFFFFFF` 是 PCIe 事务层在目标地址无响应、Master Abort 或 Root Complex 地址翻译失配时由硬件填充的固定全 1 错误值，应按顺序排查 `lspci -vv` 中的 `Mem+` 是否置位、BAR0 物理地址是否有效以及主控设备树 `ranges`/iATU 出站窗口是否与 BAR 区间对齐。<BR>
    返回随机乱码（每次读值漂移或偶发位翻转）说明事务已经到达 EP 但链路数据出错，应转向 B-D.10.4 排查高速信号完整性、均衡参数与 AER 错误计数。

??? details "Q2：驱动里已经用了 `pcim_enable_device()`，为什么 `probe()` 失败分支和 `remove()` 仍必须手动 `dma_free_coherent()`，而且本节刻意不用 `devm_request_irq()`？"

    核对 Linux v6.6 源码可知，`pcim_enable_device()` 的 devres 托管覆盖 BAR 区域与 `pci_alloc_irq_vectors()`（借助 `is_msi_managed`），但绝不托管 `dma_alloc_coherent()`，漏调 `dma_free_coherent()` 会导致一致性 DMA 内存永久泄漏。<BR>
    刻意不用 `devm_request_irq()` 是为了避免释放时序倒挂：`devm_*` 回调在 `remove()` 返回之后才执行，若 `remove()` 里先释放了描述符环而中断处理函数尚未注销，窗口期内到达的硬件中断就会触发 UAF 崩溃；显式调用 `ep_hw_quiesce()` + `free_irq()` + `dma_free_coherent()` 才能把清理顺序锁死。

??? details "Q3：`wait_for_completion_timeout()` 返回 `0`（DMA 超时）时，为什么不能像正常路径那样直接 `dma_unmap_single()` 后返回 `-ETIMEDOUT`？"

    超时只代表驱动在 1 秒内没有收到完成中断，硬件 DMA 引擎可能仅仅是拥塞滞后、中断线配置错误，此时它仍在向 `data_dma` 对应的物理页发起读写 TLP。<BR>
    如果直接调用 `dma_unmap_single()` 并把缓冲区释放回内核，滞后到达的 DMA 写入就会静默踩坏其他内核模块或进程的数据，或在开启 IOMMU 时触发致命 Page Fault。必须先写 `CTRL_DMA_ABORT` 中止硬件、用 `readl()` 冲刷 Posted Write、轮询确认 `DMA_BUSY` 归零并执行 `synchronize_irq()`，才能安全解除映射。

??? details "Q4：为什么用户态 UIO 驱动可以做寄存器控制面和中断响应，却严禁用来做正式产品的 DMA 数据面？"

    UIO 仅把 BAR 物理页 `mmap()` 到用户态虚拟空间并提供一个阻塞 `read()` 监听中断，它没有向用户态暴露内核的 DMA 子系统接口。<BR>
    在无硬件缓存一致性的嵌入式 ARM64 平台上，用户态既无法执行特权级 Cache Clean/Invalidate 指令来同步流式缓冲，也无法安全地向硬件提供受 IOMMU 保护的总线地址。正式产品的用户态高速 DMA 必须改用基于 IOMMU 隔离的 VFIO，常规场景则留在内核态通过标准 DMA API 实现。

??? details "Q5：在 QEMU `edu`（`1234:11e8`）上改写本节驱动时，为什么直接沿用 `DMA_BIT_MASK(64)` 会导致 DMA 失败？"

    QEMU `edu` 虚拟设备在默认配置下把内部 `dma_mask` 设为 28 位（`0x0FFFFFFF`，最大仅能寻址低 256 MB 物理内存）。<BR>
    若驱动向内核声明设备支持 64 位寻址，内核分配的流式缓冲区物理地址一旦落在 256 MB 以上，写入 `edu` 的 `0x80`/`0x88` 寄存器后就会超出虚拟设备寻址范围而失败。适配 `edu` 时必须在驱动中调用 `dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(28))`，或在启动 QEMU 时通过 `-device edu,dma_mask=0xffffffff` 放宽该限制。
