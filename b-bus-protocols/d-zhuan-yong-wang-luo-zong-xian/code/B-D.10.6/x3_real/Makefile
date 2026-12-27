# SPDX-License-Identifier: GPL-2.0
# x3_real — 用户态探针 + 内核控制面骨架，配套 B-D.10.6-A 实战附录
#
#   make            构建 x3_probe（用户态）与 x3_core.ko（内核模块）
#   make probe      只构建用户态探针（无需内核头）
#   make module     只构建内核模块（需内核构建目录，见 KDIR）
#   make clean

KDIR ?= /lib/modules/$(shell uname -r)/build

all: probe module

probe: x3_probe

x3_probe: x3_probe.c
	$(CC) -O2 -Wall -o $@ $<

module:
	$(MAKE) -C $(KDIR) M=$(CURDIR) modules

clean:
	rm -f x3_probe
	$(MAKE) -C $(KDIR) M=$(CURDIR) clean 2>/dev/null || true

# ---- kbuild 部分 ----
obj-m += x3_core.o
