# B-D.10.3 PCIe Linux 驱动与 DMA

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[I→M] | 预计阅读时间：40 分钟

## <span class="blue"> 本节导读

在 [B-D.10.2 第三页](B-D.10.2_PCIe枚举与配置空间_verification.md) 中，系统已经完成 PCIe 总线扫描，为 Gen4 x4 NVMe `0000:62:00.0`（Vendor/Device `0x1234:0x5678`，Class `0x010802`）建立起 `pci_dev` 对象，分配了 16 KB 的 64 位 BAR0 窗口（`0xf4000000～0xf4003fff`），并解析出位于 `BAR0+0x2000` 的 4 向量 MSI-X 能力表。

但此时设备仍处于静默状态：BAR 尚未映射到内核虚拟地址，DMA 权限尚未打开，中断向量尚未写入硬件。<BR>
本节解决的核心问题是：**Linux PCIe 驱动如何按硬件依赖顺序在 `probe()` 中接管 BAR、DMA 与 MSI-X，如何在缓存非一致的嵌入式 SoC 上安全跑通完整 DMA 生命周期，并在卸载或异常移除时干净收回资源？**

本节继续沿用教学主实例 NVMe `0000:62:00.0`（`0x1234:0x5678`），以一条「64 B Coherent 描述符 + 4 KB Streaming 数据缓冲 + MSI-X 唤醒」的完整收发链路贯穿全文，另以 Intel AX210（PCIe 3.0 x1、单向量 MSI）作为对照说明低队列设备的取舍。

本节与全书其他篇章的分工明确：

1. 通用 `bus-device-driver` 匹配与 `devm` 框架归主线第 11 章，
2. 中断控制器内部路由归主线第 10 章，
3. 字符/块/网络子系统封装归 D 扩展；
4. 本节聚焦 PCI 总线特有的驱动激活顺序、DMA 缓存一致性与错误恢复。
5. 文中所有内核 API 与源码行号均核对自 Linux v6.6；示例命令输出与日志按工具真实格式构造，用于演示驱动接管与内核观测面的对应关系，并非某台特定实机的现场采集。

本节覆盖：

- 主控驱动、PCI Core 与设备驱动的三层接管边界；
- 按硬件依赖顺序推进的 `probe()` 7 步激活、`remove()` 逆序清理与 `devm` 释放顺序风险；
- BAR MMIO 映射属性（`Device-nGnRE`）、Posted Write 刷出与 64/32 位 DMA 掩码（含 SWIOTLB 机理）；
- 从 64 B Cache Line 推导出的缓存一致性根因、Coherent/Streaming 性能账本、双向同步序列与 Scatter-Gather；
- MSI-X 从内核向量分配到 Posted Memory Write TLP 的落地路径与多核绑核；
- 热拔出读回 `0xFFFFFFFF` 判据、`pci_error_handlers` 恢复链与运行态只读核验。

---

## <span class="blue"> 驱动接管的边界：PCI Core 交接了什么

在写第一行驱动代码之前，先厘清硬件从上电到 `probe()` 被调用之间，内核里三个角色各自完成了哪一段工作。<br>
很多驱动调试之所以原地打转，正是因为把主控驱动或枚举阶段的问题当成了设备驱动的故障。

1. **主控驱动（SoC 原厂提供，如 `pcie-dw-rockchip.c`）**：<BR>
   解析设备树里的参考时钟、复位引脚（`PERST#`）和地址翻译表（`ranges`），初始化 PHY 并拉起 LTSSM，使链路进入 `L0`，随后向 PCI Core 注册根桥 `pci_host_bridge`。
2. **PCI Core（`drivers/pci/`）**：<BR>
   按 10.2 的深度优先算法经 ECAM 扫描总线树，为发现的每个 Function 分配 `struct pci_dev`，探测并分配 BAR0 `0xf4000000～0xf4003fff`，将设备挂入 `pci_bus_type` 总线。此时设备硬件已可见，但 `Command` 寄存器里的 `Mem` 与 `BusMaster` 位默认保持关闭（由驱动按需打开）。
3. **设备驱动（如 `nvme.ko`、`iwlwifi.ko` 或自定义驱动）**：<BR>
   向 PCI Core 注册一张 `struct pci_driver`（定义见 [`include/linux/pci.h:918-936`](code/B-D.10.3/kernel-v6.6/include/linux/pci.h){: data-code-viewer="true" data-code-title="pci.h · struct pci_driver" data-code-path="Linux v6.6 · include/linux/pci.h" data-code-lines="918-936"}），内核把设备的身份字段与驱动 ID 表比对命中后，通过 `drivers/pci/pci-driver.c` 里的 `pci_device_probe()` 回调驱动的 `.probe()`。

这条交接边界直接对应第一道排障分水岭：如果在终端执行 `lspci` 根本看不到 `0000:62:00.0`，说明问题出在物理链路（时钟、复位、LTSSM）或主控驱动，设备驱动代码一行都不会执行；只有当 `lspci` 能读出设备且 BAR 已分配，驱动仍无法读写或收发数据时，才进入本节的排查域。

### 驱动匹配：精确 ID 与 Class 通配的取舍

与 platform 驱动依靠设备树 `compatible` 字符串不同，PCIe 硬件在配置空间偏移 `0x00～0x0b` 自带身份铭牌，PCI Core 据此完成匹配（匹配逻辑位于 `drivers/pci/pci-driver.c` 的 `pci_match_id()`）：

- **精确匹配**：使用 `PCI_DEVICE(vendor, device)` 匹配配置空间 `0x00`（Vendor ID）与 `0x02`（Device ID）。<br>
  例如匹配本例教学设备 `0x1234:0x5678`。
- **类别通配**：使用 `PCI_DEVICE_CLASS(dev_class, mask)` 匹配偏移 `0x08` 处的 24 位 Class Code。<br>
  例如 Linux v6.6 原生 NVMe 驱动 [`nvme_id_table`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_id_table" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3480-3488"} 直接用 `PCI_DEVICE_CLASS(PCI_CLASS_STORAGE_EXPRESS, 0xffffff)`（即 `0x010802`）通吃所有遵循 NVMe 标准的各家 SSD，而无需为每个厂商新料号改代码。

驱动源码末尾的 `MODULE_DEVICE_TABLE(pci, ...)` 宏会把这张 ID 表编译进 `.ko` 模块的元数据节；设备枚举后内核通过 uevent 广播 `MODALIAS=pci:v00001234d00005678...`，用户态 `udev` 据此自动调用 `modprobe` 加载模块并触发 `probe()`。

如果模块已编译但 `probe()` 从未被调用，先核对 `lspci -D -s 0000:62:00.0 -nn` 方括号里的十六进制 ID 与 ID 表是否逐位一致，再检查是否已有其他驱动（例如通用 `nvme` 驱动）提前占用了该设备。

---

## <span class="blue"> 驱动注册与 probe()：按硬件依赖顺序激活设备

`probe()` 里常见的七八个内核调用不是风格习惯，而是由 PCIe 硬件电路状态机决定的严格先后依赖。<br>
在看结构体和代码之前，先按时间线推演硬件侧到底发生了什么：

1. **打开地址解码器（Enable Device）**：<BR>
   设备刚枚举完时，配置空间 `0x04 Command` 寄存器的 `bit 1`（Memory Space Enable）可能为 `0`。此时设备拒绝响应任何发往 `0xf4000000` 的 Memory TLP。驱动必须先置位该位，并唤醒可能处于低功耗 `D3` 态的设备回到 `D0` 态。
2. **独占资源并建立 CPU 虚拟地址映射（Request + iomap）**：<BR>
   CPU 不能直接用物理地址访问硬件，必须把 BAR0 物理区间 `0xf4000000～0xf4003fff` 登记进内核 `iomem_resource` 树（防止两个驱动同时操作同一块硬件），再建立一段带有非缓存属性的内核虚拟地址页表映射。
3. **授予设备发起 DMA 的资格（Set Bus Master）**：<BR>
   `Command` 寄存器的 `bit 2`（Bus Master Enable）默认清零，用于防止驱动尚未准备好内存缓冲区时，设备擅自向主存发起写入破坏内核数据。**如果不置位该位，CPU 通过 BAR0 读写设备寄存器完全正常（方向是 CPU → EP），但设备一试图主动发 DMA 读写 TLP（方向是 EP → RC），硬件逻辑会直接丢弃请求，表现为 DMA 静默超时。**
4. **向内核声明设备的 DMA 寻址能力（Set DMA Mask）**：<BR>
   如果设备内部 DMA 引擎地址寄存器只有 32 位，最大只能寻址 `0x00000000～0xFFFFFFFF`（4 GB）；而在 8 GB 内存的 ARM64 开发板上，内核普通分配的物理页极可能落在 4 GB 以上。驱动必须告知 DMA 子系统本设备的有效位宽，内核才能在分配内存时避开高位或启用中转缓冲。
5. **写入 MSI-X 向量表并挂接中断处理函数（Alloc IRQ Vectors）**：<BR>
   按 10.2 查出的能力，本例 NVMe 的 MSI-X 表位于 `BAR0+0x2000`，因此**必须在 BAR0 完成映射之后**，内核才能把中断控制器的目标地址（Message Address）和向量数据（Message Data）写入 `BAR0+0x2000`，随后才允许设备触发中断。
6. **分配描述符环并初始化设备硬件**：<BR>
   在一切总线权限与中断通道就绪后，驱动分配 Coherent 描述符内存、把描述符物理/DMA 基址写进 BAR0 寄存器，最后写门铃寄存器让硬件进入工作态。

下图把 `0000:62:00.0` 的 `probe()` 7 步激活路径与 `remove()` 逆序回收路径放在同一视图中对照，阅读时先沿左半侧自上而下核对硬件状态切换，再对照右半侧观察退出时为何必须先停硬件再拆资源：

![NVMe 0000:62:00.0 的 probe() 7 步硬件激活与 remove() 逆序回收生命周期](svg/10.3-pcie-probe-lifecycle.svg)

对照这张生命周期图可以看出：**`remove()` 必须严格按“先止血、后拆桥”的逆序执行**。如果先解除 BAR0 映射或释放描述符内存，设备硬件却还在向旧地址写 DMA 数据或发 MSI-X 中断，就会立即引发内核页错误或静默踩内存。

### 完整最小骨架：v6.6 托管写法与 `remove()` 清理

下面是一份遵循 Linux v6.6 规范的完整最小驱动骨架（教学构造骨架，保留全部核心错误路径与 `remove()` 清理，可直接对照真实 NVMe 驱动 [`nvme_probe()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_probe()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="2980-3030"} 与 [`nvme_remove()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_remove()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3112-3136"}）：

```c
/* 文件：demo_nvme_pci.c（教学完整最小骨架，基于 Linux v6.6 PCI/DMA API） */
#include <linux/module.h>
#include <linux/pci.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>

#define REG_CTRL        0x0014  /* 控制器使能/复位寄存器 */
#define REG_DESC_LO     0x0028  /* Coherent 描述符基址低 32 位 */
#define REG_DESC_HI     0x002c  /* Coherent 描述符基址高 32 位 */
#define REG_DOORBELL    0x1000  /* 提交门铃寄存器 */

struct demo_desc {
    __le64 dma_addr;            /* 数据缓冲区总线地址 */
    __le32 len;                 /* 本次传输字节数 */
    __le32 flags;               /* 方向与完成标志 */
} __packed;                     /* 实际硬件按 64 B 对齐填充 */

struct demo_dev {
    struct pci_dev *pdev;
    void __iomem *bar0;         /* BAR0 映射后的内核虚拟基址 */
    struct demo_desc *desc_cpu; /* 64 B Coherent 描述符 CPU 虚拟地址 */
    dma_addr_t desc_dma;        /* 64 B Coherent 描述符设备总线地址 */
    int nvec;                   /* 实际申请到的中断向量数 */
};

static irqreturn_t demo_irq_handler(int irq, void *data)
{
    struct demo_dev *ddev = data;
    /* MSI-X 向量独占，无需读共享状态位判源；唤醒等待队列或调度 NAPI/工作队列 */
    return IRQ_HANDLED;
}

static int demo_probe(struct pci_dev *pdev, const struct pci_device_id *id)
{
    struct demo_dev *ddev;
    int ret, irq;

    ddev = devm_kzalloc(&pdev->dev, sizeof(*ddev), GFP_KERNEL);
    if (!ddev)
        return -ENOMEM;
    ddev->pdev = pdev;
    pci_set_drvdata(pdev, ddev);

    /* 1. 置位 Command.Mem，唤醒设备（位于 drivers/pci/devres.c，失败自动托管回滚） */
    ret = pcim_enable_device(pdev);
    if (ret)
        return ret;

    /* 2. 独占 BAR0 并在内核页表建立非缓存 MMIO 映射（BIT(0) 表示 BAR0） */
    ret = pcim_iomap_regions(pdev, BIT(0), KBUILD_MODNAME);
    if (ret)
        return ret;
    ddev->bar0 = pcim_iomap_table(pdev)[0];

    /* 3. 置位 Command.BusMaster（drivers/pci/pci.c），允许设备主动发起 DMA TLP */
    pci_set_master(pdev);

    /* 4. 声明 DMA 寻址位宽：优先 64 位，平台不支持则回退 32 位 */
    ret = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(64));
    if (ret)
        ret = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(32));
    if (ret)
        return ret;

    /* 5. 申请 1~4 个中断向量，优先 MSI-X（写入 BAR0+0x2000），自动降级 MSI -> INTx */
    ddev->nvec = pci_alloc_irq_vectors(pdev, 1, 4,
                                       PCI_IRQ_MSIX | PCI_IRQ_MSI | PCI_IRQ_LEGACY);
    if (ddev->nvec < 0)
        return ddev->nvec;

    /* 6. 分配 64 B 一致性描述符，写入硬件基址寄存器 */
    ddev->desc_cpu = dma_alloc_coherent(&pdev->dev, 64, &ddev->desc_dma, GFP_KERNEL);
    if (!ddev->desc_cpu) {
        ret = -ENOMEM;
        goto err_free_irq_vec;
    }
    writel(lower_32_bits(ddev->desc_dma), ddev->bar0 + REG_DESC_LO);
    writel(upper_32_bits(ddev->desc_dma), ddev->bar0 + REG_DESC_HI);

    /* 7. 按索引取向量号并注册中断处理函数（严禁用 pdev->irq + i） */
    irq = pci_irq_vector(pdev, 0);
    ret = request_irq(irq, demo_irq_handler, 0, KBUILD_MODNAME, ddev);
    if (ret)
        goto err_free_coherent;

    writel(0x1, ddev->bar0 + REG_CTRL); /* 启动控制器 */
    readl(ddev->bar0 + REG_CTRL);       /* 读回同一 BAR，冲刷 Posted Write 路径 */
    return 0;

err_free_coherent:
    dma_free_coherent(&pdev->dev, 64, ddev->desc_cpu, ddev->desc_dma);
err_free_irq_vec:
    pci_free_irq_vectors(pdev);
    return ret;
}

static void demo_remove(struct pci_dev *pdev)
{
    struct demo_dev *ddev = pci_get_drvdata(pdev);

    /* 1. 先停硬件并冲刷写入，阻止设备继续发起新 DMA 或中断 */
    writel(0x0, ddev->bar0 + REG_CTRL);
    readl(ddev->bar0 + REG_CTRL);

    /* 2. 释放中断并等待正在执行的 ISR 退出（synchronize_irq 内含于 free_irq） */
    free_irq(pci_irq_vector(pdev, 0), ddev);
    pci_free_irq_vectors(pdev);

    /* 3. 硬件彻底静默后，再释放 Coherent 描述符内存 */
    dma_free_coherent(&pdev->dev, 64, ddev->desc_cpu, ddev->desc_dma);

    /* 4. BAR0 映射、resource 占用与 pci_disable_device 由 pcim_* 在 remove 返回后自动收回 */
}

static const struct pci_device_id demo_ids[] = {
    { PCI_DEVICE(0x1234, 0x5678) },
    { 0, }
};
MODULE_DEVICE_TABLE(pci, demo_ids);

static struct pci_driver demo_driver = {
    .name     = KBUILD_MODNAME,
    .id_table = demo_ids,
    .probe    = demo_probe,
    .remove   = demo_remove,
};
module_pci_driver(demo_driver);
```

注意上面骨架里一个极易踩坑的细节：**为什么中断用的是手动 `request_irq()`/`free_irq()`，而不是全套 `devm_request_irq()`？**

??? details "⚠️ 混合使用 `devm_request_irq()` 与 `remove()` 手动清理会引发中断释放后使用（Use-After-Free）。"

    内核会在 `remove()` 函数**完全返回之后**才倒序执行 `devm_*` 回调：如果驱动在 `remove()` 里手动释放了 `desc_cpu` 或注销了队列，而中断处理函数靠 `devm_request_irq()` 托管，那么在 `remove()` 执行期间一旦硬件再发来一个中断，ISR 就会访问已被释放的结构体。因此标准工程实践只有两种：要么在 `remove()` 开头显式停硬件并手动 `free_irq()`（如上例）；要么彻底不用手写清理，把停硬件动作也用 `devm_add_action_or_reset()` 注册进托管链，保证释放顺序严格逆序。

对照真实 Linux v6.6 NVMe 驱动源码，它同样严格遵循这套硬件顺序，只是按模块拆成独立函数：

1. [`nvme_dev_map()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_dev_map()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="2852-2866"} 请求内存区域并调用 [`nvme_remap_bar()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_remap_bar()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1695-1714"} 做 `ioremap()`，
2. [`nvme_pci_alloc_dev()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_pci_alloc_dev()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="2948-2960"} 设置 64 位 DMA 掩码，
3. [`nvme_pci_enable()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_pci_enable()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="2468-2492"} 依次调用 `pci_enable_device_mem()`（仅使能 Memory 空间，不开老式 I/O 端口）、`pci_set_master()` 和 `pci_alloc_irq_vectors()`。

### BAR MMIO 的两个硬件真相：页表属性与 Posted Write 刷出

映射 BAR0 后，代码里必须通过 `readl()`/`writel()` 访问寄存器，严禁直接解引用 `*(u32 *)bar0`。<BR>
这背后有两层硬件根因：

1. **MMIO 映射页表属性（ARM64 `Device-nGnRE`）**：<BR>
   `pcim_iomap_regions()` / `ioremap()` 为 BAR0 建立页表时，会关闭 CPU Cache（Non-cacheable）并禁止读合并与乱序重排（在 ARM64 上对应 `Device-nGnRE`：non-Gathering、non-Reordering、Early Write Acknowledgement）。<BR>
   如果像普通内存一样开 Cache，连续两次读状态寄存器只会命中 CPU Cache 里的旧值，永远等不到硬件就绪位翻转。
2. **Posted Write 滞留与读回冲刷**：<BR>
   按 10.1 讲过的事务层规则，CPU 执行 `writel()` 往 BAR0 写寄存器发出的是一条 **Posted Memory Write TLP**，写指令进到片上总线或 Root Complex 写缓冲后 CPU 就立即继续执行下一行代码，并不等待 TLP 真正抵达 NVMe。<BR>
   因此，在 `demo_remove()` 里执行完 `writel(0x0, ddev->bar0 + REG_CTRL)` 停硬件后，必须紧跟一句 `readl(ddev->bar0 + REG_CTRL)`。<BR>
   PCIe 事务排序规则保证**同一路径上的 Non-Posted Read 必须等它之前的所有 Posted Write 全部到达终点后才能返回结果**，这一记空读就是把停机命令彻底冲刷到设备寄存器的硬件同步点。

### 64 位与 32 位 DMA 掩码：4 GB 边界与 SWIOTLB 中转

驱动里为什么要先试 `DMA_BIT_MASK(64)`，失败再回退 `DMA_BIT_MASK(32)`？因为 32 位无符号地址的上限恰好是 \(2^{32} = 4~\text{GB}\)。

当 ARM64 开发板配有 8 GB 内存，而一块旧 PCIe 卡的 DMA 引擎只认 32 位地址时，内核若把物理地址 `0x1_2000_0000`（4.5 GB 处）交给网卡，设备硬件会把高 32 位直接截断，往 `0x2000_0000` 写入数据，造成灾难性的静默内存踩踏。

> SWIOTLB（Software I/O Translation Lookaside Buffer，软件 I/O 缓冲池）：当设备 DMA 掩码小于目标内存的物理地址且平台没有 IOMMU 帮忙重映射时，Linux DMA 子系统自动从低 4 GB 物理内存中预留的一块中转缓冲（Bounce Buffer）。

一旦驱动把掩码设为 32 位，对落在 4 GB 以上物理页发起 `dma_map_single()` 时，内核会自动触发 SWIOTLB：发送前先用 CPU 把数据拷贝进低 4 GB 的中转池，再把中转池地址交给设备；接收后再拷贝回原缓冲区。它保住了正确性，但每次传输都多出一次 CPU 内存拷贝，高吞吐下性能会腰斩。<br>
因此所有现代 PCIe 设备（包括本例 Gen4 NVMe）都应优先申报 64 位 DMA 掩码。

---

## <span class="blue"> DMA 与缓存一致性：从 64 B Cache Line 推导出整套 API

绝大多数嵌入式 PCIe 驱动 bug 都出在 DMA 数据偶发错乱上。<br>
要做到永远不写错，不要背 API 口诀，而是从硬件里最基本的存储单元 **64 字节 Cache Line** 推演一遍。

### 物理根因：CPU 的写回缓存与非一致 DMA

现代 CPU（无论是 x86 还是 ARM64）访问 DRAM 一次需要约 60～100 ns，而访问 L1 Cache 只需约 1 ns（相差近两个数量级）。为了填平速度鸿沟，普通内存默认开启 **Write-Back（写回）** 缓存策略，以 **64 字节（Cache Line）** 为最小搬运单位：

- CPU 修改 4 KB 缓冲区里的数据时，新值先写进 L1/L2 Cache，对应 Cache Line 被硬件标上 **Dirty（脏）** 位，**并不会立刻写回 DRAM**；
- 与此同时，PCIe Endpoint（本例 NVMe `0000:62:00.0`）的 DMA 引擎绕过 CPU，直接通过总线访问 DRAM 物理内存。

> 缓存一致性（Cache Coherence）：<br>
> 多主设备（CPU 核与 DMA 引擎）观察同一块物理内存时，都能读到最新写入值的硬件或软件保证机制。
<!-- -->
> 硬件监听（Hardware Snooping）：x86 架构及部分带 CCI/CMN 一致性互连的高端 ARM 服务器提供的总线硬件电路。当 PCIe DMA 读写 DRAM 时，互连总线自动探测 CPU Cache，若命中 Dirty 行则强制先吐出最新数据，软件无需手动刷 Cache。

在绝大多数嵌入式 ARM64 SoC（如常见的工控与边缘计算芯片）上，为了节省芯片面积与功耗，PCIe 控制器接入的是**非一致总线端口**，没有硬件监听。<br>
于是就会出现双向撕裂：

- **发送撕裂**：CPU 刚把 4 KB 数据写进 Cache（Dirty），尚未回写 DRAM，就敲门铃让 NVMe 来读。NVMe 从 DRAM 读走的仍是旧数据。
- **接收撕裂**：NVMe 把新读到的 4 KB 数据通过 DMA 写进了 DRAM，随后发 MSI-X 唤醒 CPU。如果 CPU Cache 里恰好留着这块地址的旧副本（Clean），CPU 读操作直接命中 Cache，压根没去 DRAM 取新数据。

这就是“同一份驱动代码在 x86 PC 上跑得稳如泰山，一交叉编译搬到 ARM64 开发板就偶发数据错乱”的物理根源。<br>
因为依赖 Cache 替换时机，这种故障与系统负载强相关，几乎无法稳定复现。


??? details "🔴 严禁在未按 64 B Cache Line 对齐的栈变量或结构体局部字段上直接做流式 DMA。"

    假如 `struct demo_dev` 里的 32 B DMA 缓冲区与相邻的 `int status` 落在同一条 64 B Cache Line 上（False Sharing，伪共享），接收完成后内核执行 Cache Invalidate（作废整条 64 B 行）时，会把 CPU 刚改写的 `status` 一起抹掉。流式 DMA 缓冲区必须来自独立分配的页、`kmalloc()`（内核保证按 `ARCH_DMA_MINALIGN` 对齐）或显式用 `____cacheline_aligned` 隔离。

### 性能账本：为什么必须混用 Coherent 与 Streaming

面对非一致总线，硬件给了两条路，把它们的延迟账算清楚，选型自然唯一：

| 维度 | 一致性 DMA（Coherent） | 流式 DMA（Streaming） |
|---|---|---|
| 底层做法 | 分配页表标记为 `Normal-Non-Cacheable` 的内存，CPU 每次读写都绕过 Cache 直通 DRAM | 使用普通开启 Write-Back Cache 的内存，仅在移交所有权前后执行一次 Cache 维护指令 |
| 访问代价账本 | CPU 每读写 1 次 8 B 字段都付出 ~80 ns DRAM 延迟，不享 Cache 加速，但无需刷 Cache | CPU 准备 4 KB 数据全速走 L1 Cache（~1 ns/次），仅在传输边界做 64 次 Cache Line 刷回/作废 |
| 适用对象 | **小而频繁、双方随时交替读写**的控制面结构（如本例 64 B 描述符、NVMe 提交/完成队列） | **大块、单向、成批搬运**的数据面载荷（如本例 4 KB 块数据、网卡 skb 报文） |
| 核心 API（`include/linux/dma-mapping.h`） | `dma_alloc_coherent()` / `dma_free_coherent()` | `dma_map_single()` / `dma_unmap_single()` / `dma_sync_single_for_*()` |

账本结论一目了然：对 64 B 描述符环，CPU 填完描述符刚写门铃，设备立刻来读，设备写完完成项立刻发中断，双方毫秒级高频交互，若用流式 DMA 反复刷/作废 Cache 得不偿失，且软件难以划分所有权窗口，因此必须用 **Coherent**（对照真实 NVMe 驱动 [`nvme_alloc_queue()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_alloc_queue()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1510-1535"}，SQ 与 CQ 队列均由 `dma_alloc_coherent()` 分配）。

反之，对 4 KB～数 MB 的数据载荷，CPU 往往在协议栈或文件系统里已多次读写，若用非缓存内存会导致 CPU 吞吐暴跌，因此必须用 **Streaming**。真实高性能驱动几乎无一例外都是**控制面 Coherent + 数据面 Streaming** 混用。

### 双向完整动作序列：Clean、Invalidate 与所有权边界

流式 DMA 的本质是**严格的所有权移交协议**：任一时刻，这块 4 KB 缓冲区要么归 CPU（允许读写），要么借给设备（CPU 严禁碰它，严禁 `kfree()`）。

> 下面的三栏图把非一致 ARM64 平台上 `DMA_TO_DEVICE`（发送）与 `DMA_FROM_DEVICE`（接收）的完整 Cache 维护动作，以及漏做同步时的错误分支放在同一画面中对比：

![非一致 ARM64 平台下 CPU Cache、DRAM 与 NVMe DMA 引擎在双向传输中的同步路径与故障对比](svg/10.3-pcie-dma-cache-coherence.svg)

对照上图，将发送与接收两套动作落成代码：

1. **发送路径（`DMA_TO_DEVICE`：CPU → NVMe）**
   - CPU 在普通内存 `buf` 写好 4 KB 数据（此时新数据停在 CPU Cache，标为 Dirty）；
   - 调用 `dma_map_single(&pdev->dev, buf, 4096, DMA_TO_DEVICE)`：在非一致平台上执行 **Cache Clean**（把 Dirty 行刷回 DRAM），返回设备可用的 `dma_addr_t`，同时将缓冲区所有权交给设备；
   - 驱动把 `dma_addr` 和 `4096` 填入 64 B Coherent 描述符，执行 `dma_wmb()` 确保描述符写入对设备可见，再 `writel()` 敲门铃；
   - 设备 DMA 读完并发 MSI-X 中断；
   - 驱动调用 `dma_unmap_single(&pdev->dev, dma, 4096, DMA_TO_DEVICE)` 归还所有权并释放映射。

2. **接收路径（`DMA_FROM_DEVICE`：NVMe → CPU）**
   - 调用 `dma_map_single(&pdev->dev, buf, 4096, DMA_FROM_DEVICE)`：提前作废/清理该区间 Cache 行，防止后续 Cache 意外驱逐脏行覆盖设备刚写入 DRAM 的新数据，并交出所有权；
   - 写描述符与门铃，等待 NVMe DMA 将 4 KB 新数据写入 DRAM 并触发 MSI-X；
   - 驱动在 CPU 读取 `buf` **之前**，必须调用 `dma_unmap_single(..., DMA_FROM_DEVICE)`（如果缓冲区还要复用不立即解映射，则调用 `dma_sync_single_for_cpu(&pdev->dev, dma, 4096, DMA_FROM_DEVICE)`）：在非一致平台上执行 **Cache Invalidate**，作废 CPU 可能因推测预取（Speculative Prefetch）拉进 Cache 的旧行，迫使 CPU 下一次读穿透到 DRAM 拿到新数据。

```c
/* 节选：接收路径（DMA_FROM_DEVICE）与复用缓冲区的同步骨架（基于 Linux v6.6 DMA API） */
dma_addr_t dma = dma_map_single(&pdev->dev, rx_buf, 4096, DMA_FROM_DEVICE);
if (dma_mapping_error(&pdev->dev, dma))
    return -ENOMEM;

/* 填 Coherent 描述符并敲门铃启动设备写入 DRAM */
ddev->desc_cpu->dma_addr = cpu_to_le64(dma);
ddev->desc_cpu->len      = cpu_to_le32(4096);
dma_wmb();                              /* 保证描述符写入先于门铃到达设备 */
writel(1, ddev->bar0 + REG_DOORBELL);

wait_for_completion(&ddev->rx_done);    /* 等待 MSI-X 中断唤醒 */

/* 若缓冲区需循环复用：先收回 CPU 所有权（执行 Cache Invalidate），读完再交回设备 */
dma_sync_single_for_cpu(&pdev->dev, dma, 4096, DMA_FROM_DEVICE);
process_rx_data(rx_buf, 4096);          /* 此时 CPU 穿透读到 DRAM 最新 4 KB */
dma_sync_single_for_device(&pdev->dev, dma, 4096, DMA_FROM_DEVICE);

/* 彻底结束不再复用时解除映射 */
dma_unmap_single(&pdev->dev, dma, 4096, DMA_FROM_DEVICE);
```

> 💡 方向参数 `DMA_TO_DEVICE` 与 `DMA_FROM_DEVICE` 直接决定内核发射哪条底层 Cache 维护指令。<br>
> 如果把接收路径误写成 `DMA_TO_DEVICE`，`dma_unmap_single()` 阶段不会执行 Cache Invalidate，CPU 就会静默读到旧副本；若把发送路径误写成 `DMA_FROM_DEVICE`，`dma_map_single()` 可能直接作废 Dirty 行而不刷回 DRAM，把 CPU 刚拼好的数据彻底丢弃。

### 交互沙盘：步进观察 Cache Line、DRAM 与设备视角

单靠静态文字容易在“什么时候 Dirty、什么时候 Invalidate、漏做哪一步会怎样”上混淆。

> 下面的单文件交互沙盘固定以本例 `0000:62:00.0`（64 B Coherent 描述符 + 4 KB Streaming 缓冲）为对象，可以切换 5 种正常与故障预设，逐步观察 CPU Cache 状态、DRAM 内容、所有权标签与 NVMe 硬件行为的联动变化：

<div class="interactive-demo">
  <iframe src="../html/10.3-pcie-dma-cache-sandbox.html" title="PCIe DMA 缓存一致性与 BusMaster 步进交互沙盘" loading="lazy" style="width:100%;height:720px;border:0;border-radius:8px;"></iframe>
</div>

推演完 5 个预设可以收束出三条硬纪律：只要 `Command.BusMaster=0`，哪怕 Cache 同步再完美，DMA TLP 也会在设备出口被直接拦截；发送成败取决于移交前是否 Clean；接收成败取决于回收时是否 Invalidate。

### Scatter-Gather（分散-收集）与 IOMMU 影响

现实中的大块 I/O（如文件系统一次读写 64 KB、网络协议栈的非线性 `sk_buff`）在物理内存里往往分散在多个不连续的 4 KB 页框里。如果先用 CPU 把它们拷贝到一块连续大内存再 DMA，带宽会被拷贝吃掉一半。

> Scatter-Gather（分散-收集，SG）：由软件把多段物理不连续的缓冲地址与长度组织成列表（`struct scatterlist`），一次性交给支持 SG 链表的设备 DMA 引擎，由硬件按表逐段直接搬运，实现零拷贝。

内核用 `dma_map_sg()`（或在 v6.6 现代块驱动里用封装后的 `dma_map_sgtable()`，见真实 NVMe 驱动 [`nvme_map_data()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_map_data()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="790-810"}）批量映射整张表并统一执行 Cache 维护。<br>
写裸 `dma_map_sg()` 时必须盯紧一个高频陷阱：**返回值 `mapped_nents` 与原始段数 `orig_nents` 可能不等**：

```c
/* 节选：Scatter-Gather 映射与解除映射（重点区分 orig_nents 与 mapped_nents） */
int orig_nents = 4;
int mapped_nents = dma_map_sg(&pdev->dev, sg, orig_nents, DMA_TO_DEVICE);
if (!mapped_nents)
    return -ENOMEM;

/* 填硬件 SG 链表时，按映射后合并的段数 mapped_nents 遍历 */
for_each_sg(sg, sgent, mapped_nents, i) {
    fill_hw_sg_entry(ddev, i, sg_dma_address(sgent), sg_dma_len(sgent));
}

/* ...启动 DMA 并等待完成... */

/* 解除映射时，必须传原始段数 orig_nents，不能传 mapped_nents！ */
dma_unmap_sg(&pdev->dev, sg, orig_nents, DMA_TO_DEVICE);
```

为什么 `mapped_nents` 会小于 `orig_nents`？<BR>
因为当平台启用了 **IOMMU**（如 ARM SMMU 或 Intel VT-d）时，`dma_map_*` 返回的不再是真实物理地址，而是 **IOVA（I/O Virtual Address，I/O 虚拟地址）**。

IOMMU 可以把 4 个物理上东一块西一块的 4 KB 页，在 IOVA 空间里拼成 1 段连续的 16 KB（此时 `mapped_nents = 1`），减少设备读取 SG 表的次数；而解除映射时内核需要还原原始 `scatterlist` 数组里的全部 4 项，所以 `dma_unmap_sg()` 必须传入 `orig_nents`。

---

## <span class="blue"> MSI-X 代码落地：从驱动调用到一条 Posted Memory Write

在 10.2 中我们已经算过一笔容量账：MSI-X 最多支持 2048 个向量，每项 16 字节共 32 KB，4 KB 的 PCIe 配置空间装不下，因此向量表必须放进 BAR 内存窗口里（本例位于 `BAR0+0x2000`）。到这里，把它和驱动里的两行代码接上：

1. **驱动调用 `pci_alloc_irq_vectors(pdev, 1, 4, PCI_IRQ_MSIX | PCI_IRQ_MSI | PCI_IRQ_LEGACY)`**（位于 `drivers/pci/msi/api.c`）：<br>
   内核先读取配置空间 `[50] MSI-X` Capability 确认设备支持 4 个向量且表位于 `BAR0+0x2000`，向 ARM64 GIC ITS（或 x86 APIC）申请 4 个互不冲突的 Linux IRQ 号，随后由内核把每个向量对应的**中断控制器门铃物理地址（Message Address）**和**向量编号（Message Data）**直接写入 `BAR0+0x2000` 的表项中，最后置位 MSI-X Enable。
2. **设备触发中断的物理本质**：<br>
   当 NVMe 完成一次 4 KB DMA 写入后，它并不是去拉低某根实体中断引脚，而是查阅 `BAR0+0x2000` 里的第 `i` 项，向那个 Message Address 发出一条 **4 字节 Posted Memory Write TLP**（载荷为 Message Data）。<br>
   因为 PCIe 事务排序保证同一虚拟通道上的 Posted Write 严格保序，这条中断 TLP 到达中断控制器时，它前面发出的 4 KB DMA 写数据 TLP 必然已经落入主存，从物理机制上彻底消除了传统边带 INTx“中断先到、DMA 数据还在路上”的竞态。

三种中断模式在驱动代码面的核心差异如下：

| 模式 | 硬件触发机制 | `pci_alloc_irq_vectors()` 标志 | 中断处理函数（ISR）写法 | 适用场景 |
|---|---|---|---|---|
| **INTx** | 虚拟边带消息，多设备共享 IRQ | `PCI_IRQ_LEGACY` | 注册须带 `IRQF_SHARED`，进入 ISR 必须先读设备状态寄存器判源 | 仅作兼容兜底 |
| **MSI** | 写特定地址的 Posted TLP，最多 32 个连续向量 | `PCI_IRQ_MSI` | 向量独占，无需共享判源 | 单/少队列设备（如 AX210） |
| **MSI-X** | 写 BAR 表指定地址的 Posted TLP，最多 2048 个独立向量 | `PCI_IRQ_MSIX` | 向量独占，支持按队列绑定不同 CPU 核 | 多队列高速设备（如 NVMe、万兆网卡） |

取第 `i` 个向量的 Linux 中断号，必须使用 `pci_irq_vector(pdev, i)`（例如真实 NVMe 驱动 [`pci.c:1111-1113`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · pci_irq_vector()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="1111-1113"}），**严禁沿用旧时代 `pdev->irq + i` 的推算写法**：MSI-X 的每个向量由中断子系统独立分配，Linux IRQ 号完全不保证连续。

对 NVMe 这类多队列设备，真正的性能释放来自“一队列一向量一核”：驱动在 `probe()` 中改用 `pci_alloc_irq_vectors_affinity()`（见 [`nvme_setup_irqs()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_setup_irqs()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="2210-2244"}）或手动调用 `irq_set_affinity()`，把队列 `q` 的中断向量直接绑定到提交 I/O 的同一个 CPU 核，消除跨核自旋锁争抢与 Cache 弹跳。

---

## <span class="blue"> 卸载清理、异常移除与 PCIe 错误恢复

按本节组热插拔分层设计，物理信号归 10.1、重新枚举归 10.2，而**设备突然掉线或总线报错时驱动怎样不把内核拖死**，归本节负责。

### 意外热拔出：`0xFFFFFFFF` 判据与 `pci_device_is_present()`

如果一块运行中的 NVMe SSD 被意外拔出，物理链路瞬间断开，但驱动代码还没收到 `remove()` 通知，此时 CPU 执行 `readl(ddev->bar0 + REG_STATUS)` 会收到什么？Root Complex 在 Completion Timeout 或收到 Unsupported Request 后，会向 CPU 合成返回全 1 的 **`0xFFFFFFFF`**。

> 🔴 绝对不要在中断处理函数或轮询循环里写出 `while (readl(bar0 + REG_STATUS) & BUSY_BIT)` 这样的死等代码。设备意外拔出后，读回的 `0xFFFFFFFF` 每一位都是 `1`，`BUSY_BIT` 永远为真，CPU 核会立刻被软死锁（Soft Lockup）锁死。

正确做法有两层防线：

1. 在关键寄存器读取路径上显式判断返回值是否等于 `0xFFFFFFFF`（或加超时退出）；
2. 在进入卸载或超时恢复流程时，调用 [`pci_device_is_present(pdev)`](code/B-D.10.3/kernel-v6.6/include/linux/pci.h){: data-code-viewer="true" data-code-title="pci.h · pci_device_is_present()" data-code-path="Linux v6.6 · include/linux/pci.h" data-code-lines="1368-1368"}（内部尝试读设备 Vendor ID 检查是否为 `0xFFFF`）。
   
例如真实 NVMe 驱动在 [`nvme_remove()`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_remove()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3112-3136"} 第 3119 行先调用 `pci_device_is_present(pdev)`：一旦确认设备已经不在物理总线上，立即跳过需要等待硬件回应的正常关机握手，直接把在途 I/O 标为错误并回收内存，避免卸载卡死。

### PCIe 错误恢复回调：`struct pci_error_handlers`

当链路发生不可纠正错误（如严重 AER 报错，详见 10.4）但设备仍插在槽位里时，Linux PCI Core 的错误恢复框架（EEH / AER Recovery）可以通过驱动注册的 [`struct pci_error_handlers`](code/B-D.10.3/kernel-v6.6/include/linux/pci.h){: data-code-viewer="true" data-code-title="pci.h · struct pci_error_handlers" data-code-path="Linux v6.6 · include/linux/pci.h" data-code-lines="837-857"} 回调驱动在线救活，而不必整机重启。

以真实 NVMe 驱动的 [`nvme_err_handler`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_err_handler" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3314-3320"} 为例，完整恢复分三拍：

1. **`.error_detected()`**（[`pci.c:3266-3294`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_error_detected()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3266-3294"}）：PCI Core 冻结该设备的 I/O 通道并通知驱动；驱动暂停提交新请求、标记控制器处于重置态，返回 `PCI_ERS_RESULT_NEED_RESET` 请求总线层对槽位执行热复位。
2. **`.slot_reset()`**（[`pci.c:3296-3305`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_slot_reset()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3296-3305"}）：PCI Core 复位链路并重训回 `L0` 后回调此函数；驱动调用 `pci_restore_state(pdev)` 恢复此前保存的配置空间与 BAR，并调度内部重新初始化。
3. **`.resume()`**（[`pci.c:3307-3312`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_error_resume()" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3307-3312"}）：等待重置工作队列完成，向块层恢复正常 I/O 派发。

驱动只需在 `struct pci_driver` 中挂上 `.err_handler = &nvme_err_handler`（见 [`nvme_driver`](code/B-D.10.1/kernel-v6.6/drivers/nvme/host/pci.c){: data-code-viewer="true" data-code-title="pci.c · nvme_driver" data-code-path="Linux v6.6 · drivers/nvme/host/pci.c" data-code-lines="3490-3504"}）即可接入这套恢复体系。

---

## <span class="blue"> 驱动接管与运行态核验

代码加载进内核后，不能只看 `insmod` 不报错就宣布成功，需要按“设备树地基 → 驱动接管日志 → 中断触发计数 → DMA 掩码账本”四步逐一交叉确认。

### 设备树接缝：ARM64 主控的两个关键属性

在嵌入式 ARM64 平台上，即使设备驱动本身完全正确，若主控设备树节点漏配以下两项，BAR 访问或 MSI-X 依然会静默失败：

```dts
/* 节选：ARM64 PCIe 主控设备树节点关键接缝属性（示意） */
&pcie {
    clocks = <&pcie_refclk>;                   /* 100 MHz 参考时钟 */
    reset-gpios = <&gpio4 12 GPIO_ACTIVE_LOW>; /* PERST# 硬件复位脚 */
    msi-parent = <&its>;                       /* 指向 GIC ITS，缺失则 MSI/MSI-X 申请失败 */
    ranges = <0x82000000 0x0 0xf4000000        /* PCI 域内存基址 */
              0x0        0xf4000000            /* CPU 物理内存基址（此处 1:1 映射） */
              0x0        0x00100000>;          /* 1 MB 窗口长度 */
    status = "okay";
};
```

`ranges` 定义了 PCI 总线域地址到 CPU 物理地址的转换（与 10.2 的 ATU 窗口衔接），配错会导致 `lspci` 能看到设备但 BAR 寄存器读写全错；

`msi-parent` 告诉内核把 MSI/MSI-X 的 Message Address 指向哪一个中断控制器（ARM64 上通常是 GICv3 ITS），漏配则 `pci_alloc_irq_vectors()` 无法分配 MSI-X，被迫退回 INTx 或直接返回负数错误。

### 四步只读核验（命令、预期输出与解读）

第一步，查看内核启动与驱动绑定日志，确认 `0000:62:00.0` 已走完枚举并进入驱动接管：

```bash
dmesg | grep -E "0000:62:00\.0|nvme"
```

```text
[    2.351] pci 0000:62:00.0: [1234:5678] type 0x00 class 0x010802
[    2.352] pci 0000:62:00.0: reg 0x10: [mem 0xf4000000-0xf4003fff 64bit]
[    2.410] nvme nvme0: pci function 0000:62:00.0
[    2.428] nvme nvme0: 4/0/0 default/read/poll queues
```

前两行由 PCI Core 枚举阶段打印，确认身份 `[1234:5678]` 与 BAR0 16 KB 分配完成；后两行由 `nvme_probe()` 打印，说明 `probe()` 已成功完成 BAR 映射、DMA 掩码设置与 4 个队列初始化。

第二步，核对 `Control` 标志与 MSI-X 使能状态，确认硬件寄存器已按 `probe()` 意图置位：

```bash
lspci -D -s 0000:62:00.0 -vv | grep -E "Control:|MSI-X:|Kernel driver"
```

```text
        Control: I/O- Mem+ BusMaster+ SpecCycle- MemWINV- VGASnoop- ParErr- Stepping- SERR- FastB2B- DisINTx+
        Capabilities: [50] MSI-X: Enable+ Count=4 Masked-
        Kernel driver in use: nvme
```

`Mem+` 与 `BusMaster+` 同时亮起，说明 `pcim_enable_device()` 和 `pci_set_master()` 已真实写进硬件 `0x04 Command` 寄存器；`DisINTx+` 与 `MSI-X: Enable+ Count=4` 说明驱动已切入 MSI-X 4 向量模式并屏蔽了传统 INTx。<br>
注意这只是“驱动配置已生效”的证据，尚不能证明已有实际 DMA 数据搬运成功。

第三步，检查内核 sysfs 里的 DMA 掩码账本（由 [`drivers/pci/pci-sysfs.c:367-374`](code/B-D.10.3/kernel-v6.6/drivers/pci/pci-sysfs.c){: data-code-viewer="true" data-code-title="pci-sysfs.c · dma_mask_bits_show()" data-code-path="Linux v6.6 · drivers/pci/pci-sysfs.c" data-code-lines="367-374"} 的 `dma_mask_bits_show()` 通过 `fls64(pdev->dma_mask)` 输出）：

```bash
cat /sys/bus/pci/devices/0000:62:00.0/dma_mask_bits
```

```text
64
```

输出 `64` 说明 `dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(64))` 成功生效，在 8 GB 以上内存的板卡上不会退化到 32 位 SWIOTLB 拷贝路径。若输出为 `32`，则需检查驱动掩码调用或主控总线 DMA 限制。

第四步，在发起实际 I/O 后查看 `/proc/interrupts`，确认 4 个 MSI-X 向量是否真实触发且分散在多核上：

```bash
cat /proc/interrupts | grep nvme0
```

```text
 68:      128        0        0        0   ITS-MSI 6422528 Edge      nvme0q0
 69:        0     4096        0        0   ITS-MSI 6422529 Edge      nvme0q1
 70:        0        0     3982        0   ITS-MSI 6422530 Edge      nvme0q2
 71:        0        0        0     4110   ITS-MSI 6422531 Edge      nvme0q3
```

左侧 `68～71` 是 Linux IRQ 号，`ITS-MSI` 印证中断走的是 ARM64 GIC ITS 的 MSI-X 通道，右侧 `nvme0q0～q3` 计数随 I/O 持续增长且分别落在 CPU0～CPU3 上，这才构成“驱动接管 + DMA 传输 + MSI-X 唤醒”全链路跑通的闭环证据。

### 对照实例：NVMe（多队列高速）与 AX210（单向量低速）

把主实例 NVMe 与常见的 Intel AX210 Wi-Fi 模组（`0x8086:0x2725`，`iwlwifi` 驱动）放在一起对照，可以直观看出同一套 PCIe 驱动框架在不同设备上的资源选型差异：

| 对比维度 | NVMe SSD（主实例 `0000:62:00.0`） | Intel AX210 Wi-Fi（对照实例） |
|---|---|---|
| 链路规格 | PCIe 4.0 x4（带宽紧张，降速即掉吞吐） | PCIe 3.0 x1（空口约 2.4 Gbps，PCIe 带宽富余） |
| 驱动匹配方式 | Class 通配 `PCI_DEVICE_CLASS(0x010802, 0xffffff)` | 精确 ID 表 `PCI_DEVICE(0x8086, 0x2725)` |
| Coherent 内存 | Admin / I/O 提交与完成队列（高频小结构） | TX/RX 描述符环 |
| Streaming 内存 | 块 I/O 多页缓冲（`dma_map_sgtable()`） | 网络 `sk_buff` 报文缓冲（`dma_map_single()` / SG） |
| 中断形态 | MSI-X 多向量 + 队列绑核（消除跨核争抢） | 单向量 MSI 或少量 MSI-X（吞吐瓶颈在无线空口） |

---

## <span class="blue"> 本节总结

写好 PCIe 驱动的核心不是背熟 API 名称，而是守住两条硬件铁律：

1. 其一，`probe()` 里的每一步都在解锁上一层硬件前提（开解码、占 BAR、开 BusMaster、设掩码、填 MSI-X、启硬件），卸载时必须严格逆序先停硬件再释放资源；
2. 其二，在无硬件监听的嵌入式 ARM64 平台上，64 B Cache Line 决定了驱动必须“控制面 Coherent + 数据面 Streaming”混用，并严格按传输方向执行 Clean 与 Invalidate。

只要把 `BusMaster+`、所有权边界和中断计数三件证据攥在手里，绝大多数 PCIe 驱动故障都能在源码与 `/proc/interrupts` 之间直接定位。

### 速查表

| 关注点 | 核心机制与工程落点 |
|---|---|
| 接管边界 | `lspci` 不可见查 PHY/时钟/主控驱动；可见但不动查本节 `probe()` 与 DMA |
| `probe()` 顺序 | `pcim_enable_device` → `pcim_iomap_regions` → `pci_set_master` → `dma_set_mask_and_coherent` → `pci_alloc_irq_vectors` → 分配描述符 → 启硬件 |
| MMIO 刷出 | `writel()` 是 Posted Write；停硬件后必须紧跟 `readl()` 冲刷路径 |
| `devm` 混用红线 | 禁止 `devm_request_irq()` 与 `remove()` 手动释放数据结构混用，防中断 UAF |
| DMA 混用原则 | 描述符环用 `dma_alloc_coherent()`；大块数据用 `dma_map_single()` / `dma_map_sg()` |
| Cache 同步方向 | `DMA_TO_DEVICE` 移交前 Clean；`DMA_FROM_DEVICE` 回收时 Invalidate；SG 解映射传 `orig_nents` |
| MSI-X 落地 | 写 `BAR0+0x2000` 向量表，触发即 4 B Posted Write；取号用 `pci_irq_vector(pdev, i)` |
| 异常移除与恢复 | 判读回 `0xFFFFFFFF` 与 `pci_device_is_present()`；注册 `struct pci_error_handlers` |

### 本节自查

??? details "Q1：驱动 `probe()` 里漏调 `pci_set_master()`，运行时为什么寄存器读写完全正常，DMA 却毫无动静？"

    `readl()`/`writel()` 访问 BAR0 是由 CPU（Root Complex）发起、发往 Endpoint 的下行事务，只需要 `Command` 寄存器的 `bit 1`（Memory Space Enable）置位即可通过；而 DMA 是由 Endpoint 主动向上游发起的内存读写 TLP，受 `Command` 寄存器的 `bit 2`（Bus Master Enable）门控。漏调 `pci_set_master()` 时该位为 `0`，设备硬件会直接拦截自身发出的所有 DMA 请求，表现为寄存器读写正常但 DMA 静默超时。检查 `lspci -vv` 的 `Control:` 行即可确认 `BusMaster+` 是否点亮。

??? details "Q2：为什么说描述符环不适合用 Streaming DMA，而 4 KB 以上大数据又不该用 Coherent DMA？"

    Coherent 内存关闭了 CPU Cache，CPU 每次读写都要付出约 80 ns 的 DRAM 延迟；描述符环体积小（如 64 B）且 CPU 与设备高频交替读写，无法划分清晰的单向所有权窗口，用 Coherent 免去了反复刷 Cache 的开销和竞争风险。反过来，4 KB～数 MB 的数据缓冲常被内核协议栈或文件系统反复处理，若用 Coherent 会丧失 L1/L2 Cache 加速导致 CPU 吞吐骤降，因此必须用 Streaming DMA 享受平时全速 Cache，只在移交与回收边界做一次批量 Clean 或 Invalidate。

??? details "Q3：在无硬件监听的 ARM64 平台上，接收路径完成 DMA 后漏调 `dma_sync_single_for_cpu(..., DMA_FROM_DEVICE)`（或 `dma_unmap_single`），会发生什么？"

    NVMe DMA 引擎把新的 4 KB 数据写进了 DRAM 物理内存，但并未通知 CPU 的 L1/L2 Cache。如果 CPU Cache 中仍残留该地址对应的旧 Cache Line（Clean 状态，可能来自上一次访问或 CPU 推测预取），CPU 直接读内存时会命中 Cache，读到的仍是过期旧数据而非 DRAM 里的最新载荷。调用 `dma_sync_single_for_cpu(..., DMA_FROM_DEVICE)` 会执行 Cache Invalidate 作废旧行，迫使 CPU 穿透访问 DRAM。

??? details "Q4：为什么 `dma_map_sg()` 返回了 `mapped_nents = 1`，但调用 `dma_unmap_sg()` 时必须传入原始的 `orig_nents = 4`？"

    当系统启用 IOMMU（如 ARM SMMU）时，`dma_map_sg()` 可以把 4 个物理上不连续的 4 KB 页框合并映射为一段连续的 16 KB IOVA，因此返回合并后的段数 `1` 供驱动写入精简的硬件 SG 链表。但解除映射时，DMA 子系统需要遍历并恢复原始 `struct scatterlist` 数组里全部 4 个原始条目对应的页映射与状态，如果传入合并后的 `1`，会导致后 3 段的映射泄漏或解除不完整。

??? details "Q5：调用 `pci_alloc_irq_vectors()` 申请到 4 个 MSI-X 向量后，为什么严禁用 `pdev->irq + 2` 计算第 3 个向量的中断号？"

    MSI-X 的每个向量在中断控制器（如 GIC ITS）和 Linux IRQ 域中都是独立分配的，内核并不保证分配给同一设备的多个 Linux 虚拟中断号在数值上连续。`pdev->irq + i` 只是早期传统 MSI 连续分配时代的遗留写法，在 MSI-X 下极易注册到错误甚至属于其他设备的 IRQ 号。正确做法是始终调用 `pci_irq_vector(pdev, i)` 查询内核为第 `i` 个向量登记的真实 IRQ 号。

??? details "Q6：在 `remove()` 中直接调用 `writel(0, bar0 + REG_CTRL)` 停硬件后，为什么还要紧跟一句看似多余的 `readl(bar0 + REG_CTRL)`？"

    因为 `writel()` 在 PCIe 链路上发出的是 Posted Memory Write TLP，写指令进入片上写缓冲后 CPU 立即返回，此时停机命令可能尚未真正到达设备寄存器；如果下一行紧接着释放中断或 DMA 内存，设备在停机命令抵达前的窗口期内仍可能继续发 DMA 或中断。PCIe 事务排序规定同一路径上的 Non-Posted Read 必须等之前的所有 Posted Write 到达终点后才能返回，因此紧跟一次 `readl()` 可以强制冲刷写路径，确保硬件确实收到停机指令。

继续阅读：[B-D.10.4 PCIe 进阶：Gen4/5/6、信号完整性与 AER](B-D.10.4_PCIe进阶Gen456信号完整性与AER.md)
