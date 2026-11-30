# B-D.10.2 定点核验与图解取舍

> 本记录只服务 B-D.10.2 当前整篇重写，不构成其他页面的教学质量结论。正文中的 NVMe ID、BDF、BAR 和工具输出均为明确标注的教学构造；项目实机记录只用于多 Domain 选择对照。

## 1. 事实核验来源

| 结论 | 定点来源与实际读取内容 | 证据边界 |
|---|---|---|
| 配置空间 256／4096 字节、标准 Header、Command／Status、Class、Header Type、BAR、Type 1 总线号和窗口偏移 | Linux v6.6 `include/uapi/linux/pci_regs.h`：`PCI_CFG_SPACE_*`、`PCI_*`、`PCI_BASE_ADDRESS_*`、`PCI_PRIMARY_BUS` 等定义，经原始文件读取 | 用于通用字段与 Linux 宏，不把厂商 IP 的额外布局当成通用规范 |
| 全 1 读取不是可靠根因判决 | 本地既有 Linux v6.6 `include_linux_pci.h:159-165`：无响应通常返回 `~0`，成功读取也可能得到 `~0`，需要额外信息 | 不支持共享并行总线上拉电阻解释，也不把 `0xFFFF` 写成唯一故障原因 |
| Type 1→Type 0 的转换条件与更深总线的 Type 1 转发 | AMD PG194 v3.0 “Enhanced Configuration Access Memory Map”；TI PCI2250 SCPS051（1999-12）第 3.3 节：目标等于 Secondary 时转换，大于 Secondary 且不超过 Subordinate 时按 Type 1 转发 | AMD 资料描述其 ECAM／Root Port 实现；TI 资料是 conventional PCI 桥的一手机制说明，二者共同支撑当前规则，不冒充完整 PCIe Base Specification 页码 |
| Linux 扫描、递归和固件已配置桥的两阶段处理 | Linux v6.6 `drivers/pci/probe.c`：`pci_scan_bridge_extend()`、`pci_scan_child_bus_extend()`、`pci_scan_device()`、`pci_setup_device()` 等 | 正文给出核心路径，不宣称所有主控调用入口完全相同；固件保留和重新配置均可能存在 |
| BAR 探测的保存、写全 1、读回、恢复及 Command 处理 | Linux v6.6 `drivers/pci/probe.c` 的 `__pci_read_base()` 原文 | 正文代码明确标为该函数节选；不把读者手动 `setpci` 写 BAR 当成日常实验 |
| BAR 资源写回与地址转换 | Linux v6.6 `drivers/pci/setup-res.c` 的 `pci_std_update_resource()`、`pci_enable_resources()`；`probe.c` 的 `pcibios_bus_to_resource()` 调用与注释 | 区分 PCI 域地址、CPU 资源地址和映射后的虚拟地址；失败分支覆盖未分配／未认领资源 |
| Prefetchable 语义 | AMD PG213 v1.3 “PF BARs Tab”：读取无副作用、适用时允许写合并；Linux v6.6 `include/linux/ioport.h` 的 `IORESOURCE_PREFETCH` 注释 | 不把 Prefetchable 写成单纯性能开关 |
| MSI／MSI-X 数量、Table Size＝N-1、BIR／Offset 和 16 字节表项 | Linux v6.6 `pci_regs.h` 的 `PCI_MSI_*`、`PCI_MSIX_*`；AMD PG346 v1.0 MSI-X 配置说明 | 只讲配置面，不据此宣称驱动已分配或中断已触发 |
| sysfs `resource` 的字段和来源 | Linux v6.6 `Documentation/PCI/sysfs-pci.rst`；`drivers/pci/pci-sysfs.c` 的 `resource_show()`；`include/linux/ioport.h` 的标志值 | 正文 flags `0x140204` 是教学模型中的可复算组合，不是所有设备的固定值 |
| `lspci` 的选择器、ID 数据库、操作系统字段和输出来源 | pciutils v3.10.0 `lspci.c`、`ls-caps.c`；pciutils 3.15.0 `lspci(8)` 手册 | 不把厂商名称、驱动名、NUMA／IOMMU 信息写成配置空间字符串；工具输出不是协议抓包 |
| `setpci` 的 `-s`、`.b/.w/.l`、十六进制和小端解释 | pciutils 3.15.0 `setpci(8)` 手册 | 正文命令均为只读，教学输出没有目标运行背书 |

Linux v6.6 原始文件已保存在 `help-docs/kernel-src-v6.6/`，本轮复核了实际文件和行号。例如 `drivers_pci_probe.c:197-200` 是 BAR 保存／写全 1／读回／恢复，`:238-250` 处理 64 位高 DWORD 与 Command 恢复，`:2424-2447` 读取 ID 并创建 `pci_dev`，`:2891-3019` 扫描总线并分两阶段处理桥，`:3164-3202` 从主桥进入扫描。`drivers_pci_setup-res.c:25-125` 和 `:478-520` 分别覆盖资源写回与使能失败检查。正文没有凭记忆添加未查证行号。

## 2. 实机观察材料

- 文件：`reviews/evidence/B-D.10/pcie-log-2026-11-27.txt`。
- 实际采用：缺少 `-s` 的用法错误；`lspci -vvv -s e3:00.0` 同时选中 `0000:e3:00.0` 与 `0001:e3:00.0` 的首行对照。
- 展示处理：删去厂商名和其余字段，以省略号明确标记节选；原始记录继续保存在内部证据目录。
- 未采用：完整巨型拓扑、登录信息、链路异常字段、AER、MSI 地址和驱动细节。这些内容或不属本页主问题，或归 10.3／10.4。
- 未执行：修正后的完整 Domain 命令没有保存实机回显，正文只给应执行的命令，不伪造输出。

## 3. 权威图解检索与最终落点

| 核心概念与理解障碍 | 文档、版本与图／页定位 | 适用范围、许可与访问 | 必要性与采用方式 | 正文落点 |
|---|---|---|---|---|
| 4 KB 配置空间与 Type 0／1 Header 字段对照 | Linux v6.6 `pci_regs.h`；AMD PG194 v3.0 “PCIe Configuration Space Header”与 ECAM 页面 | 官方在线阅读；未找到一张同时贴合本页字段、又可直接复用的开放许可图；不复制厂商界面 | ★必要。依据已核验字段独立自绘 `10.2-pcie-config-space.svg`；不声称按某张原图改绘 | “配置空间把身份、资源和能力放在哪里” |
| BAR 属性位、64 位组合与大小掩码 | Linux v6.6 `pci_regs.h`、`probe.c`；AMD PG213 v1.3 “PF BARs Tab” | 官方在线阅读；未复制截图 | ★必要。独立自绘 `10.2-pcie-bar-layout.svg`，并由同一脚本生成预览 | “BAR0 怎样从 16 KB 需求变成可访问窗口” |
| 总线层级和 Type 1 转发 | TI PCI2250 SCPS051，Figure 3-4，印刷页 3-4；AMD PG194 ECAM 文本规则 | 已读取 PDF 文本与图目，不声称已把原图作为改绘底稿；未见开放复制许可，不复制 | △可选。当前只有四条分支规则，正文表格可直接比较；另加图只会重复条件，不降低足够理解成本 | “先把配置访问送到正确的 Function”，不新增图 |
| Linux 扫描对象与调用顺序 | Linux v6.6 `probe.c` 真实函数路径 | 源码事实，无外部图片需求 | △可选。短调用链用文字代码块足够；对象职责在正文逐项解释，不做复杂架构巨图 | “Linux 怎样把扫描变成一棵总线树” |
| `lspci` 字段来源对照 | 项目实机记录与 pciutils 源码 | 实机记录只覆盖另一台 SATA 设备 | △可选。分段输出加正文解释比交互高亮更少上下文切换；不做专用 iframe | “用只读工具核对同一份枚举结果” |

纯文字方案需要在配置偏移、Header 类型和 BAR 位段之间反复回查，因此保留两幅必要图。Type 1 转发、调用链和工具字段已分别是短条件表、短调用链和分段输出，新增交互不会减少足够多的回读成本。两幅图均有图前读法、图后完整推演，删除图片后正文仍成立。

## 4. 当前验证边界

- 两幅 SVG 已由 `tools/generate_pcie_enumeration_figures.py` 生成，并经 XML 解析；PNG 预览已回读。配置图首段标签首次裁切后已调整并重新检查。
- BAR 掩码、16 KB 大小、`0xf4003fff` 尾地址和 `0x140204` flags 已由确定性计算复核。
- 教学代码编译为 `not_applicable`，本节没有教学程序。目标机命令执行为 `not_verified`，正文只提供只读命令和明确标注的教学预期输出。热插拔与仪器测量为 `not_applicable`，本轮未安排这类实验。
- 浏览器实际桌面渲染为 `not_verified（待统一桌面验收）`；不执行窄屏或全站浏览器回归。
- 严格构建与验收 JSON 的最终状态以 `reviews/sections/B-D.10.2.json` 为准；`current` 只表示哈希一致，不表示人工教学质量通过。
