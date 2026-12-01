# B-D.10.2 PCIe 枚举与配置空间

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：45 分钟

## <span class="blue"> 本节导读

10.1 的事务页读取了 NVMe 的 VS 寄存器，随后真实 NVMe 页又完成了一笔 4 KB 读取；这些操作都有两个共同前提：软件怎样找到这块 SSD，`BAR0＋0x08` 又凭什么对应一个可以访问的地址。本节沿同一条 Gen4 RC—NVMe 链路回到这两个前提，回答：**系统怎样发现这个 Function，并为它分配软件可用的资源？**

主实例继续使用 10.1 的教学拓扑：Root Port 为 `0000:60:01.2`，NVMe Endpoint 为 `0000:62:00.0`。本节进一步作一组**教学构造**，不绑定真实板卡：NVMe 的 Vendor ID／Device ID 为 `0x1234／0x5678`，BAR0 申请 16 KB、64 位、non-prefetchable 内存窗口，最后分到 PCI 域地址 `0x00000000f4000000`。因此，10.1 的 VS 读取地址就是 `0xf4000000＋0x08＝0xf4000008`。

这些数值用于让每一步都有可核对的输入和输出，不是实机读取结果。文末另用项目保存的实机 `lspci` 记录说明多 Domain 选择和证据边界，两种材料不会混成同一台设备。

本节覆盖：Domain:BDF 与 ECAM、配置事务的正常往返、Linux v6.6 的深度优先扫描、Type 0／1 Header、BAR 大小探测与资源写回、Capability 遍历、MSI／MSI-X 的配置面，以及 `lspci`、sysfs、`setpci` 的只读交叉验证。

---

## <span class="blue"> 先把配置访问送到正确的 Function

链路进入 L0，只说明 RC 与 Endpoint 可以交换数据包。系统还需要一种统一入口，逐个询问“你是谁、采用哪种 Header、需要哪些资源”。这个入口就是每个 Function 的配置空间。

> Function（功能）：PCIe 设备中拥有独立配置空间、独立 BDF 和独立驱动绑定关系的功能单元。一块单功能 NVMe SSD 通常只看到 Function 0；多功能设备则可以在同一 Device 下暴露多个 Function。

<!-- -->

> 枚举（Enumeration）：固件或操作系统发现总线树中的 Function，配置总线号、桥窗口和 BAR 等资源，并建立相应软件对象的过程。它不是设备驱动初始化，也不等于 NVMe 队列已经建立。

### Domain:BDF 是软件定位地址，不是 MAC 式的永久身份

BDF（Bus:Device.Function）把一次访问定位到总线、设备和功能：

```text
Bus      8 位：目标总线号
Device   5 位：该总线上的设备号
Function 3 位：该设备中的功能号
```

`0000:62:00.0` 中，`62:00.0` 是 BDF，前面的 `0000` 是 PCI Domain。Domain 用来区分不同的 PCI 主桥域；多 Domain 系统里，仅凭 `e3:00.0` 可能同时选中两台设备。

主实例的普通 PCIe Endpoint 位于点对点链路下游，Device 号为 0 很常见，但不是“所有 PCIe 设备恒为 0”的规则。Root Port、Root Complex 集成设备以及采用扩展功能编号的设备都可能出现其他编号。BDF 还是系统分配和路由的结果，重新枚举或更换拓扑后不能把它当作永久硬件序列号。

### ECAM 把配置访问变成一次地址访问

> ECAM（Enhanced Configuration Access Mechanism，增强配置访问机制）：把 Bus、Device、Function 和配置寄存器偏移编码为配置窗口内偏移的访问方式。Domain 由相应主桥及其配置访问接口确定，不是窗口内统一存在的地址位段。主控驱动提供配置窗口及访问操作，CPU 对窗口的读写由 RC 转换成相应配置事务。

以 AMD PG194 给出的 ECAM 布局为例，地址位段包含 Bus、Device、Function、Extended Register Number 和 Register Number。具体窗口基地址、Domain 与主桥的对应关系及主控细节仍以目标 SoC 手册为准，不能把这个例子直接当成所有平台的固定物理地址。

下图按“软件输入→主控与 RC→目标 Function”阅读。左侧是 BDF 和配置偏移，中间是主控配置窗口及 Root Port 路由，右侧才是目标 Function 的配置空间；回程由 Completion 把身份值带回。它把配置窗口位置与 BAR 地址分开，不要求读者凭函数名空想空间关系。

![ECAM 将 Domain:BDF 和配置偏移定位到目标 Function，并经 Completion 返回身份值](svg/10.2-pcie-ecam-mapping.svg)

对主实例执行一次 Vendor ID／Device ID 读取，完整路径是：

```text
PCI Core 调用 pci_bus_read_config_dword(bus, devfn, PCI_VENDOR_ID, ...)
→ 经该 pci_bus 的配置操作进入主控驱动
→ 主控通过 ECAM 或平台等效机制向 RC 发起配置访问
→ Root Port 把请求送到 62:00.0
→ NVMe 返回携带 Vendor ID／Device ID 的 Completion
→ RC 把状态和 0x56781234 交回 PCI Core
```

这条链中的 `bus` 表示当前总线对象，`devfn` 是把 Device 和 Function 打包后的参数，`PCI_VENDOR_ID` 则给出配置偏移 `0x00`；`pci_bus` 对象在下一节展开。`0x56781234` 是一个 32 位配置 DWORD（Double Word，4 字节）的组合值：低 16 位是 Vendor ID `0x1234`，高 16 位是 Device ID `0x5678`。配置读与 10.1 事务页的 Memory Read 都返回 Completion，但目标分别是配置空间和 BAR 内存窗口，不能混成同一笔 VS 读取。

配置请求还分 Type 0 和 Type 1。它们描述**事务怎样向下游路由**，与后面的 Type 0／1 Header 布局不是同一个分类。桥配置中的 Secondary Bus Number 是直接下游总线号，Subordinate Bus Number 是该桥整个下游子树中的最大总线号；本例没有更深总线，因此两者最终都是 `0x62`。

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

首读先记住四个阶段；后面的主实例会沿同一顺序展开：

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
6. **处理资源并允许驱动匹配。** 系统保留有效的固件分配，或为尚未分配的 BAR 和桥窗口寻找空间，最后通过 `pci_bus_add_devices()` 创建 PCI 相关 sysfs 文件并尝试驱动匹配。NVMe 驱动的 `probe()` 属于下一页。

如果有多个桥，Linux 会先沿当前桥的分支完成下游扫描，再处理下一座兄弟桥；这就是本节所说的深度优先顺序。`pci_scan_bridge_extend()` 还区分已配置桥和需要重新配置的桥，并为支持热插拔的桥考虑可用总线号，实际实现不是“每次从 Bus 0 开始，遇到设备就机械加 1”。

本例的 `0x60／0x62` 也只是分配结果，不是枚举必须从这两个数字开始。

---

## <span class="blue"> 配置空间把身份、资源和能力放在哪里

每个 PCIe Function 可拥有 4 KB 配置空间。前 256 字节保留传统 PCI 布局，其中前 64 字节是标准 Header；`0x40～0xff` 可挂传统 Capability 链表；`0x100～0xfff` 用于 Extended Capability。Linux v6.6 的 `include/uapi/linux/pci_regs.h` 对这些长度、偏移和字段宏给出了统一定义。

读下图时，先看顶部三个地址区间，再看底部两种 Header 的相同起点和不同职责。图中只列本页要跟随的字段，保留区和其他寄存器没有因此被删除或改写。

![PCIe 4 KB 配置空间及 Type 0 和 Type 1 Header 的关键字段对照](svg/10.2-pcie-config-space.svg)

主实例的 NVMe 使用 Type 0 Header，几个字段直接回答枚举要解决的问题：

| 偏移 | 字段 | 本例中的作用 |
|---|---|---|
| `0x00／0x02` | Vendor ID／Device ID | 报告设备身份；本例分别为 `0x1234／0x5678` |
| `0x04` | Command | bit 0 允许 I/O 空间响应，bit 1 允许 Memory 空间响应，bit 2 允许 Bus Master；三者职责不同 |
| `0x06` | Status | bit 4 表示存在传统 Capability 链表，bit 3 记录中断状态；不能把状态位当成使能位 |
| `0x08～0x0b` | Revision ID／Class Code | Class Code 由 Base Class、Sub-Class、Programming Interface 组成；本例 `0x010802` 表示 NVMe 编程接口类别 |
| `0x0e` | Header Type | bit 7 是多功能标志，低 7 位为 0 表示 Type 0、为 1 表示 Type 1 |
| `0x10～0x24` | BAR0～BAR5 | 六个 32 位槽位；64 位 BAR 会占用相邻两个槽位 |
| `0x2c～0x2f` | Subsystem Vendor／Device ID | 进一步区分具体板卡或子系统身份 |
| `0x34` | Capabilities Pointer | 指向第一个传统 Capability 的字节偏移 |
| `0x3c／0x3d` | Interrupt Line／Pin | 提供传统 INTx 兼容信息，不能据此判断当前实际使用 MSI 还是 MSI-X |

Root Port 和 Switch 端口使用 Type 1 Header。它们仍有 ID、Command、Status 等公共字段，但只保留两个普通 BAR 槽位，并用 `0x18～0x1a` 和后续窗口寄存器描述下游。Header Type 为 1 不等于“这个设备正在发送 Type 1 Configuration TLP”；前者是布局，后者是事务类型。

### PCI 软件兼容不等于旧驱动可以驱动任意新设备

PCIe 保留了 PCI 的发现与配置模型：设备仍通过总线、设备、功能号寻址，配置空间中仍有 BAR 等标准结构，操作系统仍能用相似的机制发现设备并分配资源。

配置空间的兼容布局也有明确边界：PCI 时代的标准配置空间为 256 字节，PCIe 保留前 256 字节的兼容布局，同时把可寻址配置空间扩展为 4 KB，以容纳 PCIe 扩展能力。

这种兼容回答的是“系统软件能否沿用发现与配置模型”，不是“任意旧设备驱动能否操作任意新硬件”。设备驱动仍然依赖：

- 厂商 ID／设备 ID（Vendor ID／Device ID）等身份匹配；
- 设备自己的寄存器、队列和命令接口；
- 驱动对该接口版本和硬件行为的支持。

一块 2003 年的 PCI 网卡与一块当代 PCIe 网卡可以拥有相似的总线配置模型，却不需要拥有相同的设备接口。因此，旧驱动只有在目标硬件本来就是它所支持的设备或兼容设备时才可能继续工作，不能把总线兼容扩大成设备兼容。

> 💡 `lspci` 的厂商和设备名称不是配置空间里的字符串。配置空间提供 ID，pciutils 再结合 `pci.ids` 等数据库解码名称；`Kernel driver in use`、NUMA node 和 IOMMU group 则来自操作系统。把这些字段都写成“直接读自配置空间”会掩盖证据来源。

### Capability 是可选能力的可遍历组织方式

传统 Capability 节点的前两个字节分别是 8 位 Capability ID 和 8 位 Next Pointer。遍历前先检查 Status bit 4，再从 `0x34` 取得首节点偏移；每个 Next Pointer 指向下一节点，0 表示结束。节点长度随能力类型变化，不能假定所有节点都一样长。

本例构造的传统链为：

```text
Status.Cap＝1
0x34 → 0x40：Power Management，ID＝0x01，Next＝0x50
0x50 → MSI-X，ID＝0x11，Next＝0x70
0x70 → PCI Express，ID＝0x10，Next＝0x00
```

`0x100` 起是另一套 Extended Capability 组织方式：首 DWORD 中含 16 位 ID、4 位版本号和指向下一个节点的偏移字段。AER 的 Extended Capability ID 为 `0x0001`，详细错误判读归 B-D.10.4。

PCI Express Capability 中的 LnkCap／LnkSta 分别描述本端能力和当前链路状态。二者不一致只提供继续检查的理由，不能由单一字段直接判定训练失败；高速链路的完整证据组仍归 10.4。

### MSI 与 MSI-X：能力存在不等于已经启用

MSI 和 MSI-X 都在 Capability 中声明设备支持的中断方式及当前配置。首读先分清 `Enable`、向量数量和表位置：这些字段回答“设备支持什么、当前怎样配置”，向量是否分配成功、驱动选择了哪种模式以及每个队列怎样使用中断，则由 B-D.10.3 的驱动路径回答。两者都是正常选择，实际采用哪种模式取决于设备能力和驱动需求。

??? details "字段回查：MSI／MSI-X 的向量数量与表结构"

    MSI Capability 内含 Message Address、Message Data 和控制字段。一个 Function 最多可声明 32 个 MSI 向量，申请数量为 2 的幂；`Enable` 和各数量字段要分开读。

    MSI-X Capability 的 Table Size 字段采用“实际向量数减 1”的编码，因此最多表示 2048 个向量。Capability 内的 Table BIR／Offset 和 PBA BIR／Offset 指向某个 BAR 窗口中的 MSI-X Table 与 Pending Bit Array。BIR（BAR Indicator）指出使用哪个 BAR，Offset 给出表在该窗口内的偏移；每个 16 字节表项含独立地址、数据和 Vector Control。表不在配置空间的 Capability 节点内部。

---

## <span class="blue"> BAR0 怎样从 16 KB 需求变成可访问窗口

BAR 同时承担两项任务：探测前，设备通过只读属性位和地址掩码声明需求；分配后，系统把窗口起点写回同一组槽位。CPU 之后访问这段 PCI 域地址，RC 和沿途桥才能把 Memory 请求路由到该 Function。

### 先读属性，再解释地址

Memory BAR 的低 4 位不是地址：

- bit 0 为 0 表示 Memory，为 1 表示 I/O；
- Memory BAR 的 bits `[2:1]` 共同表示地址类型，`00` 为 32 位，`10` 为 64 位，旧式 below-1-MB 类型不在本节展开；
- bit 3 是 Prefetchable 属性；
- 64 位 Memory BAR 的下一个槽位提供地址高 32 位，不再是一份独立 BAR。

![Memory BAR 属性位、64 位组合方式和本例 16 KB 数值推演](svg/10.2-pcie-bar-layout.svg)

**Prefetchable 是对访问语义的声明，不只是性能提示。**它要求读取没有副作用，并允许适用的写合并。读清除状态寄存器、读取后弹出 FIFO（First In First Out，先进先出队列）数据等窗口不能仅因“想提速”就标成可预取。这个解释与 [AMD PG213 的 BAR 说明](https://docs.amd.com/r/en-US/pg213-pcie4-ultrascale-plus/PF-BARs-Tab){: target="_blank" rel="noopener noreferrer"}一致；Linux 的 `IORESOURCE_PREFETCH` 注释也概括为“No side effects”。

### 写全 1 的目的是找出最低有效地址位

Linux v6.6 在 `drivers/pci/probe.c` 的 `__pci_read_base()` 中执行 BAR 探测。下面是从该函数摘出的核心顺序，版本和文件路径与正文一致：

```c
/* drivers/pci/probe.c，Linux v6.6，BAR 探测节选 */
pci_read_config_dword(dev, pos, &l);   /* 保存当前 BAR 值 */
pci_write_config_dword(dev, pos, l | mask);
pci_read_config_dword(dev, pos, &sz);  /* 读取设备实现的地址掩码 */
pci_write_config_dword(dev, pos, l);   /* 恢复原值 */
```

完整函数还会在适当情况下暂时关闭 I/O／Memory 解码，处理 64 位高 DWORD、异常全 1 和无效 BAR，并恢复 Command。这里的写全 1 是枚举器执行的受控探测，不建议读者在已工作的设备上用 `setpci` 复现。

本例 BAR0 为 16 KB、64 位、non-prefetchable。探测时两个 DWORD 的教学读回值为：

```text
高 DWORD（BAR1）       0xffffffff
低 DWORD（BAR0）       0xffffc004
清除低 DWORD 属性位     0xffffc000
合并后的地址掩码        0xffffffffffffc000
```

`0x04` 表示 bits `[2:1]＝10b`、bit 3 为 0。对合并掩码按固定位宽取反再加 1：

```text
~0xffffffffffffc000＋1＝0x0000000000004000＝16384 字节
```

最低有效地址位是 bit 14，因此窗口大小为 `2^14`。这条推演也解释了为什么 BAR 基地址必须按窗口大小对齐：低 14 位在分配后仍必须为 0。

### 分配后写回基地址，并建立内核资源记录

教学分配选择 PCI 域地址 `0x00000000f4000000`。写回结果是：

```text
BAR1＝0x00000000                 地址 bits 63:32
BAR0＝0xf4000004                 基地址 bits 31:4＋原属性 0x4
完整窗口＝[0xf4000000, 0xf4003fff]
VS 地址＝窗口起点＋0x08＝0xf4000008
```

`drivers/pci/setup-res.c` 的 `pci_std_update_resource()` 先通过 `pcibios_resource_to_bus()` 把内核资源地址转换成设备的 PCI 域地址，再写回 BAR 并读回检查。`drivers/pci/probe.c` 中的反向转换则使用 `pcibios_bus_to_resource()` 建立 CPU 侧资源记录。

因此，**BAR 原始值、CPU 物理资源地址和映射后的内核虚拟地址是三个不同对象**。在设备树主控场景中，`ranges` 等属性可以参与描述 PCI 域到父总线地址的转换；驱动应读取 `pci_dev.resource[]` 或使用 `pci_resource_start()` 取得资源侧地址，再用 `pci_iomap()` 等接口建立访问映射。直接把 BAR 原始值当成任何平台都适用的 CPU 地址，会绕过这层转换。

### BAR 还必须落在上游桥的 Memory 窗口内

Type 1 Header 的 Primary／Secondary／Subordinate 解决配置事务的下游范围。设备真正使用 BAR 后，桥还要凭 Memory Base／Limit 和可预取 Memory Base／Limit 等窗口判断：某个 Memory 请求是否位于自己的下游。

因此，分配 NVMe BAR0 时不能只保证“这个数没有和另一块卡重复”，还要保证它落在上游桥已覆盖的窗口内。Linux 的 `drivers/pci/setup-bus.c` 负责汇总和分配桥窗口，`drivers/pci/setup-res.c` 再把具体资源转换成 PCI 域地址并写回 BAR。桥窗口和 BAR 是同一笔资源分配的两个层次，不是两份互不相干的地址表。

下图从外向内读：主控先提供可用资源，Root Port 的 Memory Base／Limit 再限定下游范围，BAR0 必须完整落在其中，VS 才是该窗口内的一个具体地址。为便于核对，本例把桥窗口构造为 `0xf4000000～0xf40fffff`；这个数值同样是教学假设，不是实机分配结果。

![主控资源、Root Port Memory 窗口、NVMe BAR0 与 VS 地址的包含关系](svg/10.2-pcie-bridge-window.svg)

图中 `0xf4000008` 能依次通过桥窗口和 BAR0 检查；`0xf5000000` 虽落在图示主控资源范围内，却不在该 Root Port 的下游窗口内，因此该桥不应转发。它只能说明包含判断失败，不能单独证明实际系统的唯一故障原因。

若资源窗口不足、对齐不满足或桥窗口无法覆盖请求，Linux 会把资源标为未分配并记录错误；`pci_enable_resources()` 遇到未分配或未认领的 BAR 会返回 `-EINVAL`，而不是把失败隐藏成一次正常的 MMIO 读取。此时应检查主控窗口、桥窗口和资源冲突日志，不能反复改写 BAR 直到“看起来有地址”。

---

## <span class="blue"> 重新插入后，旧对象和旧地址不能继续沿用

热插拔把“枚举一次”变成对象生命周期问题。支持热插拔的平台检测到设备移除后，热插拔服务和 PCI Core 要停止并移除旧设备对象；新设备插入后，还要重新完成供电、时钟、复位、链路训练和扫描。物理在位信号与 Slot Capabilities／Slot Status 只能证明各自的状态，不能代替重新枚举结果。

重新扫描时，系统重新读取身份、建立 `pci_dev`、探测 BAR 并分配或恢复资源。即使 BDF 和 BAR 数值碰巧与上次相同，也应把它们视为本次枚举的新结果；驱动还需重新经历移除和 `probe()`，旧映射、DMA 和中断状态不能自动沿用。平台不支持完整热插拔时，意外拔卡更不能承诺仅靠重新训练就能恢复。

本节只负责重新枚举和资源对象边界。驱动的 `remove()`、异常恢复归 B-D.10.3；受控插拔、意外移除和 `pciehp` 日志的实操归 B-D.10.4。上述内容不构成热插拔、目标机命令或仪器测量结果。

---

## <span class="blue"> 用只读工具核对同一份枚举结果

枚举和重新枚举的机制已经走完，接下来回答一个更实际的问题：在目标机上，怎样确认眼前这台设备就是刚才分析的对象？以下主实例输出均按相应工具格式构造，用于演示字段对应关系，**不是项目实测回显**。

三种工具提供不同的观察面，先分清来源，再读具体数值：

| 工具 | 直接提供的信息 | 证据边界 |
|---|---|---|
| `lspci` | 配置字段解码、ID 数据库名称和操作系统状态 | 不能单独证明 DMA 完成或线上 TLP 细节 |
| sysfs `resource` | 内核资源树中的起止地址和资源标志 | 不是 4 KB 配置空间的原始转储 |
| `setpci` | 指定配置偏移的原始寄存器值 | 不能单独证明业务操作或链路长期稳定 |

### `lspci`：把配置字段和操作系统信息一起解码

```bash
lspci -D -s 0000:62:00.0 -nnvv
```

```text
0000:62:00.0 Non-Volatile memory controller [0108]: Example NVMe Controller [1234:5678] (prog-if 02 [NVM Express])
        Control: I/O- Mem+ BusMaster+ SpecCycle- MemWINV- VGASnoop- ParErr- Stepping- SERR- FastB2B- DisINTx-
        Region 0: Memory at f4000000 (64-bit, non-prefetchable) [size=16K]
        Capabilities: [40] Power Management version 3
        Capabilities: [50] MSI-X: Enable+ Count=4 Masked-
                Vector table: BAR=0 offset=00002000
                PBA: BAR=0 offset=00003000
        Capabilities: [70] Express (v2) Endpoint, MSI 00
                LnkCap: Port #0, Speed 16GT/s, Width x4
                LnkSta: Speed 16GT/s, Width x4
        Kernel driver in use: nvme
```

首行同时含三类信息：`0000:62:00.0` 是当前软件地址，`[0108]` 与 `prog-if 02` 来自 Class Code，名称则还需 pciutils 的 ID 数据库。这里的 `Example NVMe Controller` 只是教学占位名，不表示 `pci.ids` 中存在这条记录。

`Region 0` 与本节 BAR0 完全一致：地址 `0xf4000000`、16 KB、64 位、non-prefetchable。没有独立的 Region 1，因为 BAR1 已作为高 DWORD 使用。`[40]→[50]→[70]` 与前文传统 Capability 链一致；MSI-X 表和 PBA 的偏移落在 BAR0 窗口内，但“表位于 BAR0”不表示这些表项被装进配置空间。

`Mem+` 和 `BusMaster+` 分别表示 Memory Space Enable 与 Bus Master Enable 已置位；`Kernel driver in use` 和 MSI-X `Enable+` 则反映驱动接管后的状态。这些字段描述当前配置与绑定结果，不能倒写成枚举器刚发现设备时就已完成这些配置。

pciutils v3.10.0 的 `lspci.c` 和 `ls-caps.c` 分别实现了上述输出生成、Capability 解码和 `-D`／`-s` 处理。

??? details "实机对照：多 Domain 机器上先修正选择器"

    项目保存的 2026-11-27 实机记录来自另一台多 Domain 主机，设备类型也不是主实例的 NVMe。记录先保留了缺少 `-s` 的用法错误：

    ```bash
    lspci -vvv 0000:a0:00.0
    ```

    ```text
    Usage: lspci [<switches>]
    ...
    Selection of devices:
    -s [[[[<domain>]:]<bus>]:][<slot>][.[<func>]]   Show only devices in selected slots
    ...
    ```

    `0000:a0:00.0` 是设备选择条件，不是直接追加的位置参数。随后，记录中的无 Domain 选择同时命中了两个域：

    ```bash
    lspci -vvv -s e3:00.0
    ```

    ```text
    0000:e3:00.0 SATA controller: ... (prog-if 01 [AHCI 1.0])
            ...
    0001:e3:00.0 SATA controller: ... (prog-if 01 [AHCI 1.0])
            ...
    ```

    这两行是实际记录的节选，省略号表示删去其余字段。它们只证明该命令在该机器上选中了两个 Function，不提供主实例的任何 NVMe 数值。

    在这台机器上应把选择写完整：

    ```bash
    lspci -D -s 0000:e3:00.0 -vvv
    ```

    `-D` 要求始终显示 Domain，完整 `-s` 则把选择限定到一个 Domain。原始记录没有保存这条修正命令的完整回显，因此本节不伪造输出；可验证的结论是选择器语法和原记录中的两台同名 BDF 设备。

### sysfs `resource`：读取内核资源树的当前结果

在主实例假设的简单 1:1 地址转换下，读取：

```bash
cat /sys/bus/pci/devices/0000:62:00.0/resource
```

教学输出只列前两行：

```text
0x00000000f4000000 0x00000000f4003fff 0x0000000000140204
0x0000000000000000 0x0000000000000000 0x0000000000000000
...
```

每行依次是起始地址、结束地址和内核资源标志。第一行与 BAR0 分配结果一致；第二行全 0，对应被 64 位 BAR0 占用的下一个槽位。首读先确认这两个字段关系，需要排查资源属性时再展开 flags。

??? details "标志回查：本例 flags 0x140204 的位含义"

    本例 flags `0x140204` 可拆为 `IORESOURCE_MEM_64 (0x100000)`、`IORESOURCE_SIZEALIGN (0x40000)`、`IORESOURCE_MEM (0x200)` 和 BAR 类型位 `0x4`。其中，`IORESOURCE_SIZEALIGN` 表示按对齐尺寸解释 `resource_size(res)`；这个值由 `start` 和 `end` 计算，`struct resource` 并没有独立的 `size` 成员。其余三项分别表示 64 位内存资源、Memory 类型以及 BAR 的 64 位类型位。其他软件路径还可能加入未设置、忙、只读等状态位，所以应解码当前值，不要背一个通用常量。

    这些标志值来自 Linux v6.6 的 `include/linux/ioport.h`；`drivers/pci/pci-sysfs.c` 的 `resource_show()` 逐行输出 `start end flags`。

同目录下的 `vendor`、`device`、`class` 提供身份字段，`config` 提供二进制配置空间访问，`driver` 符号链接表示当前绑定关系。写 `config`、`remove` 或 `rescan` 会改变系统状态，不属于本节的只读验证。

### `setpci`：按偏移核对原始寄存器

`setpci` 的 `.b/.w/.l` 分别表示 1、2、4 字节。下面仍是主实例的教学预期值，不是实机结果。首读用两次读取核对身份和 BAR0；Command 与 Capability 首指针留在后面按需回查。

读取 Vendor ID／Device ID 组合 DWORD：

```bash
setpci -s 0000:62:00.0 00.l
```

```text
56781234
```

低 16 位 `0x1234` 是 Vendor ID，高 16 位 `0x5678` 是 Device ID，与 `lspci` 首行的 `[1234:5678]` 一致。

再读取 BAR0 低 DWORD：

```bash
setpci -s 0000:62:00.0 10.l
```

```text
f4000004
```

清除低 4 位后得到 `0xf4000000`，属性 `0x4` 表示 64 位 Memory、non-prefetchable，与 `lspci` 的 `Region 0` 一致。到这里，工具解码、原始配置字段和 BAR 分配推演已经形成闭环。

??? details "继续回查 Command 与传统 Capability 首指针"

    读取 Command：

    ```bash
    setpci -s 0000:62:00.0 04.w
    ```

    ```text
    0006
    ```

    `0x0006＝bit 2＋bit 1`，与前文的 `BusMaster+ Mem+` 一致，I/O Space 未使能。

    读取传统 Capability 首指针：

    ```bash
    setpci -s 0000:62:00.0 34.b
    ```

    ```text
    40
    ```

    它指向 `lspci` 显示的第一个 `[40]` 节点。

> 🔴 本节只使用 `setpci` 读操作。不要向正在使用的 BAR、Command、Capability 或桥窗口写值，也不要手动执行“写全 1 测大小”：这些动作可能让硬件状态与内核资源树失步。需要故障注入时，应在可恢复实验环境中设计独立实验，并同时准备状态备份、停止条件和恢复验收。

---

## <span class="blue"> 本节总结

枚举把一条已经训练的链路变成软件可以管理的总线树：Domain:BDF 选中 Function，ECAM 或平台等效机制发起配置访问，桥按总线范围转发，Linux 递归建立 `pci_bus`、`pci_dev` 和资源记录。配置事务类型与 Header 类型必须分开理解，全 1 返回也只能作为访问异常或无响应的证据之一。

BAR 的关键不是背“写全 1”口诀，而是沿同一寄存器看清两次角色变化：探测时读回地址掩码，分配后写入对齐的窗口起点。主实例由 16 KB 掩码得到 `0xf4000000～0xf4003fff`，10.1 的 VS 读取因此落在 `0xf4000008`。BAR 原始值、CPU 资源地址和映射后的虚拟地址仍需分别处理。

工具验证要分清来源：`lspci` 同时混合配置字段、ID 数据库和操作系统信息，sysfs `resource` 展示内核资源树，`setpci` 读取指定偏移。三者可以互相印证，却都不能单独证明 DMA、NVMe 读写或链路长期稳定。

### 速查表

| 对象 | 本页应记住的含义 |
|---|---|
| Domain:BDF | Domain 区分主桥域，BDF 定位 Bus／Device／Function；不是永久设备序列号 |
| ECAM | 把目标 Function 和寄存器偏移编码到配置访问窗口 |
| Type 0／1 事务 | 配置请求的路由类型；目标等于 Secondary 才在该桥下游转成 Type 0 |
| Type 0／1 Header | 普通 Function 与桥的配置布局，不等于事务类型 |
| Linux 扫描 | 准备主桥→扫描并建立设备对象→递归处理桥→分配资源→允许驱动匹配 |
| BAR 属性 | Memory 的 bits `[2:1]` 表示 32／64 位，bit 3 表示 Prefetchable |
| 64 位 BAR | 相邻两个 DWORD 共同表示一个窗口，高槽位不是独立 BAR |
| 大小探测 | 保存原值→写全 1→读掩码→恢复原值；枚举器负责受控执行 |
| Capability | 传统链从 `0x34` 出发；Extended Capability 从 `0x100` 起组织 |
| 验证边界 | `lspci`、sysfs、`setpci` 的证据来源不同，均不等于硬件功能实测 |

### 本节自查

??? details "Q1. 为什么在多 Domain 主机上，`lspci -s e3:00.0` 可能不是唯一设备选择？"
    `e3:00.0` 只给出 Bus、Device、Function，没有限定 Domain。若 `0000:e3:00.0` 和 `0001:e3:00.0` 同时存在，选择器可以同时命中两者。应使用完整 Domain:BDF，并可用 `-D` 让输出始终显示 Domain。

??? details "Q2. Root Port 收到目标 Bus 为 Subordinate 范围内、但不等于 Secondary 的 Type 1 请求时，应该怎样处理？"
    继续按 Type 1 向下游转发，由更深的桥继续判断。只有目标 Bus 等于该桥的 Secondary 时，才在它的下游转成 Type 0。目标不在 Secondary～Subordinate 内则不应由该桥转发。

??? details "Q3. 为什么 Header Type＝1 不能解释成“这个端口正在发送 Type 1 配置包”？"
    Header Type 是配置空间 `0x0e` 中的布局标识，值为 1 表示该 Function 使用桥布局。Type 0／1 Configuration TLP 则是一次配置访问的事务类型，由当前访问路径和目标总线决定，两者属于不同维度。

??? details "Q4. 某 64 位 Memory BAR 探测时低 DWORD 读回 `0xffffc004`，怎样得到类型和大小？"
    属性 `0x4` 表示 bits `[2:1]＝10b`，即 64 位，bit 3 为 0，所以 non-prefetchable。清除属性并与其他 DWORD 合并后，本例地址掩码为 `0xffffffffffffc000`；取反加 1 得 `0x4000`，即 16 KB。还需读取高 DWORD，不能只凭低 DWORD 完成所有 64 位情形。

??? details "Q5. 为什么把 BAR 原始值直接当成 CPU 可访问地址会破坏可移植性？"
    BAR 保存的是 PCI 域基地址。主控和固件可能把它转换为不同的 CPU 资源地址，驱动还需要建立适当的内核映射。应使用 PCI 资源记录和 `pci_resource_start()`、`pci_iomap()` 等接口，而不是绕过地址转换和资源状态。

??? details "Q6. `lspci` 同时显示 `BusMaster+`、`MSI-X: Enable+` 和 `Kernel driver in use`，能否据此证明一次 DMA 已成功？"
    不能。这些字段分别说明 Bus Master 使能、MSI-X 当前配置和驱动绑定状态。一次 DMA 是否成功还需要该操作的映射、完成状态、数据结果及相应日志，不能把配置状态当作事务完成证据。

??? details "Q7. PCIe 保留 PCI 软件模型，是否意味着旧 PCI 网卡驱动可以直接驱动当代 PCIe 网卡？"
    不意味着。兼容的是设备发现、配置空间和 BAR 等总线模型。具体驱动仍须匹配设备 ID，并支持目标网卡自己的寄存器、队列和命令接口；只有硬件本身相同或明确兼容时才可能沿用。

继续阅读 B-D.10.3：驱动怎样在 `probe()` 中取得并启用这些 BAR、DMA 和中断资源，以及失败时怎样清理。
