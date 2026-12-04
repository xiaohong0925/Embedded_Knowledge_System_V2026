# B-D.10.2 PCIe 枚举与配置空间：配置访问与总线扫描

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：20 分钟

## <span class="blue"> 本节导读

10.1 的事务页读取了 NVMe 的 VS 寄存器，真实 NVMe 页又完成了一笔 4 KB 读取；这些操作都要求系统先找到这块 SSD。本页先回答这条前提链的前半段：**一次配置读怎样到达指定 Function，Linux 又怎样沿桥发现整棵总线树？**

主实例继续使用 10.1 的教学拓扑：Root Port 为 `0000:60:01.2`，NVMe Endpoint 为 `0000:62:00.0`。本组教学构造不绑定真实板卡，NVMe 的 Vendor ID／Device ID 为 `0x1234／0x5678`；BAR0 的资源需求与分配结果留到下一页。

本页覆盖：

- Domain:BDF 与 ECAM、
- 配置事务的正常往返、
- Type 0／1 配置请求的路由、
- Linux v6.6 的深度优先扫描，
- 以及设备对象从发现到允许驱动匹配的三个时点。

---

## <span class="blue"> 先把配置访问送到正确的 Function

链路进入 L0，只说明 RC 与 Endpoint 可以交换数据包。<BR>
系统还需要一种统一入口，逐个询问“你是谁、采用哪种 Header、需要哪些资源”。这个入口就是每个 Function 的配置空间。

> Function（功能）：PCIe 设备中拥有独立配置空间、独立 BDF 和独立驱动绑定关系的功能单元。一块单功能 NVMe SSD 通常只看到 Function 0；多功能设备则可以在同一 Device 下暴露多个 Function。

<!-- -->

> 枚举（Enumeration）：固件或操作系统发现总线树中的 Function，配置总线号、桥窗口和 BAR 等资源，并建立相应软件对象的过程。它不是设备驱动初始化，也不等于 NVMe 队列已经建立。

### 用 Domain:BDF 说出要读哪一个 Function

本节开头说系统要逐个询问每个 Function 的配置空间。问之前得先说清楚问的是哪一个，这个坐标就是 Domain:BDF。10.1 的[事务与软件模型](B-D.10.1_PCIe基础与物理层_transaction.md)已经用它定位过 `0000:62:00.0`，这里把三段编号展开，因为紧接着的 ECAM 会把它们拼进一个地址。

BDF（Bus:Device.Function）由三段编号组成，一次配置访问就靠这三段选中总线、设备和功能：

```text
Bus      8 位：目标总线号（0～255）
Device   5 位：该总线上的设备号（0～31）
Function 3 位：该设备中的功能号（0～7）
```

把主实例拆开：`0000:62:00.0` 中，`62:00.0` 是 BDF，前面的 `0000` 是 PCI Domain。<br>
Domain 区分不同的 PCI 主桥域。另取一个**对照实例** `e3:00.0` 说明原因：它只给出 BDF、不带 Domain，多 Domain 系统里 `0000:e3:00.0` 和 `0001:e3:00.0` 可能同时存在，单靠这三段编号无法唯一选中设备。第三页“实机对照：多 Domain 机器上先修正选择器”记录的两台同名 SATA 设备就是这个情况；`e3` 只用于对照，不是主实例的继续。

主实例的普通 PCIe Endpoint 位于点对点链路下游，Device 号为 0 很常见，但不是“所有 PCIe 设备恒为 0”的规则：Root Port、Root Complex 集成设备以及采用扩展功能编号的设备都可能出现其他编号。<BR>
更重要的是，BDF 是系统分配和路由的结果，不是烧在芯片里的身份。重新枚举或更换拓扑后它可能变化，因此不能把它当成 MAC 地址那样的永久硬件序列号。

### ECAM 把配置访问变成一次地址访问

CPU 只会执行普通的内存读写指令，不能直接发出一个“配置请求”。要让前面 BDF 的三段编号变成一次真实访问，需要一段专门的物理地址窗口：软件按约定把 Bus、Device、Function 和寄存器偏移拼成窗口内偏移，对这个地址做一次普通读写，由主桥和 RC 把它翻译成配置事务，送到目标 Function。ECAM（Enhanced Configuration Access Mechanism，增强配置访问机制）就是这种编码与转换机制，主控驱动提供窗口和访问操作，操作系统因此能用同一套内存访问遍历所有 Function。

位段可以从这三段编号推出来。Linux v6.6 的 `include/uapi/linux/pci_regs.h` 把 PCIe 配置空间定义为 `PCI_CFG_SPACE_EXP_SIZE 4096` 字节，一个 Function 占 4 KB，所以低 12 位留给寄存器偏移；Function 3 位（8 个）占 bits [14:12]，Device 5 位（32 个）占 bits [19:15]，Bus 8 位（256 条）占 bits [27:20]。按这个标准 ECAM 布局，窗口内偏移写成一个式子是：

```text
偏移 = (Bus << 20) | (Device << 15) | (Function << 12) | 寄存器偏移
```

以 AMD PG194 给出的 ECAM 布局为例，地址位段包含 Bus、Device、Function、Extended Register Number 和 Register Number，与上式划分一致。把主实例代进去算一次：读 `62:00.0` 的 Vendor ID（寄存器偏移 `0x00`），Bus 为 `0x62`，Device 和 Function 都是 0。

```text
Bus 0x62 << 20   = 0x06200000
Device 0 << 15   = 0
Function 0 << 12 = 0
寄存器偏移 0x00  = 0
窗口内偏移       = 0x06200000
访问地址         = 窗口基地址 + 0x06200000
```

Bus 编号每加 1，地址就跳过 1 MiB，这正是 `Bus << 20` 的含义。

**窗口基地址不由 BDF 决定**：它由平台和主桥给出，固件在启动阶段把这段窗口登记好供操作系统取用，具体形式随平台而变（例如 ACPI MCFG 表，或设备树主控用 `ranges` 描述的地址转换，下一页的资源分配部分会展开）。Domain 也不在这个位段里，多 Domain 系统由各自的主桥及配置访问接口区分，前面 `e3:00.0` 那个对照实例无法唯一选中设备正是这个原因。上式是标准布局下的教学推演，不是某个平台的固定物理地址；具体窗口基地址、Domain 与主桥的对应关系及主控细节仍以目标 SoC 手册为准。本项目 `help-docs/kernel-src-v6.6/` 未收录 ECAM 主控实现，内核侧配置访问怎样落到具体窗口未逐行核验。

下图把刚才这笔地址访问放进完整往返，按“软件输入→主控与 RC→目标 Function”阅读。<BR>
左侧是拼好偏移的 BDF 与寄存器地址，中间是主控配置窗口及 Root Port 路由，右侧才是目标 Function 的配置空间；回程由 Completion 把身份值带回。

![ECAM 将 Domain:BDF 和配置偏移定位到目标 Function，并经 Completion 返回身份值](svg/10.2-pcie-ecam-mapping.svg)

刚才算出的“窗口基地址 + 0x06200000”这笔访问，在软件侧对应的完整调用路径是：

```text
PCI Core 调用 pci_bus_read_config_dword(bus, devfn, PCI_VENDOR_ID, ...)
→ 经该 pci_bus 的配置操作进入主控驱动
→ 主控通过 ECAM 或平台等效机制向 RC 发起配置访问
→ Root Port 把请求送到 62:00.0
→ NVMe 返回携带 Vendor ID／Device ID 的 Completion
→ RC 把状态和 0x56781234 交回 PCI Core
```

这条链中的 `bus` 表示当前总线对象，`devfn` 是把 Device 和 Function 打包后的参数，`PCI_VENDOR_ID` 则给出配置偏移 `0x00`；`pci_bus` 对象在下面四类对象里展开。`0x56781234` 是一个 32 位配置 DWORD（Double Word，4 字节）的组合值：低 16 位是 Vendor ID `0x1234`，高 16 位是 Device ID `0x5678`。配置读与 10.1 事务页的 Memory Read 都返回 Completion，但目标分别是配置空间和 BAR 内存窗口，不能混成同一笔 VS 读取。

配置请求还分 Type 0 和 Type 1。它们描述**事务怎样向下游路由**，与下一页的 Type 0／1 Header 布局不是同一个分类。桥配置中的 Secondary Bus Number 是直接下游总线号，Subordinate Bus Number 是该桥整个下游子树中的最大总线号；本例没有更深总线，因此两者最终都是 `0x62`。

| 当前判断 | 桥的动作 |
|---|---|
| 访问本桥自身或当前侧对象 | 按主控实现处理，不应一概写成“线上必有一个 Type 0 包” |
| Type 1 请求的目标 Bus 等于 Secondary Bus | 向下游转成 Type 0，访问直接挂在这条下游总线上的 Function |
| 目标 Bus 大于 Secondary 且不超过 Subordinate | 继续按 Type 1 向下游转发，由更深的桥判断 |
| 目标 Bus 不在 Secondary～Subordinate 范围内 | 该桥不转发这笔请求 |

所以，Root Port `60:01.2` 的 Secondary 为 `0x62` 时，访问 `62:00.0` 会在它的下游转成 Type 0；访问更下游的 Bus 则不能在第一层就全部转成 Type 0。这个转发规则可由 [AMD PG194 的 ECAM 说明](https://docs.amd.com/r/en-US/pg194-axi-bridge-pcie-gen3/Enhanced-Configuration-Access-Memory-Map){: target="_blank" rel="noopener noreferrer"}和 [TI PCI2250 手册第 3.3 节](https://www.ti.com/lit/gpn/PCI2250){: target="_blank" rel="noopener noreferrer"}交叉核对。

> ⚠️ 无 Function 应答时，软件经常观察到全 1，例如 32 位读取得到 `0xFFFFFFFF`。这不是“PCIe 差分线被上拉电阻拉高”，而是 RC／Host Bridge 对 Unsupported Request、无响应或访问错误等情形采用的返回约定之一。Linux v6.6 的 `include/linux/pci.h` 也明确提醒：无响应设备通常返回全 1，但成功读取也可能遇到全 1，需要结合返回状态和其他信息判断。因此，`Vendor ID＝0xFFFF` 可以说明没有发现有效身份，不能单独证明只是接触不良，更不能直接排除时钟、复位、链路、地址窗口或主控配置问题。

---

## <span class="blue"> Linux 怎样把扫描变成一棵总线树

配置访问解决了“怎样读一个位置”，枚举还要决定“按什么顺序读、发现桥以后怎样继续”。Linux v6.6 的主控通用入口是 `pci_host_probe()`。扫描和资源处理主要位于 `drivers/pci/probe.c`，最后的设备发布位于 `drivers/pci/bus.c`。

[10.1 物理层页](B-D.10.1_PCIe基础与物理层.md)画过一棵树：`+-[0000:60]` 下面挂着 `01.2`，再往下是 `[62]` 总线上的 `00.0`，并写明“缩进和总线号属于枚举结果，B-D.10.2 会解释它们如何产生”。本页接这个承诺：Linux 沿桥递归扫描，产物是 `pci_bus`、`pci_dev` 这些内核对象，那棵树的父子关系和总线号就在这一步产生。<BR>
BDF 是扫描时用来定位每个位置的地址，不是扫描生成的结果；`lspci -tv` 是用户态只读查看工具，展示已经存在的树，不参与扫描，也不触发枚举。想在目标机上看见这棵树，用第三页的只读工具核对。

首读先沿树的生长记住四个阶段；后面的主实例会沿同一顺序把每个位置走一遍：

```text
准备 pci_host_bridge，取得配置访问操作和资源窗口
→ 扫描当前总线，为发现的 Function 建立 pci_dev
→ 发现桥后建立或校正总线范围，递归扫描下游
→ 处理尚未分配的资源，通过 pci_bus_add_devices() 发布设备
```

这条路径上有四类对象，职责不能混在一起：

- `pci_host_bridge`：主桥对象，保存配置访问操作、可用总线号和地址窗口等主控信息；
- `pci_bus`：一条逻辑总线及其父子关系，Root Port 或 Switch 端口下面可以出现新的子总线；
- `pci_dev`：一个已发现 Function 的内核对象，保存身份、Header 类型、资源和能力等信息；
- `struct resource`：一个地址窗口在内核资源树中的记录，保存起止地址和属性，不是 BAR 寄存器本身的替代品。

设备对象从发现到允许驱动匹配要经历三个时点：

1. `pci_scan_device()` 分配并初始化 `pci_dev`；
2. `pci_device_add()` 初始化 Capability 并调用 `device_add()`，但 `dev->match_driver` 仍为 false；
3. 整棵总线树扫描和资源处理后，`pci_bus_add_devices()` 创建 PCI 相关 sysfs 文件，并调用 `device_attach()` 尝试匹配驱动。

不同主控的调用入口和固件分工可以不同，但“加入通用设备模型”和“允许驱动匹配”仍是两个不同时点。

读下图时先看左侧对象关系：主桥提供根总线，Root Port 引出下游总线，NVMe 对应 `pci_dev` 和 BAR 资源记录。再看右侧三个时点，注意 `match_driver=false` 位于加入设备模型阶段，只有资源处理后的发布阶段才调用 `device_attach()`。

![Linux 扫描中的 pci_host_bridge、pci_bus、pci_dev、struct resource 关系及设备发布的三个时点](svg/10.2-pcie-linux-objects.svg)

这张图把对象关系和时间顺序放在一起，但文字中的职责定义仍是完整依据；完整函数名链继续保留在下面的展开区回查。

??? details "源码路径回查：从 pci_host_probe() 到设备发布"

    ```text
    主控驱动准备 pci_host_bridge
    → pci_host_probe()
       → pci_scan_root_bus_bridge()
          → pci_scan_child_bus()
             → pci_scan_child_bus_extend()
                → pci_scan_slot()
                   → pci_scan_single_device()
                      → pci_scan_device()
                         → 读取 Vendor ID／Device ID
                         → 分配 pci_dev
                         → pci_setup_device() 读取 Header、Class、BAR 等信息
                      → pci_device_add()
                         → pci_init_capabilities() 初始化 Capability
                         → device_add() 加入通用设备模型，但暂不允许驱动匹配
                → 对发现的桥调用 pci_scan_bridge_extend()
                   → 建立或校正 Secondary／Subordinate
                   → 递归扫描桥的下游总线
       → 处理尚未分配的资源
       → pci_bus_add_devices()
          → 创建 PCI 相关 sysfs 文件并尝试驱动匹配
    ```

### 沿主实例走一次正常扫描

1. **建立根总线。** 主控驱动提供根总线 `0000:60`、配置访问操作和可用资源窗口。链路训练已经完成，但此时还没有可供 NVMe 驱动使用的 `pci_dev`。
2. **发现 Root Port。** 扫描根总线上的 `01.2`，读到有效 ID；Header Type 低 7 位为 1，说明它采用桥布局，需要继续处理下游。
3. **建立下游总线。** 若固件配置有效，Linux 可以保留既有总线号；若未配置或配置失效，则在可用范围内分配。本例最终结果为 Primary `0x60`、Secondary `0x62`、Subordinate `0x62`。
4. **发现 NVMe。** 递归进入 Bus `0x62`，读取 `00.0` 的 ID，再读到 Type 0 Header 和 Class Code `0x010802`。内核分配 `pci_dev`，由 `pci_setup_device()` 读取六个 BAR 槽位，再由 `pci_device_add()` 初始化 Capability 并加入通用设备模型。此时设备对象已经建立，资源处理和驱动匹配尚未完成。
5. **回填桥的范围。** 这条直连分支没有更深总线，Subordinate 最终等于 Secondary，即 `0x62`。以后访问 Bus `0x62` 时，这个范围参与配置请求转发判断。
6. **处理资源并允许驱动匹配。** 系统保留有效的固件分配，或为尚未分配的 BAR 和桥窗口寻找空间，最后通过 `pci_bus_add_devices()` 创建 PCI 相关 sysfs 文件并尝试驱动匹配。NVMe 驱动的 `probe()` 属于 B-D.10.3，不在本组三页中展开。

这 6 步走完，10.1 那棵树在软件里才真正存在：`0000:60` 是根总线，`01.2` 是它的下游桥，`[62]` 是这次分配的下游总线号，`00.0` 是挂在上面的 NVMe。它也把上面的三个时点落到了具体位置：第 4 步发现设备、建立 `pci_dev` 并加入设备模型，第 6 步才允许驱动匹配。

如果有多个桥，Linux 会先沿当前桥的分支完成下游扫描，再处理下一座兄弟桥；这就是本节所说的深度优先顺序。`pci_scan_bridge_extend()` 还区分已配置桥和需要重新配置的桥，并为支持热插拔的桥考虑可用总线号，实际实现不是“每次从 Bus 0 开始，遇到设备就机械加 1”。

本例的 `0x60／0x62` 也只是分配结果，不是枚举必须从这两个数字开始。

---

## <span class="blue"> 本节总结

配置访问把“链路能传包”变成“软件能读取指定 Function”：Domain:BDF 选中目标，ECAM 或平台等效机制发起访问，桥再按 Secondary／Subordinate 范围转发。Linux 沿同一套配置读递归发现桥和设备，先建立对象与资源记录，资源处理后才允许驱动匹配。

### 速查表

| 对象 | 本页应记住的含义 |
|---|---|
| Domain:BDF | Domain 区分主桥域，BDF 定位 Bus／Device／Function；不是永久设备序列号 |
| ECAM | 把目标 Function 和寄存器偏移编码到配置访问窗口 |
| Type 0／1 事务 | 配置请求的路由类型；目标等于 Secondary 才在该桥下游转成 Type 0 |
| Linux 扫描 | 准备主桥→扫描并建立设备对象→递归处理桥→处理资源→允许驱动匹配 |
| `pci_bus`／`pci_dev` | 分别表示逻辑总线和一个已发现 Function 的内核对象 |
| 全 1 返回 | 可能来自无响应或访问错误，不是差分线上拉，也不是唯一根因 |

### 本节自查

??? details "Q1. 为什么在多 Domain 主机上，`lspci -s e3:00.0` 可能不是唯一设备选择？"
    `e3:00.0` 只给出 Bus、Device、Function，没有限定 Domain。若 `0000:e3:00.0` 和 `0001:e3:00.0` 同时存在，选择器可以同时命中两者。应使用完整 Domain:BDF，并可用 `-D` 让输出始终显示 Domain。

??? details "Q2. Root Port 收到目标 Bus 为 Subordinate 范围内、但不等于 Secondary 的 Type 1 请求时，应该怎样处理？"
    继续按 Type 1 向下游转发，由更深的桥继续判断。只有目标 Bus 等于该桥的 Secondary 时，才在它的下游转成 Type 0。目标不在 Secondary～Subordinate 内则不应由该桥转发。

??? details "Q3. `pci_dev` 已调用 `device_add()`，是否表示 NVMe 驱动已经可以开始 `probe()`？"
    不表示。加入通用设备模型和允许驱动匹配是两个时点；本页路径中，`match_driver` 仍为 false。要等整棵总线树扫描和资源处理后，`pci_bus_add_devices()` 才通过 `device_attach()` 尝试匹配驱动。

继续阅读：[配置空间与资源分配](B-D.10.2_PCIe枚举与配置空间_resources.md)，看这些已发现的对象怎样从配置字段取得身份、能力和 BAR 窗口。
