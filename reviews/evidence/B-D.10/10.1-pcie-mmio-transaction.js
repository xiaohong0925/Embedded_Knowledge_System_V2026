
const steps=[
{layer:"软件／MMIO",active:"software",software:"执行 readl()，读取已经映射的 BAR0＋0x08。",rc:"等待软件访问进入 RC。",ep:"等待 Memory Read Request。",packet:"readl(dev->bar + NVME_REG_VS)",explanation:"软件看到的是一次 32 位 MMIO 读。NVME_REG_VS＝0x0008，它是 BAR0 内部偏移，不是配置空间的 0x08。"},
{layer:"地址定位",active:"rc",software:"load 访问进入 RC。",rc:"把 BAR0 基址与设备内部偏移合成为目标地址。",ep:"等待地址路由到本 Function。",packet:"0xF4000000 + 0x08 = 0xF4000008",explanation:"BAR 原始值描述 PCI 域窗口。驱动实际使用的是内核映射，不能把任意平台的 BAR 原始值直接当成 CPU 虚拟地址。"},
{layer:"事务层",active:"rc",software:"等待读取结果。",rc:"生成 Non-Posted Memory Read Request，并登记挂起状态与 Tag。",ep:"准备接收 Request。",packet:"[Fmt/Type][Length=1 DW][Requester ID][Tag][Address=0xF4000008]",explanation:"Request 不含 VS 数据。Requester ID 用于回程路由，Tag 用于找到请求者本地挂起的这笔读取。"},
{layer:"数据链路层＋物理层",active:"rc",software:"等待读取结果。",rc:"发送侧添加 Sequence／LCRC，物理层编码并经 Gen4 x4 Link 发送。",ep:"接收侧解码并校验；正确接收 SEQ=5 后，内部 NEXT_RCV_SEQ 变为 6。",packet:"[SEQ=5][Memory Read Request][LCRC]  →  128b/130b  →  ACK AckNak_SEQ_NUM=5",explanation:"ACK 线上字段是 NEXT_RCV_SEQ-1，因此填 5，不是 6。ACK 只说明这段 Link 正确接收，不表示 VS 读取已经成功。"},
{layer:"Endpoint／NVMe",active:"ep",software:"等待读取结果。",rc:"等待 Endpoint 返回 Completion。",ep:"事务层识别 Memory Read，地址命中 BAR0＋0x08，读取 VS。",packet:"BAR0 + 0x08  →  VS = 0x00010400",explanation:"VS 是 NVMe 规范定义的控制器寄存器。这里不是访问 PCIe Type 0 Header，也不是执行一次 NVMe 闪存数据读取。"},
{layer:"Completion",active:"ep",software:"等待读取结果。",rc:"接收 Completion，并按 Requester ID／Tag 匹配原请求。",ep:"返回 Successful Completion，携带相同 Requester ID／Tag 和 4 字节 VS。",packet:"[Requester ID][Tag][Successful][Length=1 DW][Data=0x00010400]",explanation:"Completion 与 Request 是同一笔 Non-Posted 事务中的两次方向相反传输。收齐后清理挂起状态并按实现规则回收 Tag。"},
{layer:"软件结果",active:"software",software:"32 位 MMIO 读完成，得到 0x00010400。",rc:"把匹配后的数据交回 CPU。",ep:"本次 VS 读取已经结束。",packet:"0x00010400  →  NVMe 1.4",explanation:"软件只能据此识别控制器报告的 NVMe 版本，不能推断链路速率、SSD 健康状态或实际读写性能。"}
];
let index=0,timer=null;
const $=id=>document.getElementById(id);
function render(){
 const s=steps[index];
 $("counter").textContent=`${index+1} / ${steps.length}`;$("layer").textContent=s.layer;$("fill").style.width=`${(index+1)/steps.length*100}%`;
 ["software","rc","ep"].forEach(k=>{$(k).textContent=s[k];$("actor-"+k).classList.toggle("active",s.active===k||(s.layer.includes("数据链路层")&&k!=="software"));});
 $("packet").textContent=s.packet;$("explanation").textContent=s.explanation;
 $("prev").disabled=index===0;$("next").disabled=index===steps.length-1;
}
function stop(){if(timer){clearInterval(timer);timer=null;$("play").textContent="播放";}}
$("prev").onclick=()=>{stop();if(index>0){index--;render();}};
$("next").onclick=()=>{stop();if(index<steps.length-1){index++;render();}};
$("reset").onclick=()=>{stop();index=0;render();};
$("play").onclick=()=>{if(timer){stop();return;}if(index===steps.length-1){index=0;render();}$("play").textContent="暂停";timer=setInterval(()=>{if(index<steps.length-1){index++;render();}else{stop();}},1800);};
document.addEventListener("keydown",e=>{if(e.key==="ArrowLeft")$("prev").click();if(e.key==="ArrowRight")$("next").click();if(e.key===" "){e.preventDefault();$("play").click();}});
render();
