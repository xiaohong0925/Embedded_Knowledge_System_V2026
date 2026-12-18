# B-D.10.4 PCIe 进阶：Gen4/5/6、信号完整性与 AER

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[I→M] | 预计阅读时间：45 分钟

## <span class="blue"> 本节导读

10.1～10.3 以一台正常工作的 Gen4 x4 NVMe SSD（Root Port `0000:60:01.2` → Endpoint `0000:62:00.0`）为主实例，讲清了 Gen1～Gen5 共有的物理建链、事务传输、配置枚举与驱动 DMA 闭环。

本节把视角切到同一台主机的另一个插槽（Root Port `0000:60:02.0` → Endpoint `0000:63:00.0`，一块自研 Gen4 x4 FPGA 采集卡）。<BR>
核心目标只有一个：解决高速链路“跑不稳、降了速、报了错”的工程问题，并拆解 Gen6 的机制换代与热插拔实战。

2017 年之后，PCIe 从 8 GT/s（Gen3）一路提到 16 GT/s（Gen4）、32 GT/s（Gen5）和 64 GT/s（Gen6）。对常规驱动代码来说，这些速率升级近乎透明；但对板卡研发、整机 bring-up 和系统排障工程师来说，**Gen4 是一道硬分水岭**。<BR>
从这一代起，信号完整性（SI）不再只是硬件团队的内部议题：链路协商降速、均衡训练卡死、AER 误码计数持续上涨，都会以 `lspci`、`sysfs` 和 `dmesg` 的形式直接落到软件工程师手里。

本节与全书其他篇章的分工明确：

1. SerDes 内部结构、眼图、抖动分解与信道预算的物理底层归 **B-F.16.1**，本节只讲 PCIe 协议如何把均衡用起来以及软件如何取证定位；
2. Gen4/5/6 的行业阶段、合规生态与路线判断归 **B-F.16.2**，本节聚焦机制本身；
3. 热插拔本节只讲受控/意外插拔实战、`SlotCap`/`SlotSta` 证据分工与 `pciehp` 日志（物理信号见 10.1，重新枚举见 10.2，驱动 `remove()` 与错误恢复见 10.3）。

> 💡 证据边界（全节集中声明）：<BR>
> 文中 `0000:60:02.0` → `0000:63:00.0` 的 `lspci`、`sysfs` 和 `dmesg` 片段均按 Linux v6.6 与 pciutils 真实输出格式构造的教学实例，用来演示多字段证据链的推演方法，不冒充特定主板的实机测量记录；文中引用的内核宏与函数均已对照 Linux v6.6 源码核验，并通过弹窗提供原文件回查。

本节覆盖：

- Gen1～Gen6 速率演进与物理插损账本；
- Gen4/5 链路均衡训练四阶段（Phase 0～3）与 `LnkSta2` 观测；
- 多字段五源降速定位决策树与交互沙盘；
- AER 三级错误体系与 Linux v6.6 `aer.c` 完整路径；
- Gen6 三大变革（PAM4/FLIT/FEC）与 L0p 动态缩宽；
- 热插拔实战与 `SlotCap`/`SlotSta` 分工、链路中继器件与线缆生态。

---

## <span class="blue"> 速率演进与物理账本：为何 Gen4 成为分水岭

看 PCIe 六代演进，不要死记年份和速率，而要盯住两笔账：**编码开销**与 **Nyquist 频率对应的端到端插损预算**。

| 世代 | 符号率 | 编码/调制 | 有效载荷编码效率 | Nyquist 频率 | 单向 x4 理论有效带宽 | 核心机制变化 |
|:----:|:------:|-----------|:----------------:|:------------:|:--------------------:|--------------|
| Gen 1 | 2.5 GT/s | 8b/10b NRZ | 80.0% | 1.25 GHz | 1.0 GB/s | 串行点对点起点 |
| Gen 2 | 5.0 GT/s | 8b/10b NRZ | 80.0% | 2.5 GHz | 2.0 GB/s | 频率翻倍 |
| Gen 3 | 8.0 GT/s | 128b/130b NRZ | 98.5% | 4.0 GHz | 3.94 GB/s | 编码革命（20%→1.5% 开销）+ 引入链路均衡 |
| Gen 4 | 16.0 GT/s | 128b/130b NRZ | 98.5% | 8.0 GHz | 7.88 GB/s | 频率翻倍，插损逼近 PCB 极限，Retimer 普及 |
| Gen 5 | 32.0 GT/s | 128b/130b NRZ | 98.5% | 16.0 GHz | 15.75 GB/s | 频率再翻倍，普通板材预算见底 |
| Gen 6 | 64.0 GT/s | **PAM4** | 256 B FLIT | 16.0 GHz（32 GBd） | 30.25 GB/s（载荷口径） | PAM4 + FLIT + 强制 FEC + L0p |

> Nyquist 频率：<BR>
> NRZ（二电平）信号在交替发送 `101010...` 时对应的最高基频，数值上等于符号率的一半（例如 16 GT/s 对应 8 GHz）。PCB 铜箔的趋肤效应与介质损耗随频率单调上升，频率翻倍时同一段走线的信号衰减（以 dB 计）会陡峭抬升。

把这张表拆成两条工程结论：

1. **Gen3 是编码的胜利，Gen4/5 是纯粹的提频，Gen6 是换赛道**：<BR>
   Gen3 虽然只把符号率从 5 GT/s 提到 8 GT/s（1.6 倍），但把 8b/10b 换成 128b/130b，消掉了近五分之一的编码开销，单 Lane 有效带宽直接翻倍。<BR>
   Gen4 和 Gen5 沿用同一套编码，纯靠把符号率翻倍到 16 GT/s 和 32 GT/s 换带宽。
2. **均衡训练从 Gen3 就已存在，到 Gen4 才变成故障高发区**：<BR>
   算一笔数量级账本就能明白原因：PCIe Gen4 规范给出的端到端插损预算约为 28 dB（@ 8 GHz），其中发送端与接收端芯片封装合计吃掉约 6～8 dB，一个主板 CEM 连接器再吃掉约 1.5～2 dB，留给整段 PCB 走线的只剩不到 20 dB。<BR>
   普通 FR4 板材在 8 GHz 下的损耗接近 0.8～1.0 dB/cm，走线一旦超过 20 cm 或多过一层转接背板，预算就见底了。Gen3（4 GHz）时余量充裕，到了 Gen4（8 GHz）和 Gen5（16 GHz），发送端与接收端的均衡参数选得准不准，直接决定链路能不能稳在目标速率。

---

## <span class="blue"> Gen4/5 链路均衡训练：四个 Phase 与软件观测

在 10.1 中，链路通过 LTSSM 的 `Detect → Polling → Configuration → L0` 建立起基础通信。<BR>
如果双方都支持 Gen3 及以上速率，链路并不会在 2.5 GT/s 停下，而是进入 **Recovery** 状态发起变速，并完成一次双向闭环的**链路均衡训练（Link Equalization）**。

### 先看物理过程：四个 Phase 如何轮流当对方的“眼睛”

信号经过高损耗 PCB 信道后，高频分量衰减远大于低频分量，码间串扰（ISI，详见 B-F.16.1）会让接收端眼图闭合。<BR>
解决思路很直接：发送端提前把高频跳变沿抬高（或把连续相同电平压低），让信号在穿过信道后刚好被“拉平”。

> Preset（预置均衡档位）：<BR>
> PCIe Gen3+ 标准化的 11 组发送端均衡参数（`P0`～`P10`），每组对应不同的去加重（De-emphasis）与预冲（Pre-shoot）系数。它是前馈均衡（FFE）在 PCIe 协议里的标准化封装，使两端芯片无需暴露内部模拟电路细节就能通过协议协商调优。

但发送端自己看不到信号穿过主板后的样子，只有对端的接收端看得见。因此 PCIe 规范把均衡训练拆成四个依次推进的 Phase，核心机制是**先拉通基础链路，再由双方轮流当对方的“眼睛”闭环调参**。

> 读图时重点观察：左栏看 Root Port `0000:60:02.0`（蓝），右栏看 FPGA 采集卡 `0000:63:00.0`（青），中间四条泳道按时间自上而下推进，箭头方向标出每个阶段谁在指挥、谁被调整。

![Gen4/5 链路均衡训练 Phase 0～3 双向握手图](images/10.4-pcie-eq-phases.svg)

沿时间线逐阶段推演同一组设备（RC `0000:60:02.0` ↔ EP `0000:63:00.0`）：

1. **Phase 0（EP 按初始 Preset 起步）**：<BR>
   在进入目标速率前，RC 通过训练序列（TS）广播给下游 EP 一组初始 Preset（以及规范允许的协商参数），EP 发送端先按这组初始值起步。此时双方尚未评估眼图，目标只是“先开口说话”。
2. **Phase 1（双向粗调 RX，建立可用链路）**：<BR>
   双方切换到目标速率（如 16 GT/s）并双向交换 TS1 序列，各自收敛时钟数据恢复（CDR）与接收端均衡（CTLE/DFE），建立一条“能解码 TS1/TS2 但未必最优”的基础链路。完成后，对应状态位 `EqualizationPhase1+` 置位。
3. **Phase 2（EP 当眼睛，调 RC 发送端）**：<BR>
   EP 持续测量自己接收到的 RC 信号质量，通过 TS1 里的均衡请求字段指挥 RC 切换 TX Preset（例如尝试不同 `P0`～`P10` 档位），RC 按新参数重发，反复迭代直到 EP 侧眼图满足要求。这一步调优的是**下行方向（RC TX → EP RX）**，完成后置位 `EqualizationPhase2+`。
4. **Phase 3（角色互换，RC 当眼睛，调 EP 发送端）**：<BR>
   RC 测量自己接收到的 EP 信号质量，指挥 EP 切换 TX Preset，反复迭代直到 RC 侧眼图达标。这一步调优的是**上行方向（EP TX → RC RX）**，完成后置位 `EqualizationPhase3+` 与 `EqualizationComplete+`。

如果某个 Phase 在规定超时窗口内始终调不出达标眼图，硬件就会判定均衡失败，退出当前目标速率并退回下一档速率重新训练。<BR>
本例中，Phase 1 和 Phase 2 通过，Phase 3 失败，说明**下行方向（主板发往采集卡）达标，但上行方向（采集卡发往主板）信道余量不足**，链路被迫退回 8 GT/s（Gen3）。

### 再落到寄存器：用 `LnkCap2`/`LnkCtl2`/`LnkSta2` 读懂软件现场

均衡训练全程由物理层硬件状态机执行，软件不逐拍干预，但训练的配置意图与最终产物都映射在 PCIe Capability 寄存器里。<BR>
Linux v6.6 在 [`include/uapi/linux/pci_regs.h`](code/B-D.10.4/kernel-v6.6/include/uapi/linux/pci_regs.h){: data-code-viewer="true" data-code-title="pci_regs.h · LnkCap2 / LnkCtl2 / LnkSta2 偏移与宏" data-code-path="Linux v6.6 · include/uapi/linux/pci_regs.h" data-code-lines="676-696"} 中定义了这三个关键寄存器偏移：`PCI_EXP_LNKCAP2`（`0x2c`）、`PCI_EXP_LNKCTL2`（`0x30`，含目标速率字段 `PCI_EXP_LNKCTL2_TLS`）和 `PCI_EXP_LNKSTA2`（`0x32`）。

> 💡 `lspci -vvvv` 打印的 `Phase1/2/3` 文字由 `pciutils` 直接按规范解码 `LnkSta2` 位段得出。<BR>
> Linux v6.6 uapi 头文件 `pci_regs.h` 的 `PCI_EXP_LNKSTA2` 下只显式定义了 Gen6 的 `PCI_EXP_LNKSTA2_FLIT`（第 696 行），而 16 GT/s 每 Lane 发送 Preset 控制位定义在物理层 16 GT/s 扩展能力 `PCI_PL_16GT_LE_CTRL`（[`pci_regs.h:1105-1108`](code/B-D.10.4/kernel-v6.6/include/uapi/linux/pci_regs.h){: data-code-viewer="true" data-code-title="pci_regs.h · PCI_PL_16GT_LE_CTRL" data-code-path="Linux v6.6 · include/uapi/linux/pci_regs.h" data-code-lines="1105-1108"}）。

运行 `lspci -s 0000:62:00.0 -vvvv` 查看 10.1～10.3 中正常运行的 Gen4 NVMe，会看到一组健康的均衡状态：

```text
LnkCap2: Supported Link Speeds: 2.5-16GT/s, Crosslink- Retimer+ 2Retimers+ DRS-
LnkCtl2: Target Link Speed: 16GT/s, EnterCompliance- SpeedDis-
LnkSta2: Current De-emphasis Level: -6dB, EqualizationComplete+ EqualizationPhase1+
         EqualizationPhase2+ EqualizationPhase3+ LinkEqualizationRequest-
```

四个关键位段的排障语义必须合在一起读，严禁抓着单个位下结论：

| 字段 | 含义 | 组合判读边界 |
|------|------|--------------|
| `LnkCtl2: Target Link Speed` | 软件/固件写入的目标速率上限 | 若被 BIOS 或固件写成 `8GT/s`，链路根本不会尝试 Gen4，此时速率低**不是** SI 故障 |
| `EqualizationComplete+/-` | 当前速率的均衡是否完整走完 | 单独看到 `-` 不能直接判训练失败：若链路当前停在 Gen1/Gen2（无均衡概念），或平台固件为了省启动时间跳过了均衡，该位同样可能是 `-` |
| `EqualizationPhase1/2/3+/-` | 三个握手阶段的各自结果 | 结合目标速率确认降速后：`Phase2-` 指向 RC TX → EP RX 下行信道；`Phase3-` 指向 EP TX → RC RX 上行信道 |
| `LinkEqualizationRequest` | 某端正在请求重新发起均衡 | 偶发置位可由温漂或重训引起；若在运行期反复置位，说明信道余量已在崩溃边缘 |

> ⚠️ `LnkSta2` 需要 `lspci -vvvv`（四个 `v`，且需 root 权限读取完整扩展配置空间）才会展开；对停留在 Gen1/Gen2 的链路，均衡位无实际训练意义。

---

## <span class="blue"> 降速定位：多字段五源证据链与故障实例

“Gen4 的卡跑在 Gen3 甚至 Gen2”是板卡 bring-up 中最高频的工单。<BR>
单看一个寄存器极易误诊：例如只看 `LnkSta` 里的 `downgraded` 就喊“主板走线不行”，结果排查半天发现只是 BIOS 把 `LnkCtl2` 限在了 Gen3，或者对端插槽本身只支持 Gen3。

建立可靠的定位流程，必须以 `LnkSta` 与 `LnkCap` 的对比为唯一入口，把**宽度降级、稳定速率降级、偶发降速**三条分支分开，并对速率降级做五源证据交叉印证。

> 读图时自上而下观察三条分支的分流条件，再沿中间主路径核对五源证据的先后顺序。

![PCIe 降速定位多字段五源证据链与决策树](images/10.4-pcie-downgrade-evidence.svg)

三类故障的工程分流逻辑非常清晰：

1. **分支① 宽度降级（如 `x4 → x1`，速率正常）**：<BR>
   优先查物理连线与配置。主板插槽实际只焊了部分 Lane、BIOS 的 Bifurcation（链路拆分，如把 x16 拆成 4×x4）配错、设备树或固件 Lane 映射不匹配，或者某根 Lane 电容虚焊/金手指氧化，都会导致宽度按 2 的幂向下协商（x4 缺 1 根退到 x2 或 x1）。<BR>
   这类问题往往伴随 `Phase1/2/3` 全 `+` 且 AER 计数为 0，不是典型的高频插损问题。
2. **分支② 稳定速率降级（如 `16GT/s → 8GT/s`，宽度正常）**：<BR>
   必须走完“两端 `LnkCap`/`LnkSta` → `LnkCap2`/`LnkCtl2` → `LnkSta2` → AER sysfs → `dmesg`”五步交叉核验，逐项排除对端能力瓶颈与主动限速，再锁定均衡失败的方向。
3. **分支③ 偶发降速（冷启动正常，运行或重启后偶发掉速）**：<BR>
   优先查供电与环境边界。PHY 模拟电源纹波超标、高温下时钟抖动（Jitter）恶化、两端参考时钟（REFCLK）的展频时钟（SSC）设置不匹配，都会让原本处于边缘的信道在温升后跌破眼图阈值。

### 五步实战取证：定位 `0000:63:00.0` FPGA 采集卡降速

现在把决策树落到本节贯穿实例上：同一主机另一槽位的自研 Gen4 x4 FPGA 采集卡 `0000:63:00.0`（上游 Root Port 为 `0000:60:02.0`），实测 DMA 吞吐只有约 3.2 GB/s，不到正常 Gen4 x4（约 6～7 GB/s 应用吞吐）的一半。<BR>
按五源证据链逐条取证：

**第一步：对称核对两端 `LnkCap` 与 `LnkSta`（排除对端能力瓶颈）**

```bash
lspci -s 0000:60:02.0 -vv | grep -E "LnkCap:|LnkSta:"
lspci -s 0000:63:00.0 -vv | grep -E "LnkCap:|LnkSta:"
```

```text
# Root Port 0000:60:02.0
LnkCap: Port #2, Speed 16GT/s, Width x4, ASPM L1, Exit Latency L1 <64us
LnkSta: Speed 8GT/s (downgraded), Width x4

# FPGA 采集卡 0000:63:00.0
LnkCap: Port #0, Speed 16GT/s, Width x4, ASPM not supported
LnkSta: Speed 8GT/s (downgraded), Width x4
```

两端 `LnkCap` 都明确宣告 `16GT/s, Width x4`（对应 [`pci_regs.h:533-541`](code/B-D.10.4/kernel-v6.6/include/uapi/linux/pci_regs.h){: data-code-viewer="true" data-code-title="pci_regs.h · PCI_EXP_LNKCAP" data-code-path="Linux v6.6 · include/uapi/linux/pci_regs.h" data-code-lines="533-541"}），而 `LnkSta`（[`pci_regs.h:565-577`](code/B-D.10.4/kernel-v6.6/include/uapi/linux/pci_regs.h){: data-code-viewer="true" data-code-title="pci_regs.h · PCI_EXP_LNKSTA" data-code-path="Linux v6.6 · include/uapi/linux/pci_regs.h" data-code-lines="565-577"}）共同停在 `8GT/s`，且宽度 `x4` 未降级。<BR>
`pciutils` 在对比 `LnkSta < LnkCap` 后打出了 `(downgraded)` 提示。注意这只能说明“当前速率低于本端能力”，**还不能**直接断定是信道故障（比如设备空闲省电或固件限速也会导致 `LnkSta < LnkCap`）。

**第二步：检查 `LnkCap2` 与 `LnkCtl2`（排除固件/软件主动限速）**

```bash
lspci -s 0000:60:02.0 -vvvv | grep -E "LnkCap2:|LnkCtl2:"
```

```text
LnkCap2: Supported Link Speeds: 2.5-16GT/s, Crosslink- Retimer- 2Retimers- DRS-
LnkCtl2: Target Link Speed: 16GT/s, EnterCompliance- SpeedDis-
```

上游 Root Port 的 `Target Link Speed` 明确为 `16GT/s`，`SpeedDis-`（未禁止硬件自主变速），说明软件和 BIOS 并没有把链路锁死在 Gen3。<BR>
同时注意到 `Retimer-`，意味着这条路径上没有挂载 Retimer 中继器件。

**第三步：读取 `LnkSta2` 均衡四位（锁定失败方向）**

```bash
lspci -s 0000:63:00.0 -vvvv | grep -A 1 "LnkSta2:"
```

```text
LnkSta2: Current De-emphasis Level: -6dB, EqualizationComplete- EqualizationPhase1+
         EqualizationPhase2+ EqualizationPhase3- LinkEqualizationRequest-
```

关键线索出现：`EqualizationPhase1+` 与 `EqualizationPhase2+` 通过，但 **`EqualizationPhase3-`** 且 **`EqualizationComplete-`**。<BR>
对照前文的四阶段握手机制，Phase 3 是 RC 评估 EP 发来的信号并指挥 EP 调整 TX Preset，说明训练明确卡死在**采集卡 TX → 主板 RC RX** 的上行方向。

**第四步：检查 AER sysfs 累计计数（验证信道劣化程度）**

```bash
cat /sys/bus/pci/devices/0000:63:00.0/aer_dev_correctable
```

```text
RxErr 1523
BadTLP 87
BadDLLP 0
Rollover 0
Timeout 0
NonFatalErr 0
CorrIntErr 0
HeaderOF 0
TOTAL_ERR_COR 1610
```

降速到 8 GT/s 后，物理层接收错误（`RxErr`）与损坏事务包（`BadTLP`）依然累计到了 1610 次，且定时采样还在持续上涨。<BR>
这说明**降速只是协议的保护性退让，物理信道本身已经明显劣化，连 Gen3 都跑得不安稳**。

**第五步：查看 `dmesg` 现场记录（核对内核收编的错误与重训事件）**

```bash
dmesg | grep -E "0000:60:02\.0|0000:63:00\.0|AER"
```

```text
pcieport 0000:60:02.0: AER: enabled with IRQ 126
pcieport 0000:60:02.0: AER: Corrected error received: 0000:63:00.0
fpga_acq 0000:63:00.0: PCIe Bus Error: severity=Corrected, type=Data Link Layer, (Receiver ID)
fpga_acq 0000:63:00.0:   device [10ee:9034] error status/mask=00000040/0000e000
fpga_acq 0000:63:00.0:    [ 6] Bad TLP
```

> 💡 不要在 `dmesg` 里死等类似“equalization failure”的字样。<BR>
> 标准 Linux v6.6 PCI 核心在普通均衡降速时并不会主动打印“equalization failure”日志（仅在 `drivers/pci/quirks.c` 的特定硬件补丁 `pcie_failed_link_retrain()` 触发时才会打印重训提示）。真正可靠的做法，是把 `LnkCtl2`、`LnkSta2`、AER sysfs 与 `dmesg` 的 AER 报错拼成完整证据链。

五源合拢后的工程定论非常扎实：**采集卡 TX 到主板 RC RX 的上行信道损耗超预算**，排查动作直接收敛到采集卡金手指接触、连接器插损和主板该槽位走线长度（无 Retimer）。

最终实务上只有两条路：更换带 Retimer 的插槽 / 缩短走线重新布板，或按客户需求接受 Gen3 并在确认误码清零后验收，绝不能在 AER 持续上涨的状态下“能跑就行”。

### 交互沙盘：多字段降速决策与 AER 掩码解码

静态案例只能展示一种故障组合。

> 下面的单文件交互沙盘固定以 `0000:60:02.0` → `0000:63:00.0`（对照正常 NVMe `0000:62:00.0`）为对象，提供 5 种预设，并允许手动修改 `LnkCtl2` 目标速率、宽度、`Phase 1/2/3` 状态以及勾选 AER 32 位错误掩码，实时观察多字段诊断结论如何变化：

<div class="interactive-demo">
  <iframe src="../html/10.4-pcie-si-aer-sandbox.html" title="PCIe 多字段降速证据链与 AER 寄存器解码交互沙盘" loading="lazy" style="width:100%;height:780px;border:0;border-radius:8px;"></iframe>
</div>

切换预设②（Phase 3 失败）和预设③（Target Speed 主动限速）可以直接体会本节的核心纪律：两者的 `LnkSta` 都是 `8GT/s (downgraded)`，单看这一行完全分不清是 SI 故障还是 BIOS 限速，必须把 `LnkCtl2`、`LnkSta2` 和 AER 放在同一张桌子上交叉比对。

---

## <span class="blue"> AER：从硬件错误位到 Linux `aer.c` 完整闭环

> AER（Advanced Error Reporting，高级错误报告）：<BR>
> 定义在 PCIe 扩展配置空间（Extended Capability，偏移 `0x100` 以上，见 10.2）中的标准化错误收集与上报机制。它让物理层、数据链路层和事务层的硬件异常不再停留在“设备卡死/掉线”的表象，而是以精确的位掩码和设备 BDF 送达操作系统。

### 三级错误模型

PCIe 将错误按“硬件能否自愈、是否危及整条链路”分为三级，定义在 [`include/uapi/linux/pci_regs.h`](code/B-D.10.4/kernel-v6.6/include/uapi/linux/pci_regs.h){: data-code-viewer="true" data-code-title="pci_regs.h · AER 状态与掩码寄存器" data-code-path="Linux v6.6 · include/uapi/linux/pci_regs.h" data-code-lines="749-801"} 中：

| 错误级别 | 典型错误位与宏 | 硬件与系统行为 | 工程判读策略 |
|----------|----------------|----------------|--------------|
| **Correctable（可纠正）** | `PCI_ERR_COR_RCVR`（bit 0，RxErr）、`PCI_ERR_COR_BAD_TLP`（bit 6）、`PCI_ERR_COR_BAD_DLLP`（bit 7）、`PCI_ERR_COR_REP_ROLL`（bit 8） | 物理层/链路层通过 ACK/NAK 与重传自动修复，上层事务无感 | **看趋势**：偶发个位数可观察；计数持续上涨说明信道正在劣化，需在降速或宕机前介入 |
| **Uncorrectable Non-Fatal（不可纠正·非致命）** | Poisoned TLP（bit 12）、Completion Timeout（bit 14）、Unsupported Request（bit 20） | 单笔事务失败，但物理链路仍存活，不影响同主机其他设备 | **看现场**：锁定故障设备 BDF 与事务类型，内核可触发驱动错误恢复回调 |
| **Uncorrectable Fatal（不可纠正·致命）** | Data Link Protocol Error（bit 4）、Surprise Down（bit 5）、Receiver Overflow（bit 17） | 链路级完整性已破坏，设备不可靠或已离线 | **看现场并复位**：内核冻结 I/O 通道，走 `pcie_do_recovery()` 热复位槽位或下线设备 |

### 先看完整通路，再放大 Linux v6.6 `aer.c` 关键函数

当 `0000:63:00.0` 收到一个校验失败的 TLP 时，这条错误并不是由采集卡驱动自己打印的，而是沿一条标准的“设备 → Root Port → `pcieport` 中断 → 内核 AER 服务”通路送进 `dmesg` 和 `sysfs`：

```text
EP 0000:63:00.0 硬件置位 PCI_ERR_COR_STATUS bit 6（Bad TLP）
  → 发送 ERR_COR 消息 TLP 到上游 Root Port 0000:60:02.0
    → Root Port 置位 PCI_ERR_ROOT_STATUS 并记录源 BDF，触发中断
      → aer_irq() 顶半部入队 → aer_isr() 线程化底半部
        → aer_isr_one_error() → aer_process_err_devices()
          → 累加 sysfs 统计 + aer_print_error() 输出 dmesg
            → 若为 Uncorrectable，转交 pcie_do_recovery() 回调驱动 pci_error_handlers
```

逐段对照 Linux v6.6 真实源码核验这条链路：

1. **服务注册**：<BR>
   系统枚举到支持 AER 的 Root Port 时，portdrv 调用 [`aer_probe()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_probe()" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="1293-1328"}，通过 `devm_request_threaded_irq()`（第 1318～1319 行）把硬中断 `aer_irq` 和线程化处理 `aer_isr` 绑定到 Root Port 的 IRQ，随后调用 `aer_enable_rootport()` 使能上报并打印 `AER: enabled with IRQ ...`。
2. **中断采集与分发**：<BR>
   硬件报错触发 [`aer_irq()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_irq()" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="1196-1215"}，读出 `PCI_ERR_ROOT_STATUS` 与错误源 ID 压入 FIFO 后唤醒 [`aer_isr()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_isr()" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="1175-1187"}；后者经 [`aer_isr_one_error()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_isr_one_error()" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="1122-1166"} 找到下游设备，进入 [`aer_process_err_devices()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_process_err_devices()" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="1102-1115"} 读取设备 AER 状态寄存器并清零。
3. **日志解码与 sysfs 统计**：<BR>
   [`aer_print_error()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_print_error()" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="700-735"} 与 `__aer_print_error()` 查表把 32 位状态掩码翻译成层名与位名；同时，[`aer_stats_dev_attr`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/aer.c){: data-code-viewer="true" data-code-title="aer.c · aer_stats_dev_attr 宏与 sysfs 属性" data-code-path="Linux v6.6 · drivers/pci/pcie/aer.c" data-code-lines="526-561"} 宏导出 `aer_dev_correctable`、`aer_dev_nonfatal`、`aer_dev_fatal` 三个只读 sysfs 文件（末尾汇总 `TOTAL_ERR_COR`）。
4. **不可纠正错误恢复接缝**：<BR>
   若遇到 Uncorrectable 错误，AER 服务调用 [`pcie_do_recovery()`](code/B-D.10.4/kernel-v6.6/drivers/pci/pcie/err.c){: data-code-viewer="true" data-code-title="err.c · pcie_do_recovery()" data-code-path="Linux v6.6 · drivers/pci/pcie/err.c" data-code-lines="184-230"}，广播调用 10.3 中讲过的驱动 `pci_error_handlers`（`.error_detected()` → `.slot_reset()` → `.resume()`）尝试在线救活设备。

### 逐行拆解 `0000:63:00.0` 的 `dmesg` 报错

回到第五步捕获的真实格式日志：

```text
pcieport 0000:60:02.0: AER: Corrected error received: 0000:63:00.0
fpga_acq 0000:63:00.0: PCIe Bus Error: severity=Corrected, type=Data Link Layer, (Receiver ID)
fpga_acq 0000:63:00.0:   device [10ee:9034] error status/mask=00000040/0000e000
fpga_acq 0000:63:00.0:    [ 6] Bad TLP
```

四行信息的来源一一对应：

- **第 1 行**（`aer_print_port_info`）：`0000:60:02.0` 是收到错误消息的上游 Root Port，`0000:63:00.0` 是上报错误的源设备。
- **第 2 行**（`aer_print_error`）：`severity=Corrected` 表明为可纠正错误；`type=Data Link Layer` 指明错误落在数据链路层校验环节；`(Receiver ID)` 表示该设备作为接收方检出了损坏包。
- **第 3 行**：`[10ee:9034]` 为该卡的 Vendor:Device ID；`status=00000040` 即 `1 << 6`（bit 6）；`mask=0000e000` 表示 bit 13、14、15 被屏蔽不上报。
- **第 4 行**（`__aer_print_error`）：把 bit 6 查表解码为 `[ 6] Bad TLP`，对应 `PCI_ERR_COR_BAD_TLP`。

> 💡 生产环境里，定时巡检脚本只需读取 `/sys/bus/pci/devices/<BDF>/aer_dev_correctable` 的 `TOTAL_ERR_COR` 增量，就能在链路彻底降速或触发 Fatal 宕机之前提前预警信道劣化。

---

## <span class="blue"> Gen6：物理撞墙逼出的三大变革与 L0p

Gen4 到 Gen5 靠“频率翻倍”硬扛了下来，但到了 Gen6（64 GT/s），NRZ 的老路走到了物理尽头：64 GT/s 的 NRZ 意味着 32 GHz 的 Nyquist 频率，在该频段下现有常规 PCB 板材与连接器的插损失控，任何发送/接收均衡组合都补不回来。

Gen6 的设计不是并列塞进三个新名词，而是一条环环相扣的**物理与数学因果链**。

> 读图时，上半部分自左向右看四步因果推导，下半部分看 256 B FLIT 的等比字节布局与三层误码兜底。

![PCIe Gen6 三大变革物理因果链与 256 B FLIT 结构](images/10.4-pcie-gen6-flit-chain.svg)

逐环算清这笔物理与数学账：

1. **第一环：改 PAM4，频率不动但 SNR 掉约 9.5 dB**<BR>
   频率提不动，只能改调制方式。PAM4（四电平脉冲幅度调制）用 4 个离散电平在一个符号周期内编码 2 bit（`00/01/10/11`），因此 64 GT/s 只需要 **32 GBd 的符号率**（Nyquist 频率仍停留在与 Gen5 相同的 **16 GHz**），信道不必全面推倒重来。<BR>
   但代价写在小学算术里：在相同的最大信号摆幅内硬塞进 4 个电平（3 个垂直眼高），相邻电平的间距被压扁到 NRZ 的 \(\frac{1}{3}\)。换算成信噪比（SNR）损失：
   \[20\log_{10}\left(\frac{1}{3}\right) \approx -9.54~\text{dB}\]
   信噪比凭空少掉近 10 dB，热噪声与串扰更容易把符号推过判决门限，**裸误码率（FBER）从 NRZ 时代的 \(<10^{-12}\) 暴涨到 \(10^{-4}\sim 10^{-6}\) 量级**。

2. **第二环：裸误码暴涨导致重传崩溃，强制引入 FEC**<BR>
   在 NRZ 时代，每传 \(10^{12}\) bit 才偶发一次误码，靠数据链路层的 CRC 检错加 ACK/NAK 重传（10.1）几乎没有带宽代价。<BR>
   但在 \(10^{-4}\sim 10^{-6}\) 裸误码率下，每隔几千到几万字节就会出错，继续只靠链路层重传会瞬间吃光带宽。因此 Gen6 强制引入低延迟 **3 路交织前向纠错（FEC）**：接收端硬件实时把绝大多数零星误码原地修好，再配合 8 B CRC 与 FLIT 重放把残余误码率压回 \(10^{-12}\) 以下。<BR>
   代价是 FEC 编解码引入了固定纳秒级延迟，使 Gen6 的单跳链路延迟略高于 Gen5。

3. **第三环：FEC 需要固定块边界，倒逼 256 B 定长 FLIT**<BR>
   > FLIT（Flow Control Unit，流控单元）：<BR>
   > Gen6 起 PCIe 物理层与数据链路层采用的 256 字节定长传输单元（236 B TLP 载荷 + 6 B DLP 链路控制 + 8 B CRC + 6 B FEC）。原有可变长 TLP 被打包装入定长 FLIT 中传输。

   之所以废弃沿用二十年的可变长包传输，是因为轻量级 FEC 和高速交织纠错需要可预测的固定块边界；同时定长单元也简化了流控与重放逻辑（也为 10.5 的 CXL 多协议复用铺平了道路）。<BR>
   对软件工程师而言，核心结论是：**FLIT 封装完全停留在物理层与数据链路层，事务层的 TLP 语义、4 KB 配置空间、BAR 与 MSI-X 对驱动程序保持透明**（Linux v6.6 仅在 `LnkSta2` 新增 `PCI_EXP_LNKSTA2_FLIT` 标志位供观测）。

4. **L0p（Partial Width）：L0 态下动态伸缩宽度**<BR>
   > L0p：<BR>
   > Gen6 新增的动态节能机制，允许链路在保持 `L0` 正常工作态的前提下，按负载实时收窄或扩宽有效 Lane 数（例如空闲时 `x16 → x8 → x1`，负载上来再无缝扩回 `x16`），全程不中断流量，也无需退回 `Recovery` 重跑完整均衡训练。

   此前的低功耗状态（`L0s`/`L1`，见 10.1）要么全链路一起睡、要么承担微秒级唤醒延迟；L0p 首次实现了“按流量按需开关部分 Lane”，专门应对高带宽插槽在轻载时的功耗浪费。关于 Gen6 的合规测试生态与 2026 年行业落地阶段，可继续参考 B-F.16.2。

---

## <span class="blue"> 热插拔实战：`SlotCap`/`SlotSta` 分工与安全闭环

按 B-D.10 节组的热插拔分层，PRSNT#/PERST# 物理信号见 10.1，重新枚举见 10.2，驱动 `remove()` 与 `0xFFFFFFFF` 保护见 10.3。<BR>
本节聚焦系统工程师在板卡与服务器现场直接面对的实战操作与证据分工。

### 区分 `SlotCap` 与 `SlotSta`：把“能力”和“现场”分开读

调试插槽插拔问题时，必须先读上游 Root Port（本例 `0000:60:02.0`）的 Slot 寄存器，对应 [`pci_regs.h:585-630`](code/B-D.10.4/kernel-v6.6/include/uapi/linux/pci_regs.h){: data-code-viewer="true" data-code-title="pci_regs.h · PCI_EXP_SLTCAP / PCI_EXP_SLTSTA" data-code-path="Linux v6.6 · include/uapi/linux/pci_regs.h" data-code-lines="585-630"}：

| 寄存器与关键位 | 对应宏 | 回答什么问题 | 证据边界（不可替代项） |
|---|---|---|---|
| `SltCap: HotPlug+` | `PCI_EXP_SLTCAP_HPC` | 插槽硬件与固件是否声明支持原生热插拔 | 仅代表静态能力，不代表当前已插入或已上电 |
| `SltCap: PowerCtrl+` | `PCI_EXP_SLTCAP_PCP` | 插槽是否具备独立电源控制开关 | 决定软件能否通过 sysfs 安全断电 |
| `SltSta: PresDet+` | `PCI_EXP_SLTSTA_PDS` | 当前是否在位检测到设备（带外 PRSNT# 或带内链路） | **仅回答此刻在位状态**，不能代替 `pciehp` 事件日志、链路 `L0` 状态或重新枚举结果 |
| `SltSta: PresDetChanged` / `DLLStateChanged` | `PCI_EXP_SLTSTA_PDC` / `PCI_EXP_SLTSTA_DLLSC` | 是否刚刚发生插拔或数据链路激活/断开事件 | 驱动 `pciehp` 触发中断的直接依据 |

### 受控热插拔与意外移除的现场闭环

在 Linux v6.6 中，原生热插拔由 `drivers/pci/hotplug/pciehp_ctrl.c` 管理：

- **受控下电**：通过 [`pciehp_sysfs_disable_slot()`](code/B-D.10.4/kernel-v6.6/drivers/pci/hotplug/pciehp_ctrl.c){: data-code-viewer="true" data-code-title="pciehp_ctrl.c · pciehp_sysfs_disable_slot()" data-code-path="Linux v6.6 · drivers/pci/hotplug/pciehp_ctrl.c" data-code-lines="408-430"} 和 [`pciehp_disable_slot()`](code/B-D.10.4/kernel-v6.6/drivers/pci/hotplug/pciehp_ctrl.c){: data-code-viewer="true" data-code-title="pciehp_ctrl.c · pciehp_disable_slot()" data-code-path="Linux v6.6 · drivers/pci/hotplug/pciehp_ctrl.c" data-code-lines="354-367"} 顺序执行驱动解绑、总线摘除和槽位断电；
- **插入/重上电**：由 [`pciehp_enable_slot()`](code/B-D.10.4/kernel-v6.6/drivers/pci/hotplug/pciehp_ctrl.c){: data-code-viewer="true" data-code-title="pciehp_ctrl.c · pciehp_enable_slot()" data-code-path="Linux v6.6 · drivers/pci/hotplug/pciehp_ctrl.c" data-code-lines="318-335"} 反向拉起供电、训练链路并重新枚举。

??? details "🔴 向 `/sys/bus/pci/slots/<slot>/power` 写 `0` 会直接解绑该槽位全部驱动并切断供电（操作红线）"

    执行前必须满足三项前置条件：

    1. 确认目标槽位不是系统根文件系统或关键业务所在设备，且已 `umount` 或停止上层业务进程；
    2. 用 `lspci -s <RootPort> -vv` 确认 `SltCap` 具备 `HotPlug+` 与 `PowerCtrl+`；
    3. 备份关键数据。

    若写入后进程卡在 `D` 状态或 `dmesg` 报解绑超时，应立即停止拔卡并排查占用进程。

受控下电的标准验证闭环如下（假设 `0000:60:02.0` 对应槽位号 `2`）：

```bash
# 1. 下电前确认槽位映射与在位状态
cat /sys/bus/pci/slots/2/address
# 预期输出：0000:63:00

# 2. 执行受控下电（无报错输出即写入成功）
echo 0 > /sys/bus/pci/slots/2/power

# 3. 核验 dmesg 中的 pciehp 下线日志与设备节点消失
dmesg | grep -E "pciehp|0000:63:00\.0" | tail -n 5
lspci -s 0000:63:00.0
```

正常情况下，`dmesg` 会打印 `pciehp` 禁用槽位记录，随后 `lspci -s 0000:63:00.0` 返回空输出，此时才允许物理拔出采集卡。<BR>
重新插回后的恢复验收：向 `/sys/bus/pci/slots/2/power` 写 `1`（或等待硬件插入事件自动触发），再用 `lspci -s 0000:63:00.0 -vv` 与 `dmesg` 确认设备重新枚举、驱动 `probe()` 成功且 `LnkSta` 达到预期速率。

与受控热插拔相对的是**意外移除（Surprise Removal）**（如外置铜缆被碰掉、背板接触不良）：<BR>
硬件瞬间失联后，Root Port 通过 `DLLStateChanged` / `PresDetChanged` 触发 [`pciehp_handle_presence_or_link_change()`](code/B-D.10.4/kernel-v6.6/drivers/pci/hotplug/pciehp_ctrl.c){: data-code-viewer="true" data-code-title="pciehp_ctrl.c · pciehp_handle_presence_or_link_change()" data-code-path="Linux v6.6 · drivers/pci/hotplug/pciehp_ctrl.c" data-code-lines="226-265"}。<BR>
在 `pciehp` 完成摘除前的窗口期内，设备的所有 MMIO/配置读都会返回 `0xFFFFFFFF`（10.3 已详述驱动必须用 `pci_device_is_present()` 与超时保护兜底）。

在嵌入式 bring-up 现场，另一类与插拔同源的高频故障是 **PERST# 复位时序违例**：<BR>
主板电源和 100 MHz REFCLK 尚未稳定就过早释放 PERST#，或设备树 `reset-gpios` 极性与延时配反，会导致端点内部 PLL 未锁定就仓促进入训练，最终表现为冷启动偶发枚举不到设备或直接掉到 Gen1。具体时间参数（如 `T_PVPERL`、`T_PERST-CLK`）必须对照目标板卡与 CEM 规范逐项核对。

---

## <span class="blue"> 链路器件与线缆生态

当 Gen4/5/6 信号走出主板 PCB，硬件与整机架构会引入中继器件和高速铜缆。<BR>
对软件和 bring-up 工程师来说，识别链路里有没有中继器件以及它是哪一类，直接影响降速和代次上限的判断。

| 形态 | 代表器件 / 连接器 | 典型场景 | 软件与排障关注点 |
|------|-------------------|----------|------------------|
| **板级信号中继** | **Redriver** / **Retimer** | 长走线、主板到背板插损超预算补救 | `LnkCap2` 的 `Retimer+` 位可观测 Retimer 存在；Retimer 有协议代次上限 |
| **机箱内高速铜缆** | **MCIO**（SFF-TA-1016）、SlimSAS | 服务器主板直连 NVMe 背板或转接卡 | 线缆长度与弯折半径直接吃掉信道预算 |
| **机箱间短距铜缆** | **OCuLink**（SFF-8611）、外置 PCIe 线缆 | 外置扩展坞、测试夹具、短距加速卡扩展 | 接头易松动，是意外移除和 `RxErr` 暴涨的高发点 |
| **企业级存储直连** | **U.2 / U.3**（SFF-8639）、EDSFF（E1.S/E3.S） | 支持热插拔的企业级 NVMe 盘位 | 需配合背板热插拔控制器与 `pciehp` 协同 |

> Redriver（中继放大器）vs Retimer（重定时器）：<BR>
> 两者的本质区别在于**是否理解 PCIe 协议**。Redriver 是纯模拟器件，对衰减波形做模拟放大与固定均衡补偿后直接送出，不解调比特、不参与均衡训练，成本低且对协议代次无感，但无法消除累积抖动；Retimer 内部集成完整的 SerDes 收发对和时钟恢复电路，把信号完整接收、重新定时后再发出，**作为真实参与者把一条长链路切分成“RC ↔ Retimer”和“Retimer ↔ EP”两段独立跑 Phase 0～3 均衡训练**。

这个本质差异带来两条直接的工程权衡：

1. **选型代次红线**：<BR>
   一颗只支持 Gen4 的 Retimer 插在 Gen5 主板与 Gen5 网卡之间，会把整条链路钉死在 Gen4；排查降速时若两端 `LnkCap` 都是 Gen5 却只能跑 Gen4，必须检查中间背板上的 Retimer 规格。
2. **补救与改板权衡**：<BR>
   量产前若仅差几 dB 余量，Redriver 成本最低；若损耗严重超标或需要跨背板长距延伸，必须在方案阶段引入 Retimer（成本高但能把单段信道预算翻倍），避免后期被迫全板重布。

> 💡 光模块、AOC、DAC 等长距数通器件谱系（见 B-F.16.1）在 PCIe 生态中极少作为常规形态出现。<BR>
> PCIe 主战场始终在机箱内与短距铜缆互联；一旦需要跨机柜通信，主流工程路线是切到以太网，或转向 CXL 等数据中心扩展协议（见 10.5）。

---

## <span class="blue"> 本节总结

Gen4 之后的高速 PCIe 排障，本质上是把物理层不可见的信号衰减翻译成软件可读的多字段证据链。<BR>
单靠 `LnkSta` 里的 `(downgraded)` 或单看一个 `EqualizationComplete-` 都会把主动限速、对端能力差异与真实的信道超预算混为一谈；只有把两端 `LnkCap`/`LnkSta`、`LnkCap2`/`LnkCtl2`、`LnkSta2` 均衡四位、AER sysfs 趋势与 `dmesg` 报错拼在一起，才能把故障准确收敛到具体方向和物理部件。

Gen6 的三大变革同样遵循因果而非堆砌：64 GT/s NRZ 撞上 32 GHz 信道损耗墙，迫使调制转向 PAM4；PAM4 损失约 9.5 dB 信噪比把裸误码率推高到 \(10^{-4}\sim 10^{-6}\)，迫使协议引入强制 FEC；而 FEC 对固定纠错块的需求最终落成 256 B 定长 FLIT。<BR>
好消息是，这一整套物理与链路层重构依然被封装在事务层之下，既有 PCIe 驱动模型得以平滑延续。

### 速查表

| 主题 | 核心判据与工程落点 |
|---|---|
| 代次分水岭 | Gen3 赢在 128b/130b 编码；Gen4（8 GHz）/Gen5（16 GHz）纯提频逼近 PCB 插损极限；Gen6 换赛道 |
| 均衡四阶段 | Phase 0 初始 Preset → Phase 1 粗调 RX → Phase 2 调 RC TX（下行）→ Phase 3 调 EP TX（上行） |
| 五源降速取证 | 两端 `LnkCap`/`LnkSta` → `LnkCap2`/`LnkCtl2` 排限速 → `LnkSta2` 定 Phase → `aer_dev_correctable` → `dmesg` |
| AER 判读纪律 | Corrected 看 sysfs 增长趋势预警；Uncorrectable 看 `dmesg` 现场 BDF 与位号，经 `pcie_do_recovery()` 恢复 |
| Gen6 因果链 | PAM4（32 GBd，SNR -9.54 dB）→ 裸误码暴涨倒逼 3 路交织 FEC → 256 B 定长 FLIT（上层软件透明）+ L0p 动态缩宽 |
| 热插拔证据分工 | `SltCap` 看静态能力（`HPC`/`PCP`）；`SltSta` 看当前在位（`PDS`）与变化标志（`PDC`/`DLLSC`），不可替代 `pciehp` 与枚举核验 |
| Redriver vs Retimer | Redriver 模拟放大无协议感知；Retimer 数字重定时、分段参与均衡训练，受协议代次上限约束 |

### 本节自查

??? details "Q1：Gen3、Gen4、Gen5 共享同一套 128b/130b 编码，为什么到 Gen4 才让信号完整性成为日常排障重点？"
    因为 Gen3 到 Gen4/5 没有新的编码红利，完全靠把符号率和 Nyquist 频率翻倍（4 GHz → 8 GHz → 16 GHz）换取带宽。<BR>
    PCB 介质损耗与铜箔趋肤效应随频率陡升，Gen4 规范约 28 dB 的端到端插损预算扣除芯片封装和连接器后，留给普通 FR4 走线的长度只剩约 20 cm 左右，信道余量大幅收窄，均衡训练失败与误码因此高频浮现。

??? details "Q2：只看到 `LnkSta: Speed 8GT/s (downgraded)`，能直接判定主板走线插损超标吗？为什么？"
    不能。`downgraded` 只是 `pciutils` 对比本端 `LnkSta < LnkCap` 给出的提示。<BR>
    至少还有三种非 SI 原因会造成同样现象：对端端口能力本身只有 Gen3、BIOS/软件把 `LnkCtl2` 的 `Target Link Speed` 限制在 8 GT/s，或链路处于节能降速状态。必须先核对两端 `LnkCap` 与 `LnkCtl2`，再看 `LnkSta2` 的 Phase 位和 AER 计数才能定性。

??? details "Q3：在本例 `0000:63:00.0` 中，`LnkSta2` 显示 `EqualizationPhase1+ EqualizationPhase2+ EqualizationPhase3-`，说明哪个方向的物理信道有问题？"
    说明**上行方向（Endpoint 采集卡 TX → 主板 Root Port RX）**信道质量不达标。<BR>
    Phase 2 是 EP 评估 RC 发来的信号并调 RC TX（下行），已经通过；Phase 3 是 RC 评估 EP 发来的信号并调 EP TX（上行），卡死在这一步说明采集卡发往主板这一路的眼图始终无法收敛。

??? details "Q4：为什么 Gen6 改用 PAM4 调制后，必须同步引入强制 FEC 和 256 B 定长 FLIT？"
    PAM4 在相同电压摆幅内塞入 4 个电平，相邻电平间距缩至 NRZ 的 1/3，信噪比损失约 \(20\log_{10}(1/3)\approx 9.54~\text{dB}\)，导致裸误码率恶化到 \(10^{-4}\sim 10^{-6}\) 量级。<BR>
    这个误码率下仅靠数据链路层重传会吃光带宽，因此必须强制上 FEC 实时纠错；而轻量级高速 FEC 与交织校验要求固定长度的纠错块边界，最终倒逼协议用 256 B 定长 FLIT 替代可变长 TLP 封装。

??? details "Q5：运维巡检发现某设备 `aer_dev_correctable` 里 `RxErr` 和 `BadTLP` 每天都在稳步上涨，但业务暂时没报错，应该怎么处理？"
    应按“Corrected 看趋势”的原则提前介入排障，不能等业务中断。<BR>
    Correctable 错误虽然由物理层/链路层重传兜住了，没有立刻向上层抛异常，但持续增长表明信道余量已在临界点，后续随着温度升高或板卡老化随时可能触发降速甚至 Uncorrectable Fatal 掉线。应立即结合 `LnkSta`/`LnkSta2` 检查接触、散热、供电纹波和信道预算。

??? details "Q6：调试热插拔时，`SltSta` 里的 `PresDet+` 已经置位，为什么还不能直接断定设备可以正常读写？"
    `PresDet+`（`PCI_EXP_SLTSTA_PDS`）只反映槽位当前检测到了物理在位信号（可能来自 PRSNT# 或带内状态）。<BR>
    它既不保证插槽供电和 PERST# 时序已走完，也不保证 LTSSM 已训练到 `L0`、内核 `pciehp` 已完成总线重新枚举和 BAR 分配，更不代表设备驱动已成功 `probe()`。必须结合 `dmesg` 的 `pciehp` 日志与 `lspci` 枚举结果交叉确认。

继续阅读：[B-D.10.5 CXL 与 PCIe 生态扩展](B-D.10.5_CXL与PCIe生态扩展.md)（物理层底层原理回查 B-F.16.1，Gen4/5/6 行业阶段与合规生态见 B-F.16.2）。
