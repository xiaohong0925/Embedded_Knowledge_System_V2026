# E.1.4 网口连通与 NFS/TFTP 调试环境

> 阶段 0 · 动作 4 | 目标：打通开发板与 Ubuntu 宿主机之间的网络连接与文件共享，告别拔卡拷贝

## <span class="blue"> 本节导读

本节完成开发板与 Ubuntu 宿主机的组网验证，并配通 NFS 目录挂载（以及可选的 SSH/SCP 与 TFTP）。打通后，PC 端编译好的程序无需拷贝，开发板直接从挂载目录执行。

---

## <span class="blue"> 网络拓扑选择 [B]

两种常见接法，二选一即可：

- **接法 A（最省心，推荐）**：PC 与开发板 `ENET1`（或 `ENET2`）同时用网线连到家里同一个路由器；VMware 虚拟机网卡设为**桥接模式（Bridged）**，三者自然处于同一网段。
- **接法 B（网线直连）**：开发板直接插到 PC 网口（或 USB 转网口），手动为 Windows 网卡、Ubuntu 桥接网卡、开发板网卡分配同一网段的静态 IP（例如 `192.168.137.x` 或 `192.168.10.x`）。

---

## <span class="blue"> 第 1 步：验证板子与 Ubuntu `ping` 互通 [B]

在开发板串口终端查看网卡状态与 IP：

```bash
ifconfig -a
```

若 `eth0` 未获取 IP，可先尝试 DHCP 或手动配置静态 IP（以实际网段为准）：

```bash
# 示例：手动配置静态 IP 并拉起网口
ifconfig eth0 192.168.1.50 netmask 255.255.255.0 up
```

测试与 Ubuntu 宿主机的连通性：

```bash
ping -c 3 <你的Ubuntu主机IP>
```

预期看到 3 条连续回复且 `0% packet loss`。若不通，依次检查：网线指示灯是否亮起、VMware 桥接是否绑定了正确的物理网卡、Windows/Ubuntu 防火墙（`ufw`）是否拦截 ICMP。

---

## <span class="blue"> 第 2 步：配置并挂载 NFS 共享目录 [B→I]

### Ubuntu 宿主机端操作

1. 安装 NFS 服务并创建工作目录：

```bash
sudo apt update && sudo apt install -y nfs-kernel-server
mkdir -p ~/robot_work
```

2. 在 `/etc/exports` 末尾追加共享规则（将 `<用户名>` 替换为实际用户名）：

```text
# 文件名：/etc/exports（节选，末尾追加一行）
/home/<用户名>/robot_work *(rw,sync,no_root_squash)
```

3. 重启 NFS 服务生效：

```bash
sudo /etc/init.d/nfs-kernel-server restart
```

### i.MX6ULL 开发板端挂载验证

在板子串口终端执行挂载命令：

```bash
mount -t nfs -o nolock,nfsvers=3 <Ubuntu主机IP>:/home/<用户名>/robot_work /mnt
ls -la /mnt
```

无报错且能列出 Ubuntu `~/robot_work` 里的文件，即表示 NFS 打通。

> ⚠️ 如果报错 `mount: mounting ... failed: Protocol not supported` 或超时，通常是新版 Ubuntu 默认关闭了 NFSv2/v3 兼容协议；可在 Ubuntu `/etc/default/nfs-kernel-server` 中补充 `--nfs-version 3` 并重启服务，或先用 `scp` 临时过渡。

---

## <span class="blue"> 可选加分项：TFTP 与 SSH [I]

- **SSH**：确认板子是否已跑 `sshd`（`ps | grep ssh`），若已开启，后续可直接从 PC 用 `ssh root@<板子IP>` 多开终端，不再受限于单路串口。
- **TFTP**：阶段 0 可暂缓；等后续需要频繁修改设备树（`.dtb`）和内核（`zImage`）时，再按正点原子手册在 Ubuntu 配好 `tftpd-hpa`，实现 U-Boot 网络启动。

---

## <span class="blue"> 实战踩坑与网络配置记录（自己填充） [B]

### 固定网络参数备忘

- **采用的组网方式**：`待填写（接路由器 / 网线直连）`
- **Ubuntu 宿主机 IP**：`待填写`
- **i.MX6ULL 开发板 IP（eth0 / eth1）**：`待填写`
- **NFS 一键挂载命令**：`待填写（贴上自己验证通过的完整命令）`

### 踩坑记录表

| 日期 | 现象 / 报错信息 | 排查过程与根因 | 最终解决办法 |
|---|---|---|---|
| `YYYY-MM-DD` | *示例：Ubuntu 能 ping 通 Windows，但 ping 不通开发板* | *VMware 桥接模式自动选到了 Wi-Fi 网卡而非有线网卡* | *在 VMware 虚拟网络编辑器中手动绑定有线网卡* |
| | | | |
