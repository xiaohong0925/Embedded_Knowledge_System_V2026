# B-D.10.2 PCIe 枚举与配置空间：配置访问与总线扫描

> 所属章节：第五部 B. 总线协议 > B-D.10 PCIe
>
> 难度：[B→I] | 预计阅读时间：20 分钟

## <span class="blue"> 本节导读

10.1 的事务页读取了 NVMe 的 VS 寄存器，真实 NVMe 页又完成了一笔 4 KB 读取；这些操作都建立在一个前提上：**系统已经知道这块 SSD 挂在哪里，并且能读写它的配置空间。** 

本页回答这条前提链的前半段：**软件怎样用 Domain:BDF 和 ECAM 读到指定 Function 的配置寄存器，Linux 又怎样沿桥递归扫描出整棵总线树？**

主实例继续使用 10.1 的教学拓扑：根总线 `0000:60` 上挂着 Root Port `0000:60:01.2`，Root Port 下游连接 NVMe Endpoint `0000:62:00.0`。本组教学构造不绑定真实板卡，NVMe 的 Vendor ID／Device ID 为 `0x1234／0x5678`；配置空间内部布局与 BAR0 资源分配留到下一页。

本页覆盖：

- Domain:BDF 四段坐标的物理与逻辑层级、
- ECAM 的 256 MB 空间账本与地址拼接、
- 一次配置读的完整往返与 `0xFFFFFFFF` 无应答返回、
- 深度优先总线扫描与 Type 1／Type 0 桥路由，
- 以及 Linux v6.6 建立 `pci_bus`／`pci_dev` 并延迟触发驱动匹配的三个时点。

---

## <span class="blue"> 先看懂定位坐标：Domain:BDF 分别指什么

链路进入 L0，只说明 RC 与 Endpoint 的物理差分线可以收发数据包。<BR>
系统刚启动时并不知道链路上挂的是网卡、显卡还是 NVMe SSD。

枚举器需要一套统一坐标，挨个敲门询问“你是谁、是桥还是普通设备、需要多大内存窗口”。这套询问入口就是每个 Function 的**配置空间（Configuration Space）**，而敲门使用的坐标就是 **Domain:BDF**。

> Function（功能）：PCIe 设备中拥有独立配置空间、独立 BDF 坐标和独立驱动绑定关系的最小逻辑单元。一块单功能 NVMe SSD 只有 Function 0；多功能设备则可以在同一物理芯片里打包多个独立 Function（例如 `.0` 是网卡、`.1` 是声卡）。

<!-- -->

> 枚举（Enumeration）：固件或操作系统从根总线出发，顺着桥逐层扫描所有 Function，为每层总线编号，分配桥转发窗口与 BAR 地址，并在操作系统中建立设备对象的过程。

### 拆解 `0000:62:00.0`：四段数字怎样对应一棵树

10.1 的拓扑页和事务页都出现过 `0000:62:00.0`，但它并不是一个随便起的编号，而是按“主桥域 → 总线 → 设备 → 功能”逐层缩小的四级坐标。对照本例的树形分支，一眼就能看清每一级对应哪里：

```text
PCI 主桥域 (Domain 0000)
└── 根总线 Bus 0x60
    └── Root Port 0000:60:01.2 （Bus 0x60 上的 Device 01, Function 2，本身是一座桥）
        └── 下游总线 Bus 0x62   （由 Root Port 引出的点对点链路）
            └── NVMe SSD 0000:62:00.0 （Bus 0x62 上的 Device 00, Function 0）
```

把 `0000:62:00.0` 拆开，四段数字的职责与位宽分别是：

1. **Domain（PCI 域，16 位或软件扩展，本例为 `0000`）**：区分不同的 PCI 主桥（Host Bridge）。<br>
   普通单路嵌入式 SoC 往往只有一个主桥，Domain 恒为 `0000`；多路服务器或带多个独立 PCIe 控制器域的 SoC 会出现 `0000`、`0001` 等多个 Domain。每个 Domain 内部都从自己的根总线开始独立编排 BDF。
2. **Bus（总线号，8 位，范围 `0～255`，本例为 `0x62`）**：标识桥与桥、或桥与设备之间的那一层逻辑连接。<br>
   每个 Domain 最多容纳 \(2^8 = 256\) 条 Bus。本例中 RC 内部根总线编号为 `0x60`，跨过 Root Port `60:01.2` 这座桥之后，桥下游的那段链路被分配为 `0x62` 号总线。
3. **Device（设备号，5 位，范围 `0～31`，本例为 `0x00`）**：标识同一条 Bus 上的第几个物理设备槽位，最多 \(2^5 = 32\) 个。<br>
   **为什么留了 32 个位置，而 PCIe Endpoint 的 Device 号却几乎都是 `00`？** 因为传统并行 PCI 一条共享总线上可以并联插多块卡，需要用 Device 号区分插槽；到了 PCIe 时代，一条下游 Link 是点对点连接，链路对端通常只连一个设备，所以 `62:00.0` 的 Device 号就是 `00`。只有在 RC 内部根总线（如 `0000:60`）上同时集成了多个 Root Port 或内建外设时，才会看到 `01`、`02` 等不同的 Device 号。
4. **Function（功能号，3 位，范围 `0～7`，本例为 `0`）**：标识同一个 Device 内部的第几个功能单元，最多 \(2^3 = 8\) 个。<br>
   本例的 NVMe SSD 是单功能设备，只使用 Function `0`；而 Root Port `60:01.2` 则是同一个芯片设备里的第 2 号端口功能。

```text
Domain     16 位：区分不同 PCI 主桥域（如 0000、0001）
Bus         8 位：该域内的总线号（0～255，最多 256 条 Bus）
Device      5 位：该总线上的设备号（0～31，最多 32 个 Device）
Function    3 位：该设备内的功能号（0～7，最多 8 个 Function）
```

下图给出一个包含 Root Complex、多级 Virtual P2P 桥（Root Port 与 Switch 端口）以及多功能 Endpoint 的通用 BDF 拓扑示例。
> 读图时重点观察两个规律：
> 
> 第一，每经过一座 **Virtual P2P（虚拟 PCI-to-PCI 桥）**，下游就会产生一个新的 `Bus` 号（如从 `Bus 0` 引出 `Bus 1`，经过 Switch 内部桥又引出 `Bus 2`、`Bus 3`、`Bus 4`）；<br>
> 第二，挂在最底部点对点链路上的所有 Endpoint，其设备号均为 **`Dev 0`**，而同一个 `Dev 0` 内部可以包含 `Function 0` 和 `Function 1`。

![PCIe 多级桥（Virtual P2P）下的 Bus 递增与 Endpoint Dev 0 / Function 0~1 关系](images/10.1-bdf.png)

*图注：通用 PCIe 树中的 Bus、Device、Function 编号规律。图中 `Bus 0`～`Bus 10` 用于展示多级 Switch 下的深度优先编号规律，本页主实例对应其中的单级直连分支（根总线 `0x60` → Root Port `60:01.2` → 下游 `Bus 0x62` → NVMe `62:00.0`）。*

> 💡 多 Domain 机器上省略 Domain 会同时命中多台设备。
> 
> 例如某台双主桥服务器上同时存在 `0000:e3:00.0` 和 `0001:e3:00.0` 两块 SATA 控制器，若只写 BDF（`lspci -s e3:00.0`），工具会同时匹配两者。第三页的实机记录会演示这一现象，日常命令建议始终写完整的 `Domain:Bus:Device.Function`。

### 为什么说 BDF 是“软件坐标”而不是“MAC 地址”

网卡的 MAC 地址是出厂烧录在硬件里的全球唯一身份，无论插在哪个网口都不会变；**BDF 则完全不是烧在 PCIe 芯片里的固定属性。**

一块 NVMe SSD 刚上电时，并不知道自己叫 `62:00.0`。<BR>
它的总线号 `0x62` 是枚举器在扫描上游桥 `60:01.2` 时动态分配出来的：如果把这块 SSD 换到另一个插槽，或者在前面多加一级 Switch，乃至主板固件调整了总线号预留范围，它的 BDF 就会变成别的数字。<BR>
设备真正的硬件身份保存在配置空间开头的 **Vendor ID／Device ID** 寄存器里，必须先通过配置访问读出来。

---

## <span class="blue"> ECAM：怎样把配置访问变成一次内存读写

有了 `0000:62:00.0` 这个坐标，CPU 怎样去读它的配置空间？<BR>
CPU 指令集里只有普通的内存读写（MMIO）和老式 I/O 端口指令，并没有一条专门叫“读取某张卡配置空间”的 CPU 指令。

在传统 PCI 时代，每个 Function 只有 256 字节配置空间，x86 采用两个 I/O 端口分两步访问：先往 `0xCF8`（地址寄存器）写入目标 BDF 和偏移，再去 `0xCFC`（数据寄存器）读写数据。这种“先写地址、再读数据”的两步法不仅慢，多核并发访问时还必须加全局自旋锁防止地址被别的核冲掉。

到了 PCIe 时代，每个 Function 的配置空间扩展到了 **4 KB（4096 字节）**，同时引入了 **ECAM（Enhanced Configuration Access Mechanism，增强配置访问机制）**：主桥在 CPU 的物理地址空间里直接划出一块连续的 MMIO 窗口，把该 Domain 下所有 `Bus:Device.Function` 的 4 KB 配置空间按固定顺序平铺映射进去。软件只要按规则算出偏移地址，执行一次普通的内存读指令，主桥和 RC 就会自动把它转换成发往目标 BDF 的配置请求 TLP。

![AA](svg/pcie-ecam-window.inline.svg)

### 算清 256 MB 空间账本：位移公式是怎么来的

Linux v6.6 的 `include/uapi/linux/pci_regs.h` 将 PCIe 扩展配置空间大小定义为 `PCI_CFG_SPACE_EXP_SIZE 4096`。<br>
只要从 1 个 Function 的 4 KB 出发向上乘，整个 ECAM 窗口的空间账本和二进制位段就一目了然：

- **1 个 Function 的配置空间 ＝ 4 KB（\(2^{12}\) 字节）**：需要 **12 位（bits `[11:0]`）** 来寻址该 Function 内部 `0x000～0xfff` 的寄存器偏移；
- **1 个 Device 最多 8 个 Function（\(2^3\)）**：占用 \(8 \times 4~\text{KB} = \textbf{32 KB}\)，紧接着用 **3 位（bits `[14:12]`）** 存放 Function 号（相当于 `Function << 12`）；
- **1 条 Bus 最多 32 个 Device（\(2^5\)）**：占用 \(32 \times 32~\text{KB} = \textbf{1 MB}\)，再用 **5 位（bits `[19:15]`）** 存放 Device 号（相当于 `Device << 15`）；
- **1 个 Domain 最多 256 条 Bus（\(2^8\)）**：占用 \(256 \times 1~\text{MB} = \textbf{256 MB}\)，最后用 **8 位（bits `[27:20]`）** 存放 Bus 号（相当于 `Bus << 20`）。

把这四段拼在一起，刚好占满 28 位偏移（\(2^{28} = 256~\text{MB}\)）。标准 ECAM 的访问地址公式就是：

```text
ECAM 访问地址 = ECAM_Base + (Bus << 20) | (Device << 15) | (Function << 12) | 寄存器偏移
```

公式里的 `ECAM_Base` 是这段 256 MB 窗口在 CPU 物理地址空间中的起始基址。<BR>
它由硬件平台决定，固件在启动时通过 ACPI 的 `MCFG` 表或设备树主控节点的 `reg`／`ranges` 属性交给操作系统；多 Domain 系统中，不同 Domain 拥有各自独立的 `ECAM_Base`。

现在把主实例代入上式：<br>
读取 NVMe `0000:62:00.0` 配置空间开头（偏移 `0x00`）的 Vendor ID／Device ID，<br>
其中 `Bus = 0x62`、`Device = 0`、`Function = 0`、`偏移 = 0x00`：

```text
Bus 0x62 << 20    = 0x06200000   （第 0x62 条 Bus，跳过 0x62 × 1 MB）
Device 0 << 15    = 0x00000000
Function 0 << 12  = 0x00000000
寄存器偏移 0x00   = 0x00000000
---------------------------------------------------------
ECAM 窗口内偏移   = 0x06200000
最终访问物理地址  = ECAM_Base + 0x06200000
```

### 一次配置读怎样从内存地址变成线上 TLP 往返

下图上半部分展示刚算出的 28 位 ECAM 位段账本与 `0x06200000` 实例代入；<br>
下半部分按“① CPU 发起 MMIO 读 → ② 主桥与 RC 转成配置请求 TLP → ③ 目标 Function 返回 Completion”展示完整往返。

![ECAM 将 256 MB 物理内存窗口映射为 4 KB 配置空间，并完成一次 Vendor ID／Device ID 读取](svg/10.2-pcie-ecam-mapping.svg)

对照图中的三个步骤，Linux 内核读取这笔 `0x56781234` 的真实调用链如下：

```text
1. PCI Core 调用 pci_bus_read_config_dword(bus, devfn, PCI_VENDOR_ID, &val)
2. 经 bus->ops->read() 进入主控驱动，按 (Bus 0x62, devfn 0x00, 偏移 0x00) 计算出 ECAM_Base + 0x06200000
3. CPU 对该映射地址执行一次 32 位 MMIO 读
4. 主桥与 RC 截获这笔落入 ECAM 窗口的内存读，将低 28 位拆回 BDF=62:00.0、偏移=0x00，发出配置读请求 TLP
5. Root Port 60:01.2 将该请求路由到下游链路上的 NVMe 62:00.0
6. NVMe 读取自身配置空间 0x00 处的 4 个字节，返回携带 0x56781234 的 Completion TLP
7. RC 收到 Completion，把 0x56781234 作为刚才那条 CPU 内存读指令的结果交回 PCI Core
```

这里有两个首次出现的内核参数与数据细节：

- `devfn`：Linux 内核为了传参紧凑，常把 5 位 Device 号和 3 位 Function 号拼成一个 8 位整数 `(Device << 3) | Function`（宏 `PCI_DEVFN(dev, fn)`），本例 Device 0、Function 0 打包后 `devfn = 0x00`；
- `0x56781234`：一次 32 位（1 DWORD，4 字节）配置读同时取回了偏移 `0x00` 的两个 16 位寄存器——低 16 位是 Vendor ID `0x1234`，高 16 位是 Device ID `0x5678`。注意这笔配置读的目标是 **ECAM 配置窗口**，而 10.1 事务页读取 VS 寄存器的目标是 **BAR0 业务寄存器窗口**，两者地址窗口与 TLP 类型均不同。

> ⚠️ 如果枚举器去敲一个空位置（例如读 `62:01.0`，但该链路上根本没有 Device 1），CPU 的内存读指令又不能永远卡死，此时软件会读到什么？<BR>
> 绝大多数平台上，软件会读回**全 1（32 位读取得到 `0xFFFFFFFF`，低 16 位 Vendor ID 为 `0xFFFF`）**。注意：**这不是因为 PCIe 差分线像并行总线或 I2C 那样被上拉电阻拉成了高电平**，而是因为目标 BDF 没有设备应答（或返回 Unsupported Request），RC／主桥捕获超时或错误后，按规范约定向 CPU 合成了 `0xFFFFFFFF` 返回值。PCI-SIG 不会把 `0xFFFF` 分配给任何厂商，因此枚举器只要读到 `Vendor ID == 0xFFFF`，就知道这个 BDF 位置上没有响应设备（参见 Linux v6.6 `include/linux/pci.h` 与 `drivers/pci/probe.c` 中的 `PCI_VENDOR_ID` 判空逻辑）。

---

## <span class="blue"> Linux 怎样通过深度优先扫描建起一棵总线树

搞清楚了“怎样通过 ECAM 读一个 BDF 位置”，接下来的问题就是：**系统刚上电时还不知道有哪些总线和设备，Linux 是按什么顺序把整棵 PCIe 树探出来的？**

[10.1 拓扑页](B-D.10.1_PCIe基础与物理层.md)展示过 `lspci -tv` 的输出结构：

```text
+-[0000:60]
   +-01.2-[62]----00.0  NVMe SSD
```

这棵树以及下游总线号 `[62]`，正是在枚举阶段通过**深度优先（Depth-First）递归扫描**一步步生成的。

### 先看探路与路由规则：桥怎样靠三个总线号转发 Type 1／Type 0 请求

枚举器从根总线（本例为 `Bus 0x60`）出发挨个扫描。只要扫到一个 `Header Type == 1` 的功能单元（如 Root Port `60:01.2` 或 Switch 端口），就知道遇到了一座**桥（PCI-to-PCI Bridge）**，桥的后面连接着一条新的下游总线。

![AA](images/10.2Type0%20&%20Type1%20型配置请求.png)

为了让配置请求能穿过一层层桥找到下游设备，每座桥的 Type 1 配置头里都有三个关键的总线号寄存器，由枚举器在递归扫描时填写：

- **Primary Bus Number（上游总线号）**：这座桥自己挂在哪条总线上（本例 Root Port `60:01.2` 的 Primary 为 `0x60`）；
- **Secondary Bus Number（直接下游总线号）**：这座桥正下方直接引出的那条总线号（本例分配为 `0x62`）；
- **Subordinate Bus Number（最大子总线号）**：这座桥下面整个子树里编号最大的那条总线号（如果 `0x62` 下面还挂着 Switch 引出 `0x63`、`0x64`，那么 Subordinate 就是 `0x64`；本例 `0x62` 下面没有更深的桥，所以 Subordinate 最终也等于 `0x62`）。

桥配置好这三个寄存器后，硬件就能自动决定怎么转发配置请求 TLP。<BR>
PCIe 的配置请求分为 **Type 0** 和 **Type 1** 两种事务类型

> （注意：这里的 Type 0／1 指线上**配置请求 TLP 的路由类型**，下一页讲的 Type 0／1 Header 指**配置空间前 64 字节的寄存器排版**，切勿混为一谈）：

| 桥收到的配置请求与目标 Bus 判断 | 桥的硬件转发动作 | 直观含义 |
|---|---|---|
| 目标就在当前根总线上（如访问 `60:01.2` 自身） | 由 RC／主控直接访问该桥自身配置空间 | 查桥自己的户口，不用往桥下游发包 |
| 收到 **Type 1 请求**，且 `目标 Bus == Secondary Bus`（如 `0x62`） | 桥把 **Type 1 转换成 Type 0 请求**，发往直接下游链路 | “找的就是我正下方这条线上的设备！”Endpoint 只认 Type 0 配置包 |
| 收到 **Type 1 请求**，且 `Secondary < 目标 Bus <= Subordinate` | 桥保持 **Type 1 请求不变**，继续向下游桥转发 | “在我管辖的子树里，但还要往下走，交给下一级 Switch 继续判断” |
| `目标 Bus` 不在 `[Secondary, Subordinate]` 范围内 | 该桥忽略/不向此下游转发 | “不归我这条分支管” |

这套规则解释了为什么枚举必须**先给桥分配 `Secondary` 并临时放大 `Subordinate`**：如果不先把桥的 `[Secondary, Subordinate]` 窗口打开，枚举器发往 `Bus 0x62` 的 Type 1 配置读请求根本穿不过 Root Port `60:01.2`，也就无法发现挂在下面的 NVMe `62:00.0`（该路由规则可交叉核对 [AMD PG194 的 ECAM 说明](https://docs.amd.com/r/en-US/pg194-axi-bridge-pcie-gen3/Enhanced-Configuration-Access-Memory-Map){: target="_blank" rel="noopener noreferrer"}与 [TI PCI2250 手册第 3.3 节](https://www.ti.com/lit/gpn/PCI2250){: target="_blank" rel="noopener noreferrer"}）。

### 沿主实例走完 6 步深度优先扫描

下面通过交互沙盘与文字步骤，把 ECAM 读取、桥总线号配置、Type 1→Type 0 转换和 Linux 三个时点合在一起。

> 点击“下一步”可以逐拍观察桥的 `Primary／Secondary／Subordinate` 变化、空槽位返回 `0xFFFFFFFF`，以及 `match_driver` 为何在最后一步才变为 `true`；切换到第二个标签页还可以实时修改 `Bus／Device／Function／Offset`，观察 256 MB ECAM 地址的 28 位二进制拼接。

<div class="interactive-demo">
  <iframe
    src="../html/10.2-pcie-dfs-enumeration.html"
    title="PCIe DFS 深度优先扫描与 ECAM 256 MB 地址计算器"
    loading="lazy"
    style="width:100%;height:630px;border:0;"
  ></iframe>
</div>

沿主实例完整走一遍正常扫描过程，共分 6 步：

1. **建立根总线 `0000:60`。** 主控驱动初始化主桥，提供根总线号 `0x60`、ECAM 配置访问函数和可用地址资源窗口。
2. **扫描根总线，发现 Root Port `60:01.2`。** 枚举器在 `Bus 0x60` 上按设备号和功能号读取偏移 `0x00` 的 Vendor ID。读到空位置返回 `0xFFFF` 就跳过；读到 `60:01.2` 时拿到有效 ID，再读偏移 `0x0e` 的 Header Type，发现低 7 位为 `1`（桥设备），说明它下面还有一条子总线。
3. **为桥配置下游总线号并打开转发范围。** 若固件（BIOS／U-Boot）已经配好了有效的总线号，Linux 直接沿用；若未配置，Linux 就为它分配新的下游总线号。本例中 Root Port `60:01.2` 的 `Primary = 0x60`、`Secondary = 0x62`（注：在尚未扫完子树前，枚举器会先把 `Subordinate` 临时设为当前最大可用总线号 `0xff`，确保后续探路请求能穿过去）。
4. **递归进入 `Bus 0x62`，发现 NVMe `62:00.0`。** 枚举器进入子总线 `0x62`，通过 ECAM 读取 `62:00.0` 的偏移 `0x00`。因为 Root Port 发现目标 Bus `0x62` 等于自己的 `Secondary`，便将 Type 1 请求转为 Type 0 发给 SSD，成功读回 `0x56781234`。接着枚举器读出它是 `Header Type = 0` 的普通 Endpoint、Class Code 为 `0x010802`（NVMe），并探测它的 6 个 BAR 槽位需求。
5. **回填桥的 `Subordinate` 范围。** 枚举器继续检查 `Bus 0x62`，确认这条点对点链路上没有其他功能，也没有更下级的桥，于是退回上一层，把 Root Port `60:01.2` 的 `Subordinate Bus Number` 正式收紧回填为 `0x62`（即 `[Secondary, Subordinate] = [0x62, 0x62]`）。如果根总线上还有第二座兄弟桥，此时才会继续去扫下一座桥——这就是“先一条路探到底、再扫旁支”的**深度优先遍历**。
6. **统一分配资源，最后发布设备让驱动匹配。** 整棵树扫完后，内核统一为所有尚未分配地址的桥窗口和设备 BAR 分配空间，最后才允许 NVMe 驱动绑定 `0000:62:00.0`。

这 6 步走完，你在 `lspci -tv` 里看到的 `+-[0000:60] +-01.2-[62]----00.0` 树形拓扑和每个设备的 BDF 就在内核里彻底成型了。

### 落到 Linux v6.6 内核：四类对象与设备发布的三个时点

Linux v6.6 的通用主控探测入口是 `pci_host_probe()`，核心扫描逻辑位于 `drivers/pci/probe.c`，最终设备发布位于 `drivers/pci/bus.c`。上面走过的 6 步探路过程，在内核里体现为四类核心数据结构的建立：

- `pci_host_bridge`：**主桥对象**。代表该 Domain 的 PCIe 主控制器，保存 ECAM 配置读写操作（`pci_ops`）、根总线号范围以及主控能提供的 CPU 物理地址窗口。
- `pci_bus`：**逻辑总线对象**。每扫出一条总线（如根总线 `0000:60` 和 Root Port 引出的子总线 `0000:62`），内核就创建一个 `pci_bus`，通过 `parent`／`children` 指针连成一棵树。
- `pci_dev`：**功能设备对象**。每敲门发现一个有效的 Function（无论是桥 `60:01.2` 还是 Endpoint `62:00.0`），内核都为它分配一个 `pci_dev`，保存它的 BDF、Vendor/Device ID、Header 类型和 Capability 偏移。
- `struct resource`：**地址窗口记录**。保存在 `pci_dev->resource[]` 数组中，用来记录每个 BAR 或桥窗口在内核资源树中的起止地址与标志（它是内核侧的软件账本，不是硬件 BAR 寄存器本身）。

阅读 Linux PCI 扫描源码时，最容易困惑的一点是：**为什么扫到 `62:00.0` 并调用 `device_add()` 把它挂进 Linux 设备模型时，NVMe 驱动没有立刻触发 `probe()`？**

原因非常实在：**第 4 步刚扫出 `62:00.0` 时，整棵总线树还没扫完，上游桥的转发窗口和 NVMe 的 BAR0 物理地址可能都还没有分配写入！** 如果这时候立刻让 NVMe 驱动执行 `probe()`，驱动一上来调用 `pci_iomap()` 映射 BAR0 就会直接失败。

因此，Linux v6.6 特意把一个 `pci_dev` 从发现到绑定驱动拆成了**三个严格分离的时点**：

1. **时点 1：扫描并创建对象（`pci_scan_device()`）**。通过 ECAM 读出有效 ID，分配 `pci_dev`，调用 `pci_setup_device()` 读取 Header、Class Code 并探测 BAR 需要多大空间。
2. **时点 2：加入设备模型但暂不匹配驱动（`pci_device_add()`）**。初始化 Capability 记录并调用 `device_add()` 把设备挂入通用设备模型，但此时显式保持 **`dev->match_driver = false`**，拦住驱动核心，不让驱动提前 `probe()`。
3. **时点 3：全树资源就绪后统一发布匹配（`pci_bus_add_devices()`）**。等整棵总线树递归扫描完毕、所有桥窗口与 BAR 地址都分配并写回硬件后，才从根总线开始遍历调用 `pci_bus_add_devices()`，将 `dev->match_driver` 设为 `true` 并调用 `device_attach()` 正式触发驱动匹配（NVMe 驱动随后的 `probe()` 流程归 B-D.10.3）。

下图左侧总结这四类内核对象在主实例中的父子层级关系，右侧对照上述三个时点的状态演进：

![Linux 扫描中的 pci_host_bridge、pci_bus、pci_dev、struct resource 关系及设备发布的三个时点](svg/10.2-pcie-linux-objects.svg)

??? details "源码路径回查：从 pci_host_probe() 到 pci_bus_add_devices() 的完整函数调用树"

    下面列出 Linux v6.6（`drivers/pci/probe.c` 与 `drivers/pci/bus.c`）与上述 6 步一一对应的函数调用关系，供阅读内核源码时定位：

    ```text
    主控驱动准备 pci_host_bridge（登记 pci_ops 与资源窗口）
    → pci_host_probe()
       → pci_scan_root_bus_bridge()
          → pci_scan_child_bus()
             → pci_scan_child_bus_extend()
                → 1. 第一遍循环：pci_scan_slot() 扫描当前总线上的所有 BDF
                   → pci_scan_single_device()
                      → pci_scan_device()               【时点 1：发现对象】
                         → pci_bus_read_dev_vendor_id() 读取偏移 0x00（0xFFFF 则跳过）
                         → 分配 pci_dev
                         → pci_setup_device() 读取 Header、Class、探测 BAR 尺寸
                      → pci_device_add()                【时点 2：加入设备模型】
                         → pci_init_capabilities() 初始化 Capability
                         → device_add()（此时 dev->match_driver 仍为 false，不触发驱动 probe）
                → 2. 第二遍循环：对刚才发现的所有桥调用 pci_scan_bridge_extend()
                   → 配置或校正桥的 Primary／Secondary，临时打开 Subordinate
                   → 递归调用 pci_scan_child_bus_extend() 扫描桥的下游子总线
                   → 子树扫完返回后，将 Subordinate 回填为子树最大总线号
       → 全树扫描完成后：分配/校正尚未分配的桥窗口与 BAR 资源
       → pci_bus_add_devices()                          【时点 3：发布并匹配驱动】
          → pci_bus_add_device()
             → 创建 PCI sysfs 文件，设置 dev->match_driver = true
             → device_attach() 触发驱动匹配（进入 NVMe 驱动 probe）
    ```

---

## <span class="blue"> 本节总结

本页打通了“物理链路进入 L0”到“操作系统建起设备树”之间的桥梁：Domain:BDF 给出四级定位坐标，ECAM 把整棵树的 4 KB 配置空间按 28 位偏移平铺进 256 MB 物理内存窗口；枚举器再从根总线出发，顺着桥配置 `Primary／Secondary／Subordinate`、通过 Type 1→Type 0 转换完成深度优先递归扫描，并在全树 BAR 资源分配就绪后才统一放开驱动匹配。

### 速查表

| 核心概念 | 本页应记住的机制与判断 |
|---|---|
| Domain:BDF | `Domain`（主桥域）:`Bus`（8 位，256 条）:`Device`（5 位，32 个）.`Function`（3 位，8 个）；是枚举期分配的软件坐标，不是烧死的 MAC 地址 |
| ECAM 空间账本 | 1 Func＝4 KB（`[11:0]`）→ 1 Dev＝32 KB（`[14:12]`）→ 1 Bus＝1 MB（`[19:15]`）→ 1 Domain＝256 MB（`[27:20]`） |
| `0xFFFFFFFF` 返回 | 目标 BDF 无设备应答或返回 UR 时，由 RC／主桥合成的全 1 返回约定，不是 PCIe 差分线被上拉电阻拉高 |
| Type 1／Type 0 配置请求 | `目标 Bus == Secondary` 时由桥将 Type 1 转为 Type 0 发给下游设备；`Secondary < 目标 Bus <= Subordinate` 时保持 Type 1 继续向下游桥转发 |
| 深度优先扫描 | 扫当前总线→发现桥→设 Secondary 并递归扫子总线→子树扫完回填 Subordinate→再扫下一座兄弟桥 |
| Linux 发布的三个时点 | `pci_scan_device()` 建对象 → `pci_device_add()` 入模型但 `match_driver=false` → 全树资源分完后 `pci_bus_add_devices()` 触发驱动匹配 |

### 本节自查

??? details "Q1. 为什么 ECAM 地址公式里 `Bus` 要左移 20 位、`Device` 左移 15 位、`Function` 左移 12 位？"
    这完全由每个层级的配置空间容量决定：1 个 Function 的 PCIe 配置空间占 4 KB（\(2^{12}\) 字节，低 12 位 `[11:0]` 为寄存器偏移），因此 `Function` 从第 12 位开始（`<< 12`）；1 个 Device 最多含 8 个 Function（\(2^3 \times 2^{12} = 2^{15} = 32~\text{KB}\)），因此 `Device` 从第 15 位开始（`<< 15`）；1 条 Bus 最多含 32 个 Device（\(2^5 \times 2^{15} = 2^{20} = 1~\text{MB}\)），因此 `Bus` 从第 20 位开始（`<< 20`），每加 1 条 Bus 地址刚好跨过 1 MB。

??? details "Q2. Root Port 收到一笔目标 Bus 落在 `(Secondary, Subordinate]` 区间内（大于 Secondary 且不超过 Subordinate）的 Type 1 配置读请求时，会怎样处理？"
    它会保持 **Type 1** 请求格式不变，继续向下游转发，交给更深一层的桥（如 Switch 端口）去判断。只有当 `目标 Bus == Secondary`（目标设备直接挂在该桥正下方的总线上）时，桥才会在下游链路上把它转换成 **Type 0** 配置请求。若目标 Bus 不在 `[Secondary, Subordinate]` 范围内，该桥不向此下游转发。

??? details "Q3. 为什么 `pci_device_add()` 调用 `device_add()` 把 `pci_dev` 加入设备模型时，要把 `dev->match_driver` 设为 `false`？"
    因为此时还处在递归扫描总线树的半途中，整棵树的桥转发窗口和设备的 BAR 物理地址尚未完成统一分配与写回。如果此时立刻匹配驱动并执行 `probe()`，驱动访问 BAR 寄存器就会失败。必须等全树扫描和资源分配结束后，由 `pci_bus_add_devices()` 将 `match_driver` 置为 `true` 并调用 `device_attach()` 统一触发驱动匹配。

继续阅读：[配置空间与资源分配](B-D.10.2_PCIe枚举与配置空间_resources.md)，看这些已发现的对象怎样从 4 KB 配置空间里读出身份、Capability，并把 NVMe 的 16 KB BAR0 探测和分配成可访问的地址窗口。
