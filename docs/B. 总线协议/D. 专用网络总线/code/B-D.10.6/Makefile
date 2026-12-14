# 文件：code/B-D.10.6/Makefile（Linux v6.6 外部内核模块构建脚本）
obj-m += ep_card_demo.o

KDIR ?= /lib/modules/$(shell uname -r)/build
PWD  := $(shell pwd)

all:
	$(MAKE) -C $(KDIR) M=$(PWD) modules

clean:
	$(MAKE) -C $(KDIR) M=$(PWD) clean
