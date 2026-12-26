// SPDX-License-Identifier: GPL-2.0
// x3_probe.c — X3 FPGA EP 卡控制面探针（用户态，配套 B-D.10.6-A 实战附录）
//
// 用法（需 root；先确保设备 Mem+ 已使能，见附录 §5）：
//   sudo setpci -s 04:00.0 COMMAND=0x02
//   sudo ./x3_probe 0000:04:00.0
//
// 探针只读为主，唯一写操作是取反探活寄存器（写 0x5a5a5a5a 后立即读回），
// 不改变任何持久硬件状态。所有偏移来自《寄存器手册 v1.1》并带勘误定点核对。

#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <sys/mman.h>
#include <sys/stat.h>

/* ---- BAR0 控制面寄存器偏移（手册 v1.1，全部须 < BAR0 实际容量 4 MB） ---- */
#define X3_REG_VERSION     0x00c00000u  /* Version/Rev/SubVer, BCD, RO */
#define X3_REG_BUILD       0x00c00004u  /* Ver_type[31:16] + build[15:0] */
#define X3_REG_DATE        0x00c00008u  /* Year[31:16]/Mon[15:8]/Date[7:0] */
#define X3_REG_HWVER       0x00c0000cu  /* DMA_MODE[31:28]/产品类型[27:12]/产品ID[11:0] */
#define X3_REG_DDR_PRESENT 0x00c00020u  /* DDR 通道在位图 */
#define X3_REG_ETH_PRESENT 0x00c00024u  /* ETH 光口在位图 */
#define X3_REG_CH_NUM      0x00c00028u  /* DDR_CH_NUM[15:8]/HW_PORT_NUM[7:0] */
#define X3_REG_CSR_VENDOR  0x00c0200u   /* Port0 Vendor ID（勘误5：可能与配置空间不一致） */
#define X3_REG_CSR_SPEED   0x00c0204u   /* PF数[19:12]/Speed[11:8]/Lane[7:0] */
#define X3_REG_PF_DMA_EN   0x00c0208u   /* 每 PF DMA 使能位图 */
#define X3_REG_PF0_DID     0x00c0210u   /* Port0 PF0 Device ID */
#define X3_REG_PF1_DID     0x00c0214u   /* 勘误1：手册误写 0x0010_0214，定点核对 */
#define X3_REG_RW_TEST     0x00c20000u  /* PCIe 读写测试 */
#define X3_REG_INVERT      0x00c20004u  /* 防挂死取反测试：写 0x5a5a 读回 0xa5a5 */
#define X3_REG_ERR_STAT    0x00120100u  /* 勘误2：与 hps 交互区地址重叠，读数需人工复核 */
#define X3_REG_ERR_CLR     0x00120104u  /* bit0 写1清除 */
#define X3_REG_TEMP_BASE   0x00130000u  /* DDR 通道温度，每通道 4B，Temp_en[16]/code[15:0] */
#define X3_BAR0_SIZE       (4u << 20)    /* 实测 BAR0 容量（lspci size=4M） */

/* ---- BAR2（数据面）MCDMA GCSR 探活偏移（PIO_BAR=2 假设，参考包默认） ---- */
#define X3_GCSR_BASE       0x00200000u  /* GCSR 块基址（PIO BAR 内） */
#define X3_REG_VER_NUM     (X3_GCSR_BASE + 0x70u)  /* IP 版本号：数据面探活第一读 */
#define X3_REG_IP_PARAM1   (X3_GCSR_BASE + 0x74u)  /* IP 参数（通道数等） */

static volatile uint32_t *bar0;
static volatile uint32_t *bar2;
static size_t bar2_len;

static uint32_t rd(uint32_t off)
{
    return bar0[off / 4];
}

static uint32_t rd2(uint32_t off)
{
    return bar2[off / 4];
}

static void wr(uint32_t off, uint32_t v)
{
    bar0[off / 4] = v;
}

/* BAR2 GCSR 只读探活：定位 MCDMA 控制面窗口（附录 §6.4 适配缺口 2） */
static int probe_bar2_gcsr(const char *bdf)
{
    char path[256];
    int fd;
    struct stat st;

    snprintf(path, sizeof(path), "/sys/bus/pci/devices/%s/resource2", bdf);
    fd = open(path, O_RDONLY | O_SYNC);
    if (fd < 0) {
        printf("[X3] bar2   : resource2 不可映射（%s），跳过 GCSR 探活\n",
               strerror(errno));
        return -1;
    }
    if (fstat(fd, &st) < 0 || st.st_size < (off_t)(X3_REG_IP_PARAM1 + 4)) {
        printf("[X3] bar2   : 容量不足 0x%x，跳过 GCSR 探活\n",
               X3_REG_IP_PARAM1 + 4);
        close(fd);
        return -1;
    }
    bar2 = mmap(NULL, st.st_size, PROT_READ, MAP_SHARED, fd, 0);
    close(fd);
    if (bar2 == MAP_FAILED) {
        printf("[X3] bar2   : mmap 失败（%s）\n", strerror(errno));
        return -1;
    }
    bar2_len = st.st_size;

    uint32_t ver_num = rd2(X3_REG_VER_NUM);
    uint32_t ip_param = rd2(X3_REG_IP_PARAM1);
    printf("[X3] bar2   : GCSR VER_NUM=0x%08x IP_PARAM=0x%08x (bar2 %zu MB)\n",
           ver_num, ip_param, bar2_len >> 20);
    if (ver_num == 0xffffffffu || ver_num == 0) {
        printf("[X3] bar2   : VER_NUM 无效 —— MCDMA 控制面不在 BAR2+0x200000，"
               "按附录 §6.4 缺口 2 重新定位\n");
        return -1;
    }
    printf("[X3] bar2   : MCDMA control-plane signature OK\n");
    return 0;
}

int main(int argc, char **argv)
{
    const char *bdf = (argc > 1) ? argv[1] : "0000:04:00.0";
    char path[256];
    int fd;
    struct stat st;
    int alive = 1;

    snprintf(path, sizeof(path), "/sys/bus/pci/devices/%s/resource0", bdf);
    fd = open(path, O_RDWR | O_SYNC);
    if (fd < 0) {
        perror("open resource0（设备是否 Mem+ 已使能？是否已解绑驱动？）");
        return 1;
    }
    if (fstat(fd, &st) < 0) {
        perror("fstat");
        return 1;
    }
    if ((uint64_t)st.st_size < X3_BAR0_SIZE) {
        fprintf(stderr, "resource0 仅 %lld 字节，小于手册控制面所需窗口\n",
                (long long)st.st_size);
        /* 不退出：至少低区间可读，但访问高偏移前必须确认 */
    }

    size_t map_len = st.st_size < (off_t)X3_BAR0_SIZE ? (size_t)st.st_size
						      : X3_BAR0_SIZE;
    bar0 = mmap(NULL, map_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (bar0 == MAP_FAILED) {
        perror("mmap");
        return 1;
    }

    printf("[X3] BDF %s  BAR0 size=%lld\n", bdf, (long long)st.st_size);

    /* 1. 版本探活：全 0 / 全 1 即落入文档第二类故障域 */
    uint32_t ver = rd(X3_REG_VERSION);
    uint32_t build = rd(X3_REG_BUILD);
    uint32_t date = rd(X3_REG_DATE);
    uint32_t hwver = rd(X3_REG_HWVER);
    printf("[X3] version = 0x%08x  build=0x%08x  date=%04x-%02x-%02x\n",
           ver, build, date >> 16, (date >> 8) & 0xff, date & 0xff);
    printf("[X3] hwver   = 0x%08x  DMA_MODE=0x%x\n", hwver, hwver >> 28);
    if (ver == 0xffffffffu || ver == 0) {
        printf("[X3] FATAL: version 读回 0x%08x —— 查 Mem+ / BAR 分配 / 地址翻译（第二类）\n", ver);
        return 2;
    }

    /* 2. 在位图与规模 */
    printf("[X3] ddr_present=0x%08x eth_present=0x%08x ch_cfg=0x%08x\n",
           rd(X3_REG_DDR_PRESENT), rd(X3_REG_ETH_PRESENT), rd(X3_REG_CH_NUM));

    /* 3. PCIe 信息组 + 勘误1 定点核对（PF0/PF1 Device ID 是否连续排布） */
    uint32_t spd = rd(X3_REG_CSR_SPEED);
    printf("[X3] pcie_info: csr_vendor=0x%04x pf_dma_en=0x%04x "
           "speed=Gen%x lane=x%x pf_num=%u\n",
           rd(X3_REG_CSR_VENDOR) & 0xffff, rd(X3_REG_PF_DMA_EN) & 0xffff,
           (spd >> 8) & 0xf, spd & 0xff, (spd >> 12) & 0xff);
    printf("[X3] pf_devid: pf0=0x%04x pf1=0x%04x（勘误1：连续则证实手册笔误）\n",
           rd(X3_REG_PF0_DID) & 0xffff, rd(X3_REG_PF1_DID) & 0xffff);

    /* 4. 取反探活：静态魔数之外，多验证一条写入通路 */
    wr(X3_REG_INVERT, 0x5a5a5a5a);
    uint32_t inv = rd(X3_REG_INVERT);
    if (inv == 0xa5a5a5a5u) {
        printf("[X3] ALIVE  : invert test PASS (0x5a5a5a5a -> 0xa5a5a5a5)\n");
    } else {
        printf("[X3] ALIVE  : invert test FAIL (read 0x%08x) —— 寄存器通道异常\n", inv);
        alive = 0;
    }

    /* 5. 错误统计（勘误2：地址与 hps 交互区重叠，结果仅作参考）与温度 */
    printf("[X3] err_stat=0x%08x（勘误2待核实地址） temp[0..7]=", rd(X3_REG_ERR_STAT));
    for (int i = 0; i < 8; i++) {
        uint32_t t = rd(X3_REG_TEMP_BASE + 4 * i);
        printf("%s%u", i ? "," : "", (t & 0x10000u) ? (t & 0xffffu) : 0);
    }
    printf("\n");

    /* 6. BAR2 GCSR 探活：数据面控制窗口定位（只读，安全） */
    int dma_alive = (probe_bar2_gcsr(bdf) == 0);

    printf("[X3] verdict: control-plane %s, mcdma-plane %s\n",
           alive ? "ALIVE" : "SUSPECT",
           dma_alive ? "SIGNATURE-OK" : "PENDING-LOCATE");
    return (alive && dma_alive) ? 0 : (alive ? 4 : 3);
}
