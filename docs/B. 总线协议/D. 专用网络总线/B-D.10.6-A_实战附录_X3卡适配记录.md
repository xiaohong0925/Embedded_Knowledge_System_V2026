# B-D.10.6-A 实战附录：真实 FPGA EP 卡适配记录（X3 卡）

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe > [B-D.10.6 实战](B-D.10.6_实战PCIe_EP卡BAR访问与DMA驱动开发.md)
>
> 难度：[M] | 预计阅读时间：25 分钟

> 🔒 脱敏声明：本附录所有板卡名称、厂商信息均已掩码（板卡代号 **X3**，厂商 ID 记作 `0xVVVV`）；BAR 地址、链路状态、寄存器偏移为环境实测真值，寄存器定义取自该卡《寄存器手册 v1.1》。配套代码见 [`code/B-D.10.6/x3_real/`](code/B-D.10.6/x3_real/)。

## <span class="blue">0. 环境快照（实测）</span>

主机侧：

- OS：CentOS 8，`kernel 5.10.22-1.el8.x86_64`；
- 设备：`04:00.0 Unassigned class [ff00]: Device VVVV:7031 (rev 01)`，IOMMU group 17；
- **当前 `Control: I/O- Mem- BusMaster-`，未绑定任何驱动**——这是现场第一眼状态，也是第一条操作链的起点；
- AER、ACS、ARI 齐全；**SR-IOV：Total VFs = 16**（VF Device ID `7032`）；
- MSI-X：**Enable- Count=16**，Vector table = BAR0 offset `0x100000`，PBA = BAR0 offset `0x180000`。

BAR 分配：

| BAR | 实测区间 | 容量 | 手册角色 |
|---|---|---|---|
| BAR0 | `0x6020000000`（64-bit prefetchable） | 4 MB | 控制面（CSR、MSI-X 表、寄存器手册全部控制段） |
| BAR2 | `0x6000000000`（64-bit prefetchable） | 512 MB | 数据面：有效寻址 `addr[28:0]`，`bit[28]=0` 取数据低 32 位、`bit[28]=1` 取高 32 位，即单窗口覆盖 256 MB 地址空间 |

链路（`lspci -vvv` 实测）：

- 能力：`LnkCap Speed 32GT/s, Width x16`（Gen5 x16）；
- **协商结果：`LnkSta Speed 16GT/s (downgraded), Width x4 (downgraded)`**——速度与通道数双降级；
- 含义：功能开发不受影响（Gen4 x4 单向理论 ≈ 8 GB/s），但这是文档「第四类：性能不达标」排查的第一个固定检查项，量产压测前必须查清降级根因（插槽/线缆/Retimer/供电）。

## <span class="blue">1. 教学约定 → X3 实参对照</span>

[B-D.10.6](B-D.10.6_实战PCIe_EP卡BAR访问与DMA驱动开发.md) 主实例的教学约定在 X3 上的逐项替换：

| 维度 | 教学约定 | X3 实参 | 驱动影响 |
|---|---|---|---|
| Vendor : Device | `0x10ee:0x7024` | `0xVVVV:0x7031` | `pci_device_id` 表替换；附录代码用 `PCI_ANY_ID` + 设备号占位，避免厂商 ID 入库 |
| ID 探活 | `0x00` 单魔数 `0xCAED0001` | **版本寄存器组** + **取反探活** | 无单一魔数，探活改为「版本非零 + 取反自校验」双条件，见 §3 |
| BAR 窗口 | 单 BAR0 64 KB | BAR0 4 MB + BAR2 512 MB | 控制面/数据面分离；数据面窗口还有高低 32 位选择位这种非典型语义，DMA 地址换算必须按手册位定义处理 |
| MSI-X | 2 向量 | 16 向量（表/PBA 在 BAR0 高位） | 每通道独立向量有空间；注意向量表地址落在手册 mailbox 区间，见 §4 勘误 |
| DMA 组织 | 64 项描述符环，`0x20/24/28` | **MCDMA（多通道 DMA），寄存器不在本手册** | 数据面驱动整体阻塞在 Altera 官方 MCDMA IP 源码到位；控制面与探针不阻塞 |
| DMA 掩码 | 64 位降级 32 位 | x86_64 + 5.10 内核，`dma_set_mask_and_coherent(64)` 常规 | 无 QEMU `edu` 式掩码陷阱 |
| 内核版本 | v6.6（`pcim_*` 可用） | **5.10（无 `pcim_*`）** | `probe()` 失败清理链必须手写，见 §2 |
| 卡内自检 | 无 | FPGA 侧 DMA loopback 测试寄存器（`0x00c2_0010/0x18`） | 不依赖主机 DMA 驱动即可先验证 FPGA DMA 通路本体 |

## <span class="blue">2. 内核 5.10 适配点：托管 API 缺失</span>

文档强调的 `pcim_enable_device()` / `pcim_iomap_regions()` 在 **Linux 5.15 才引入**，现场 CentOS 8 的 5.10.22 内核**全部不可用**。X3 驱动必须回到经典 API，并手动维护与 `pcim_*` 等价的清理链：

```c
/* 5.10 经典等价链（替代 pcim_enable_device + pcim_iomap_regions） */
err = pci_enable_device(pdev);        /* 置 Command.MemSpace/BusMaster */
err = pci_request_regions(pdev, DRV); /* 独占 BAR，防与其他驱动并发 */
bar0 = pci_iomap(pdev, 0, 0);         /* 等价 pcim_iomap_table[0] */
/* ... probe 每个失败分支与 remove() 严格逆序： */
pci_iounmap(pdev, bar0);
pci_release_regions(pdev);
pci_disable_device(pdev);
```

两条文档铁律在 5.10 上**依然成立且更不能省**：

1. `dma_alloc_coherent()` 不受任何托管机制覆盖，失败分支与 `remove()` 必须显式 `dma_free_coherent()`（5.10 上连 BAR 都不托管，更不存在「自动回收」的侥幸）；
2. 继续用非托管 `request_irq()` / `free_irq()` 锁死「停硬件 → 冲刷 → 摘中断 → 释内存」顺序，防 `devm_*` 释放时序倒挂 UAF。

其余 API（`dma_map_single`、`pci_alloc_irq_vectors`、`wait_for_completion_timeout`）在 5.10 上签名一致，文档代码可直接沿用。

## <span class="blue">3. 控制面寄存器实测清单（手册 v1.1 摘录）</span>

### 3.1 探活组（BAR0 偏移）

| 偏移 | 寄存器 | 属性 | 用途 |
|---|---|:---:|---|
| `0x00c0_0000` | 版本寄存器（Version/Rev/SubVer，BCD） | RO | 探活第一读：全 0 或全 1 即失败 |
| `0x00c0_0004` | Build 号（`31:16` Ver_type，`15:0` build） | RO | 版本类型：`0x504a`=work 版本 |
| `0x00c0_0008` | 版本生成时间（Year/Mon/Date） | RO | 比特流日期锚点 |
| `0x00c0_000c` | 硬件版本（`31:28` DMA_MODE，`27:12` 产品类型，`11:0` 产品 ID） | RO | DMA_MODE=`0x2` 表示 DMA（X86 模式），与本节驱动形态吻合 |
| `0x00c0_0020` | DDR 通道在位 `DDR_PRESENT`（复位 0xFF） | RO | 板载 DDR 通道在位图 |
| `0x00c0_0024` | ETH 光口在位 `ETH_PRESENT` | RO | 光口在位图 |
| `0x00c0_0028` | `DDR_CH_NUM` / `HW_PORT_NUM` | RO | 通道/端口规模 |
| `0x00c2_0004` | **PCIe 防挂死取反测试** | RW | 写 `0x5a5a` 读回应为 `0xa5a5`——等价教学实例的魔数探活，且是链路活性的动态自检 |

探活判据（替代教学实例的单魔数比对）：

1. `readl(0x00c0_0000)` 非全 0 / 非全 1（教学分水岭第一类/第二类判定不变）；
2. 向 `0x00c2_0004` 写 `0x5a5a5a5a`，读回必须等于其按位取反——通过则 PCIe 寄存器通道动态正常，比静态魔数多覆盖一层「写入通路」验证。

### 3.2 PCIe 信息组（BAR0 偏移）

| 偏移 | 寄存器 | 说明 |
|---|---|---|
| `0x00c0_0200` | Port0 Vendor ID | 手册默认 0x1172，实测配置空间为 `0xVVVV`——CSR 内值与配置空间可能不一致，**一切以 `lspci` 为准**（见 §4 勘误 5） |
| `0x00c0_0204` | `19:12` PF 总数；`11:8` Speed（4=Gen4，5=Gen5）；`7:0` Lane 数 | 板卡自报的链路能力，可与 `LnkSta` 对拍 |
| `0x00c0_0208` | `15:0` 每 PF 的 DMA 使能位图 | 手册复位值 0xF：PF0~PF3 DMA 全使能 |
| `0x00c0_0210` 起 | Port0 PF0~PF15 Device ID | PF4 及以上为 0 表示无此 PF |

### 3.3 错误统计与温度（BAR0 偏移）

| 偏移 | 寄存器 | 说明 |
|---|---|---|
| `0x0012_0100` | PCIe 错误指示（bit2 nonfatal / bit1 fatal / bit0 cor） | **地址与 hps 交互区重叠，见 §4 勘误 2，读数前先与硬件确认** |
| `0x0012_0104` | 错误清除（bit0 写 1 清除） | W1C 风格 |
| `0x0013_0000` + 4×N | DDR 通道 N 温度（`16` Temp_en，`15:0` Temp_code） | 运维面可读 |

### 3.4 FPGA 侧 DMA 自检寄存器（不依赖主机驱动）

| 偏移 | 寄存器 | 说明 |
|---|---|---|
| `0x00c2_0000` | `pcie_rw_test` | 读写测试 |
| `0x00c2_0010` | PCIe0 DMA loopback | `[1:0]` 模式：0=loopback / 01=只写 / 10=只读 / 11=读写；`[8]` 开始读返回；`[31]` 复位测试模块 |
| `0x00c2_0018` | 测试包控制 | `[31]` 单包使能；`[15:0]` 包长（字节） |

意义：MCDMA 主机侧驱动未到位前，可先用这组寄存器验证「FPGA 内部 DMA 通路 + 卡内 DDR」本体是否健康，把故障域从「主机驱动 / FPGA 逻辑」切干净。

## <span class="blue">4. 手册勘误与待核实清单（交叉阅读发现）</span>

真板实战的第一课：寄存器手册本身需要验证。以下 5 处是读手册 + 对照 `lspci` 实测发现的疑点，全部纳入上电探活时的核对项：

1. **PF Device ID 偏移跳变**：Port0 块基址为 `0x00c0_0210`，但 PF1~PF15 的偏移写成 `0x0010_0214~0x0010_024C`（高位从 `00c0` 变成 `0010`），Port3 块又写成 `0x0010_0500`。判断为手册笔误，实际应按 `0x00c0_02xx / 0x00c0_03xx / 0x00c0_04xx / 0x00c0_05xx` 规律推——探针只读 PF0/PF1 两个点即可证实；
2. **`0x0012_0100` 双重定义**：既被「PCIe-hps 交互 send_data（`0x0012_0100~0x013c`）」占用，又被「PCIe 错误统计」占用。两段功能冲突，读错误统计前先与硬件同事确认实际布局；
3. **BAR0 容量与地址划分表不符**：手册「BAR0 地址划分」覆盖到 `0x01FF_FFFF`（16 MB，含 16 MB 动态区），但实测 BAR0 只有 **4 MB**——`0x0100_0000` 起的动态区（DDR NMU 测试寄存器、MAC 测试寄存器等）**不在 BAR0 内**。MCDMA 参考包把 PIO 控制面默认放在 **BAR2**（`PIO_BAR=2`），与手册「BAR2 数据窗口」的描述并存，定位验证见 §6.4 缺口 2 与探针的 GCSR 探活；
4. **MSI-X 表与 mailbox 区间重叠**：配置空间自报向量表在 BAR0+`0x100000`，而手册把 `0x0010_0000~0x0010_FFFF` 划给 mailbox。前 256 B 被 16 项 × 16 B 向量表覆盖，mailbox 使用需避开或核实手册版本差异；
5. **CSR 内 Vendor ID 与配置空间不一致**：手册写 Port0 Vendor=`0x1172`，实测配置空间为 `0xVVVV`。CSR 里的 PCIe 信息组是 FPGA 侧软逻辑自报值，可能与硬核实际配置脱节——枚举、ID 匹配一律以配置空间（`lspci`）为准。

> 实践要点：手册勘误不要靠猜，全部转化为探针里的定点读 + 与硬件同事的一次确认，这正是文档「ID 探活分水岭」在真板上的扩展应用。

## <span class="blue">5. 十分钟上电探活操作链</span>

当前设备处于 `Mem- BusMaster-` 且无驱动绑定，按序执行：

```bash
# 1. 解除潜在绑定（本机无驱动绑定，跳过亦可；换机器必查）
ls /sys/bus/pci/devices/0000:04:00.0/driver 2>/dev/null || echo "no driver bound"

# 2. 使能 Memory Space 解码（等价驱动 pci_enable_device 的效果）
sudo setpci -s 04:00.0 COMMAND=0x02
lspci -s 04:00.0 -vv | grep Control        # 确认 Mem+

# 3. 跑探针：读版本组 / PCIe 信息组 / 取反探活 / 错误与温度
./x3_probe 0000:04:00.0

# 4. 恢复：探针不改持久状态，设备仍处于无驱动态
```

预期输出（脱敏后）：

```text
[X3] BDF 0000:04:00.0  BAR0 phys 0x6020000000  size 4M
[X3] version  = 0x........  build=0x........(work)  date=20../..../....
[X3] hwver   : DMA_MODE=0x2(X86)  product=0x....
[X3] ddr_present=0x.. eth_present=0x..  ddr_ch=.. hw_ports=..
[X3] pcie_info: csr_vendor=0x.... speed=Gen.. lane=x..
[X3] ALIVE  : write 0x5a5a5a5a -> read 0xa5a5a5a5  PASS
[X3] err_stat=0x........  temp[0..7]=...
[X3] bar2   : GCSR VER_NUM=0x........ IP_PARAM=0x........ (bar2 512 MB)
[X3] bar2   : MCDMA control-plane signature OK
[X3] verdict: control-plane ALIVE, mcdma-plane SIGNATURE-OK
```

四类分水岭在 X3 上的落点：

- **第一类（枚举）**：已过——`lspci` 可见、AER 无错误计数；
- **第二类（BAR 访问）**：`Mem-` 状态读必全 1，`setpci` 置 `Mem+` 后再读；BAR2 的 bit[28] 高低 32 位语义属手册特有，探针阶段先不动数据面；
- **第三类（DMA）**：阻塞在 MCDMA 寄存器手册（见 §6），但可先用 `0x00c2_0010` loopback 寄存器验证 FPGA 侧 DMA 本体；
- **第四类（性能）**：已观察到 Gen5 x16 → Gen4 x4 双降级，记入量产前排查清单。

## <span class="blue">6. MCDMA 数据面：参考软件包解析与接入计划</span>

阻塞解除：Intel 官方 MCDMA 参考软件包（经板卡厂商定制，下文称「参考包」）已到位（脱敏后分析记录如下）。先看结论性的软件架构，再落寄存器事实，最后是本板适配缺口。

### 6.1 参考包架构（两个位流变体）

参考包含 **ST_LOOPBACK** 与 **ST_PACKETGEN** 两个变体（另附 Quartus 25.1.1 生成的 `.sof` 位流），软件栈四层：

| 层 | 组件 | 作用 |
|---|---|---|
| 内核 UIO 驱动 | `kernel/driver/kmod/mcdma-custom-driver` | 绑定 PCI 设备，把 BAR 与中断暴露为 `/dev/uioX`；带 SR-IOV `max_vfs` sysfs |
| 内核 netdev 驱动 | `kernel/driver/kmod/mcdma-netdev-driver` | 内核态数据面备选路线（字符设备 + netdev + ethtool/debugfs） |
| 用户态库 | `user/libmqdma` | 通道/队列管理、描述符环、MSI-X irqfd 分发；UIO 与 VFIO 双后端 |
| 测试程序 | `user/cli/perfq_app`（多线程压测） | LOOPBACK 变体：TX 数据经 FPGA U 形管道从 RX 返回；PACKETGEN 变体另有 `sample`/`simple_app/latency`/`netdev_app` |

### 6.2 IP 配置事实（从包内配置头提取）

- 接口 **AXI-Stream**，数据位宽 **1024 bit**，**MSI-X 使能**；
- 单端口 ST 模式最多 **256 通道**，支持 **4 个 PF**（VF Device ID 与本板 SR-IOV 自报的 `7032` 同族）；
- 每描述符 payload 上限 **1 MB**（`IFC_MCDMA_BUF_LIMIT`）；队列深度 508（4 页 × 127）；
- 描述符环内存走 **HugePage**（前置条件：hugetlbfs 挂载与页数配置）；
- 完成上报默认 **Write-Back** 机制：硬件把消费头写回驱动配置的 `consumed_head` 地址，驱动轮询 + MSI-X 事件fd 唤醒结合。

**描述符格式（32 字节，对标文档 `struct ep_desc` 的字节序/对齐纪律）**：

| 字 | 字段 | 说明 |
|---|---|---|
| 1~2 | `src`（64 位） | 数据源总线地址 |
| 3~4 | `dest`（64 位） | 目的总线地址 |
| 5 | `len:20` / `rsvd:12` | 传输字节数 |
| 6 | `didx:16` / `msix_en:1` / `wb_en:1` | 描述符索引与完成上报使能 |
| 7 | `rx_pyld_cnt:20` / `sof:1` / `eof:1` | ST 模式的包起始/结束标志（D2H 由硬件回写实际载荷） |
| 8 | `pad_len:2` / `desc_invalid:1` / `link:1` | `link=1` 链接下一页（内部描述符链模式） |

### 6.3 寄存器布局（PIO BAR，库中默认 `PIO_BAR = 2`，即 BAR2）

**每队列寄存器块**（队列 = 通道 × 方向，基址公式见下表，块内偏移固定）：

| 块内偏移 | 寄存器 | 作用 |
|---|---|---|
| `0x00` | `Q_CTRL` | `bit0 q_en`（门铃总开关）、`bit8 q_wb_en`、`bit9 q_intr_en` |
| `0x08/0x0C` | `Q_START_ADDR_L/H` | 描述符环总线地址（对照文档 `DMA_DESC_LO/HI`） |
| `0x10` | `Q_SIZE` | 环长度（log2） |
| `0x14` | `Q_TAIL_POINTER` | **门铃**：驱动更新尾指针通知硬件取描述符 |
| `0x18/0x1C` | `Q_HEAD_POINTER` / `Q_COMPLETED_POINTER` | 硬件执行进度（REG 模式完成查询） |
| `0x20/0x24` | `Q_CONSUMED_HEAD_ADDR_L/H` | WB 机制下硬件回写地址 |
| `0x28` | `Q_BATCH_DELAY` | 批量提交延迟 |
| `0x38~0x44` | `Q_DEBUG_STATUS_1~4` | `4` 号兼作 ST payload 配置 |
| `0x48/0x4C` | `Q_RESET` / `Q_CPL_TIMEOUT` | 队列复位 / 完成超时 |

**通道基址公式**（`ifc_get_channel_base()`）：包内未定义 `IFC_MCDMA_EXTERNL_DESC` → 两个变体均按**内部链接描述符模式**编译——RX（D2H）基址 = `channel_id × 256`，TX（H2D）基址 = `0x80000 + channel_id × 256`。

**全局 CSR（GCSR）块，PIO BAR + `0x200000`**：

| 偏移 | 寄存器 | 用途 |
|---|---|---|
| `+0x000` | `CTRL` / `WB_INTR_DELAY` | 全局控制 / WB 中断延迟 |
| `+0x070` | `VER_NUM` | IP 版本号——**数据面探活第一读** |
| `+0x074` | `IP_PARAM_1` | IP 参数（通道数等） |
| `+0x080` 起 | `PF0~PF7_IP_PARAM_1/2` | 每 PF 参数 |
| `+0x100` 起 | `P0~P3_*_TPTR_AVL` | 每端口可用尾指针 |
| `+0x120` | `SOFT_RESET` | 写 1 复位 DMA IP（复位后等 100 ms） |

**MSI-X 模型**：每通道 4 个中断源（H2D DMA / H2D event / D2H DMA / D2H event），16 个向量在通道间复用，irqfd 按 PBA 挂起位分发——对应配置空间自报的向量表 BAR0+`0x100000`、PBA BAR0+`0x180000`（与本板 `lspci` 完全一致）。

### 6.4 本板适配缺口（真板对接的一手发现）

1. **UIO 驱动 ID 表不匹配（头号阻塞）**：驱动内置 `PCI_DEVICE(0x1172, 0xff70/ff71)`（Intel 参考设计 ID），而本板配置空间实测为 `0xVVVV:0x7031`——**驱动原样 insmod 后不会绑定**。适配：改 ID 表（含 VF `7032`）或加载后 `echo "VVVV 7031" > .../new_id`；
2. **PIO BAR 假设待验证**：库默认控制寄存器在 BAR2，与本板手册「BAR2 = 数据窗口、bit[28] 选高低 32 位」的描述并存——上电第一步读 `BAR2 + 0x200070`（`VER_NUM`）探活，全 1 则控制面不在 BAR2，按手册语义或 BAR0 高位窗口重新定位（x3_probe 已内置该检查）；
3. **位流变体必须匹配**：验收联调用 **ST_LOOPBACK**（U 形回环，主机自发自收即可闭环）；PACKETGEN 位流适用于上联光口的报文发生器场景，两者寄存器头一致但 FPGA 数据通路不同；
4. **HugePage 前置**：`IFC_MCDMA_HUGEPAGE` 使能，先配好 hugetlbfs 再跑 `perfq_app`；
5. **寄存器头文件存疑一处**：`MSG_ADDR_*` 偏移（`0x100000`）与 MSI-X 向量表区间名义重叠，疑为 FPGA 模块内部地址，实际编程时确认是否叠加模块基址（以写后读回验证为准）。

### 6.5 构建与验收操作链（目标机 CentOS 8 / 5.10）

```bash
# 1. 构建（顶层 Makefile 依次进 kernel/ 与 user/；内核模块按当前 5.10 构建）
cd <pkg>/kernel && make          # 生成 ifc_pci_uio.ko 等
cd <pkg>/user && make            # 生成 libmqdmasoc.a 与 perfq_app

# 2. 绑定（ID 表不匹配时用 new_id 动态注入）
sudo insmod ifc_pci_uio.ko
echo "VVVV 7031" | sudo tee /sys/bus/pci/drivers/ifc_pci_uio/new_id
ls /dev/uio*                     # 确认 UIO 节点

# 3. HugePage 前置
echo 8 | sudo tee /proc/sys/vm/nr_hugepages

# 4. 单通道回环冒烟：1 通道、4 KB payload、数据校验
sudo ./perfq_app -b 0000:04:00.0 -t -r -c 1 -p 4096 -v -l 10

# 5. 多通道压测（对照文档第四类：链路当前 Gen4 x4）
sudo ./perfq_app -b 0000:04:00.0 -t -r -c 16 -p 65536 -l 60 -d 5
```

验收路线：单通道 4 KB 回环（六步时间线最小闭环）→ 16 通道并发 → 批量描述符（`-x` 批提交）→ 满配压测并归因链路降级。超时与异常路径沿用文档四步停机链（`Q_RESET` 替代教学实例的 `CTRL_DMA_ABORT` 角色，`readl` 冲刷纪律不变）。

## <span class="blue">7. 进阶可能性（记录备查）</span>

- **VFIO 用户态数据面**：IOMMU group 17 已隔离，可 `vfio-pci` 绑定后在用户态做 MCDMA 原型（DPDK 式），内核驱动与 VFIO 两条路可并行验证；
- **SR-IOV**：16 VF（VF Device ID `7032`）能力已报出，多租户/虚机场景预留；
- **板载自检复用**：DDR NMU 测试寄存器（动态区，窗口待确认）自带 total_time/burst_cnt 性能计数器，可作为 DDR 带宽压测与满配验收工具。

## <span class="blue">8. 交付物清单</span>

| 文件 | 说明 |
|---|---|
| [`code/B-D.10.6/x3_real/x3_probe.c`](code/B-D.10.6/x3_real/x3_probe.c) | 用户态探针（BAR0 控制面 + BAR2 GCSR 数据面签名双探活；含勘误定点核对） |
| [`code/B-D.10.6/x3_real/x3_core.c`](code/B-D.10.6/x3_real/x3_core.c) | 内核控制面骨架（5.10 兼容；ID 表用 `PCI_ANY_ID`+设备号占位防厂商信息入库） |
| [`code/B-D.10.6/x3_real/Makefile`](code/B-D.10.6/x3_real/Makefile) | 一键构建探针与内核模块 |

> 数据面驱动不在本目录重写：直接适配参考包（改 UIO 驱动 ID 表 → 构建 → `new_id` 绑定 → `perfq_app` 回环验收），完整操作链见 §6.5。
