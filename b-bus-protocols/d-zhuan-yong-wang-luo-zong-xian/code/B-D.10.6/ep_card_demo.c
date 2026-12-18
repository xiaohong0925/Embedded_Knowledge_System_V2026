// SPDX-License-Identifier: GPL-2.0
/*
 * ep_card_demo.c - FPGA PCIe Endpoint BAR 访问与 DMA 驱动完整教学示例
 *
 * 适用内核：Linux v6.6 PCI / DMA API
 * 说明：寄存器偏移与魔数采用教学约定（对应 B-D.10.6 正文），
 *       重点演示 probe() 失败清理、DMA 超时安全停机与 remove() 逆序回收。
 */

#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/pci.h>
#include <linux/slab.h>

#define DRV_NAME            "ep_card_demo"

/* 教学约定：FPGA EP 卡 PCI ID（实际项目替换为厂商分配值） */
#define EP_VENDOR_ID        0x10ee
#define EP_DEVICE_ID        0x7024

/* 教学约定：BAR0 64 KB 寄存器窗口偏移 */
#define REG_ID              0x00
#define REG_VERSION         0x04
#define REG_CTRL            0x08
#define REG_STATUS          0x0c
#define REG_IRQ_STATUS      0x10
#define REG_IRQ_ENABLE      0x14
#define REG_DESC_LO         0x20
#define REG_DESC_HI         0x24
#define REG_DESC_NUM        0x28

#define CARD_MAGIC          0xcaed0001U
#define CTRL_ENABLE         BIT(0)
#define CTRL_DMA_START      BIT(1)
#define CTRL_DMA_ABORT      BIT(2)
#define ST_DMA_BUSY         BIT(0)
#define ST_DMA_DONE         BIT(1)
#define IRQ_DMA_DONE        BIT(0)

#define EP_RING_ENTRIES     64
#define DESC_FLAG_VALID     BIT(0)
#define DESC_FLAG_H2C       BIT(1) /* Host -> Card */
#define DESC_FLAG_C2H       BIT(2) /* Card -> Host */
#define EP_DMA_TIMEOUT_MS   1000
#define EP_TEST_BUF_SIZE    4096

/* 与 FPGA 约定的 16 字节小端描述符结构 */
struct ep_desc {
	__le32 addr_lo;
	__le32 addr_hi;
	__le32 len;
	__le32 flags;
} __packed;

struct ep_card {
	struct pci_dev *pdev;
	void __iomem *bar0;
	struct ep_desc *ring;       /* Coherent 描述符环虚拟地址 */
	dma_addr_t ring_dma;        /* Coherent 描述符环总线地址 */
	size_t ring_bytes;
	int nvec;
	int irq0;
	struct completion dma_done;
	struct mutex dma_lock;      /* 串行化单通道 DMA 请求 */
};

/* 停掉硬件使能并用 readl() 冲刷 Posted Write，确保指令已送达 EP */
static void ep_hw_quiesce(struct ep_card *card)
{
	writel(0, card->bar0 + REG_IRQ_ENABLE);
	writel(CTRL_DMA_ABORT, card->bar0 + REG_CTRL);
	/* Non-Posted Read 强制刷新前序 Posted Write */
	(void)readl(card->bar0 + REG_STATUS);
}

/* 轮询等待硬件退出 DMA_BUSY，防止在硬件仍访存时提前解除映射 */
static bool ep_wait_dma_idle(struct ep_card *card, unsigned int max_ms)
{
	unsigned int i;

	for (i = 0; i < max_ms; i++) {
		if (!(readl(card->bar0 + REG_STATUS) & ST_DMA_BUSY))
			return true;
		usleep_range(500, 1000);
	}
	return false;
}

static irqreturn_t ep_irq_handler(int irq, void *data)
{
	struct ep_card *card = data;
	u32 pending = readl(card->bar0 + REG_IRQ_STATUS);

	if (!pending)
		return IRQ_NONE;

	/* W1C：仅写回读出的挂起位，避免误清并发产生的新中断位 */
	writel(pending, card->bar0 + REG_IRQ_STATUS);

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

	if (!buf || !len || len > SZ_1M)
		return -EINVAL;

	mutex_lock(&card->dma_lock);

	/* 1. Streaming 映射：DMA_TO_DEVICE 时内部执行 Cache Clean */
	data_dma = dma_map_single(dev, buf, len, dir);
	if (dma_mapping_error(dev, data_dma)) {
		ret = -ENOMEM;
		goto out_unlock;
	}

	/* 2. 填写 Coherent 描述符（统一显式转小端字节序） */
	d->addr_lo = cpu_to_le32(lower_32_bits(data_dma));
	d->addr_hi = cpu_to_le32(upper_32_bits(data_dma));
	d->len     = cpu_to_le32(len);
	d->flags   = cpu_to_le32(flags);

	/* 确保描述符写入对设备可见后再写 MMIO 门铃 */
	dma_wmb();

	/* 3. 重置完成量并配置描述符环基址，最后按门铃 */
	reinit_completion(&card->dma_done);
	writel(lower_32_bits(card->ring_dma), card->bar0 + REG_DESC_LO);
	writel(upper_32_bits(card->ring_dma), card->bar0 + REG_DESC_HI);
	writel(1, card->bar0 + REG_DESC_NUM);
	writel(CTRL_ENABLE | CTRL_DMA_START, card->bar0 + REG_CTRL);

	/* 4. 等待完成中断，严禁忽略超时返回值 */
	rem = wait_for_completion_timeout(&card->dma_done,
					  msecs_to_jiffies(EP_DMA_TIMEOUT_MS));
	if (rem == 0) {
		dev_err(dev, "DMA timeout (dir=%d, len=%zu), aborting hw\n",
			dir, len);
		/* 先发中止并冲刷，再等硬件空闲与同步中断，避免悬空 DMA 踩内存 */
		writel(CTRL_ENABLE | CTRL_DMA_ABORT, card->bar0 + REG_CTRL);
		(void)readl(card->bar0 + REG_STATUS);
		if (!ep_wait_dma_idle(card, 50)) {
			dev_crit(dev, "DMA engine stuck busy; leaking mapping to prevent memory corruption\n");
			ret = -EIO;
			goto out_unlock;
		}
		synchronize_irq(card->irq0);
		ret = -ETIMEDOUT;
	}

	/* 5. 安全解除映射：DMA_FROM_DEVICE 时内部执行 Cache Invalidate */
	dma_unmap_single(dev, data_dma, len, dir);

out_unlock:
	mutex_unlock(&card->dma_lock);
	return ret;
}

/* sysfs 触发入口：echo 1 > /sys/bus/pci/devices/<BDF>/dma_selftest */
static ssize_t dma_selftest_store(struct device *dev,
				  struct device_attribute *attr,
				  const char *buf, size_t count)
{
	struct ep_card *card = dev_get_drvdata(dev);
	void *kbuf;
	int ret;

	kbuf = kzalloc(EP_TEST_BUF_SIZE, GFP_KERNEL);
	if (!kbuf)
		return -ENOMEM;

	memset(kbuf, 0x5a, EP_TEST_BUF_SIZE);
	ret = ep_dma_transfer(card, kbuf, EP_TEST_BUF_SIZE, DMA_TO_DEVICE);
	kfree(kbuf);

	return ret ? ret : count;
}
static DEVICE_ATTR_WO(dma_selftest);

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

	/* 1. 托管使能设备与 BAR0 映射（失败或 remove 时由 devres 自动回收） */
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

	/* 3. 授予 DMA 主控资格并声明 64/32 位寻址掩码 */
	pci_set_master(pdev);
	err = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(64));
	if (err) {
		err = dma_set_mask_and_coherent(&pdev->dev, DMA_BIT_MASK(32));
		if (err) {
			dev_err(&pdev->dev, "no usable DMA mask\n");
			return err;
		}
	}

	/* 4. 分配 Coherent 描述符环（注意：pcim 不托管 dma_alloc_coherent） */
	card->ring_bytes = EP_RING_ENTRIES * sizeof(struct ep_desc);
	card->ring = dma_alloc_coherent(&pdev->dev, card->ring_bytes,
					&card->ring_dma, GFP_KERNEL);
	if (!card->ring)
		return -ENOMEM;

	/* 5. 申请 MSI-X 向量（在 pcim 托管下可随 devres 释放），回退 MSI/INTx */
	card->nvec = pci_alloc_irq_vectors(pdev, 2, 2, PCI_IRQ_MSIX);
	if (card->nvec < 0)
		card->nvec = pci_alloc_irq_vectors(pdev, 1, 1,
						   PCI_IRQ_MSI | PCI_IRQ_LEGACY);
	if (card->nvec < 0) {
		err = card->nvec;
		goto err_free_ring;
	}

	/*
	 * 6. 使用非托管 request_irq()：确保 remove() 中显式停硬件后立刻 free_irq()，
	 *    避免 devm_request_irq() 延后释放与手动 dma_free_coherent() 产生 UAF。
	 */
	card->irq0 = pci_irq_vector(pdev, 0);
	err = request_irq(card->irq0, ep_irq_handler, 0, DRV_NAME, card);
	if (err)
		goto err_free_vectors;

	/* 7. 打开硬件中断与全局使能，注册 sysfs 触发文件 */
	writel(IRQ_DMA_DONE, card->bar0 + REG_IRQ_ENABLE);
	writel(CTRL_ENABLE, card->bar0 + REG_CTRL);

	err = device_create_file(&pdev->dev, &dev_attr_dma_selftest);
	if (err)
		goto err_stop_hw;

	dev_info(&pdev->dev, "probed: id=0x%08x ver=0x%08x nvec=%d\n",
		 magic, readl(card->bar0 + REG_VERSION), card->nvec);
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

static void ep_remove(struct pci_dev *pdev)
{
	struct ep_card *card = pci_get_drvdata(pdev);

	/* 严格逆序：先摘用户入口 → 停硬件并冲刷 → 摘中断 → 释向量与描述符环 */
	device_remove_file(&pdev->dev, &dev_attr_dma_selftest);
	ep_hw_quiesce(card);
	ep_wait_dma_idle(card, 50);
	free_irq(card->irq0, card);
	pci_free_irq_vectors(pdev);
	pci_clear_master(pdev);
	dma_free_coherent(&pdev->dev, card->ring_bytes,
			  card->ring, card->ring_dma);
	/* BAR0 映射与 pci_disable_device() 由 pcim devres 随后自动收回 */
}

static const struct pci_device_id ep_id_table[] = {
	{ PCI_DEVICE(EP_VENDOR_ID, EP_DEVICE_ID) },
	{ 0, }
};
MODULE_DEVICE_TABLE(pci, ep_id_table);

static struct pci_driver ep_pci_driver = {
	.name     = DRV_NAME,
	.id_table = ep_id_table,
	.probe    = ep_probe,
	.remove   = ep_remove,
};
module_pci_driver(ep_pci_driver);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Embedded Knowledge System V2026");
MODULE_DESCRIPTION("Teaching PCIe EP BAR and DMA driver demo");
