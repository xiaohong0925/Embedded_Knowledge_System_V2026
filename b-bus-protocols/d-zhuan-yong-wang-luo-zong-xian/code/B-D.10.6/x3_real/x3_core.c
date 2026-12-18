// SPDX-License-Identifier: GPL-2.0
// x3_core.c — X3 FPGA EP 卡内核控制面骨架（配套 B-D.10.6-A 实战附录）
//
// 范围：版本/探活/错误/温度的 sysfs 控制面。MCDMA 数据面（DMA 描述符环、
// 门铃、MSI-X 16 向量映射）阻塞在 Altera MCDMA IP 寄存器定义，到位后按
// B-D.10.6 的 6 步时间线与四步超时停机链补齐。
//
// 内核适配（CentOS 8 / 5.10.22）：该内核无 pcim_enable_device()/pcim_iomap_regions()
// （5.15 才引入），故使用经典 pci_enable_device()/pci_request_regions()/pci_iomap()
// 并维护严格逆序清理链。ID 表用 PCI_ANY_ID + 设备号占位，避免厂商 ID 入库。

#include <linux/module.h>
#include <linux/pci.h>
#include <linux/io.h>

#define DRV_NAME        "x3_core"
#define X3_DEV_ID       0x7031          /* 设备号（厂商 ID 已脱敏，见 expect_vid 参数） */
#define X3_BAR0         0

/* BAR0 控制面寄存器偏移（手册 v1.1，含义见实战附录 §3） */
#define X3_REG_VERSION     0x00c00000u
#define X3_REG_BUILD       0x00c00004u
#define X3_REG_DATE        0x00c00008u
#define X3_REG_HWVER       0x00c0000cu
#define X3_REG_DDR_PRESENT 0x00c00020u
#define X3_REG_ETH_PRESENT 0x00c00024u
#define X3_REG_INVERT      0x00c20004u  /* 取反探活：写 0x5a5a5a5a 读回取反值 */
#define X3_REG_ERR_STAT    0x00120100u  /* 勘误2：与 hps 交互区地址重叠，结果需复核 */
#define X3_REG_ERR_CLR     0x00120104u
#define X3_REG_TEMP_BASE   0x00130000u

static uint expect_vid;                 /* module 参数：复核厂商 ID，0=跳过 */
module_param(expect_vid, uint, 0444);
MODULE_PARM_DESC(expect_vid, "expected PCI vendor id for probe-time check, 0=skip");

struct x3_card {
	struct pci_dev *pdev;
	void __iomem *bar0;
};

static struct x3_card *dev_to_card(struct device *dev)
{
	return pci_get_drvdata(to_pci_dev(dev));
}

/* ---- sysfs 控制面 ---- */

static ssize_t version_show(struct device *dev, struct device_attribute *attr,
			    char *buf)
{
	struct x3_card *card = dev_to_card(dev);
	u32 ver = readl(card->bar0 + X3_REG_VERSION);
	u32 build = readl(card->bar0 + X3_REG_BUILD);
	u32 date = readl(card->bar0 + X3_REG_DATE);
	u32 hwver = readl(card->bar0 + X3_REG_HWVER);

	return sysfs_emit(buf,
		"version=0x%08x build=0x%08x date=%04x-%02x-%02x hwver=0x%08x dma_mode=0x%x\n",
		ver, build, date >> 16, (date >> 8) & 0xff, date & 0xff,
		hwver, hwver >> 28);
}
static DEVICE_ATTR_RO(version);

static ssize_t alive_show(struct device *dev, struct device_attribute *attr,
			  char *buf)
{
	struct x3_card *card = dev_to_card(dev);

	writel(0x5a5a5a5a, card->bar0 + X3_REG_INVERT);
	return sysfs_emit(buf, "%s\n",
			  readl(card->bar0 + X3_REG_INVERT) == 0xa5a5a5a5u
			  ? "alive" : "fault");
}
static DEVICE_ATTR_RO(alive);

static ssize_t present_show(struct device *dev, struct device_attribute *attr,
			    char *buf)
{
	struct x3_card *card = dev_to_card(dev);

	return sysfs_emit(buf, "ddr=0x%08x eth=0x%08x\n",
		readl(card->bar0 + X3_REG_DDR_PRESENT),
		readl(card->bar0 + X3_REG_ETH_PRESENT));
}
static DEVICE_ATTR_RO(present);

static ssize_t pcie_err_show(struct device *dev, struct device_attribute *attr,
			     char *buf)
{
	struct x3_card *card = dev_to_card(dev);
	u32 st = readl(card->bar0 + X3_REG_ERR_STAT); /* 勘误2：地址待与硬件核实 */

	return sysfs_emit(buf, "stat=0x%08x (cor=%u fatal=%u nonfatal=%u)\n",
		st, st & 1, (st >> 1) & 1, (st >> 2) & 1);
}

static ssize_t pcie_err_store(struct device *dev, struct device_attribute *attr,
			      const char *buf, size_t count)
{
	struct x3_card *card = dev_to_card(dev);

	if (buf[0] == '1') {                      /* W1C/清除风格：写 1 清错误位 */
		writel(1, card->bar0 + X3_REG_ERR_CLR);
		(void)readl(card->bar0 + X3_REG_ERR_STAT); /* 冲刷 Posted Write */
	}
	return count;
}
static DEVICE_ATTR_RW(pcie_err);

static ssize_t temp_show(struct device *dev, struct device_attribute *attr,
			 char *buf)
{
	struct x3_card *card = dev_to_card(dev);
	ssize_t n = 0;
	int i;

	for (i = 0; i < 8; i++) {
		u32 t = readl(card->bar0 + X3_REG_TEMP_BASE + 4 * i);

		n += sysfs_emit_at(buf, n, "ch%d=%u%s", i,
				   (t & 0x10000u) ? (t & 0xffffu) : 0,
				   i == 7 ? "\n" : " ");
	}
	return n;
}
static DEVICE_ATTR_RO(temp);

static struct attribute *x3_attrs[] = {
	&dev_attr_version.attr,
	&dev_attr_alive.attr,
	&dev_attr_present.attr,
	&dev_attr_pcie_err.attr,
	&dev_attr_temp.attr,
	NULL,
};
static const struct attribute_group x3_group = { .attrs = x3_attrs };

/* ---- probe / remove：经典 API + 严格逆序清理（5.10 无 pcim_*） ---- */

static int x3_probe(struct pci_dev *pdev, const struct pci_device_id *id)
{
	struct x3_card *card;
	u32 ver;
	int err;

	/* 厂商 ID 复核（脱敏占位表的补偿检查；expect_vid=0 时跳过） */
	if (expect_vid && pdev->vendor != expect_vid) {
		dev_err(&pdev->dev, "vendor 0x%04x mismatch\n", pdev->vendor);
		return -ENODEV;
	}

	card = devm_kzalloc(&pdev->dev, sizeof(*card), GFP_KERNEL);
	if (!card)
		return -ENOMEM;
	card->pdev = pdev;
	pci_set_drvdata(pdev, card);

	err = pci_enable_device(pdev);          /* 置 Mem+/BusMaster+ */
	if (err)
		return err;

	err = pci_request_regions(pdev, DRV_NAME); /* 独占 BAR0/BAR2 */
	if (err)
		goto err_disable;

	card->bar0 = pci_iomap(pdev, X3_BAR0, 0);
	if (!card->bar0) {
		err = -ENOMEM;
		goto err_regions;
	}

	/* ID 探活分水岭：全 0 / 全 1 直接锁定枚举与地址映射层 */
	ver = readl(card->bar0 + X3_REG_VERSION);
	if (ver == 0xffffffffu || ver == 0) {
		dev_err(&pdev->dev, "bad version 0x%08x (BAR/translation fault)\n", ver);
		err = -ENODEV;
		goto err_iounmap;
	}

	err = device_add_group(&pdev->dev, &x3_group);
	if (err)
		goto err_iounmap;

	dev_info(&pdev->dev, "probed: version=0x%08x (control-plane only)\n", ver);
	return 0;

err_iounmap:
	pci_iounmap(pdev, card->bar0);
err_regions:
	pci_release_regions(pdev);
err_disable:
	pci_disable_device(pdev);
	return err;
}

static void x3_remove(struct pci_dev *pdev)
{
	struct x3_card *card = pci_get_drvdata(pdev);

	device_remove_group(&pdev->dev, &x3_group);
	pci_iounmap(pdev, card->bar0);
	pci_release_regions(pdev);
	pci_disable_device(pdev);

	/* MCDMA 阶段在此扩展（顺序铁律：停硬件→readl 冲刷→free_irq→
	 * pci_free_irq_vectors→pci_clear_master→dma_free_coherent），
	 * 严禁 devm_request_irq 释放时序倒挂，见 B-D.10.6 第二段。 */
}

static const struct pci_device_id x3_ids[] = {
	{ PCI_DEVICE(PCI_ANY_ID, X3_DEV_ID) },  /* 厂商脱敏：any + 设备号 */
	{ 0, }
};
MODULE_DEVICE_TABLE(pci, x3_ids);

static struct pci_driver x3_driver = {
	.name     = DRV_NAME,
	.id_table = x3_ids,
	.probe    = x3_probe,
	.remove   = x3_remove,
};
module_pci_driver(x3_driver);

MODULE_AUTHOR("Embedded Knowledge System");
MODULE_DESCRIPTION("X3 FPGA EP card control-plane skeleton (kernel 5.10 compatible)");
MODULE_LICENSE("GPL");
