# -*- coding: utf-8 -*-
"""把 如何阅读本书.md 中写死 slug 的裸 HTML 跨页链接转成 markdown 链接。

mkdocs 只会重写 markdown 链接以匹配 slug 钩子改写后的输出路径；
裸 HTML 的 href 原样透传，slug 表一变就会 404。
链接位于 HTML 列表内，因此同时给 <ol class="route-list"> 加 markdown="1"（md_in_html），
让 <li> 内的 markdown 链接被解析。
"""
import re

FILE = r"docs/00-阅读指南/如何阅读本书.md"
BASE = "../"  # 当前文件在 docs/00-阅读指南/ 下，所有目标都在 docs/ 一级子目录

HREF_MAP = {
    "../../01-boot-and-run/ch01-board/":        "01-系统启动与运行/第1章 认识你的开发板/README.md",
    "../../01-boot-and-run/ch02-toolchain/":    "01-系统启动与运行/第2章 交叉编译与工具链/README.md",
    "../../01-boot-and-run/ch03-bootloader/":   "01-系统启动与运行/第3章 Bootloader：系统的第一段代码/README.md",
    "../../01-boot-and-run/ch05-rootfs-init/":  "01-系统启动与运行/第5章 根文件系统与初始化/README.md",
    "../../01-boot-and-run/ch06-first-led/":    "01-系统启动与运行/第6章 第一个外设：点亮LED/README.md",
    "../../02-core-mechanism/ch07-boot-chain/": "02-核心机制深度解析/第7章 启动链深度解析/README.md",
    "../../02-core-mechanism/ch08-process-sched/": "02-核心机制深度解析/第8章 进程与调度/README.md",
    "../../02-core-mechanism/ch10-interrupt-time/": "02-核心机制深度解析/第10章 中断与时间/README.md",
    "../../02-core-mechanism/ch11-device-model/": "02-核心机制深度解析/第11章 设备模型/README.md",
    "../../02-core-mechanism/ch12-filesystem/": "02-核心机制深度解析/第12章 文件系统/README.md",
    "../../03-design-decisions/":               "03-系统设计与决策/README.md",
    "../../03-design-decisions/ch16-kernel-version/": "03-系统设计与决策/第16章 内核版本与启动架构设计/README.md",
    "../../04-system-thinking/":                "04-系统思维与全链路实战/README.md",
    "../../04-system-thinking/ch23-debugging/": "04-系统思维与全链路实战/第23章 系统调试方法论/README.md",
    "../../04-system-thinking/ch24-boot-optimization/": "04-系统思维与全链路实战/第24章 启动全链路优化/README.md",
    "../../05-frontier/":                       "05-前沿技术与行业视野/README.md",
    "../../d-qu-dong-kai-fa-shi-zhan/":         "D. 驱动开发实战/README.md",
    "../../b-bus-protocols/":                   "B. 总线协议/README.md",
}

src = open(FILE, encoding="utf-8").read()

def repl(m):
    href, text = m.group(1), m.group(2)
    if href not in HREF_MAP:
        raise SystemExit("未映射的 href: %s" % href)
    return "[{0}](<{1}{2}>)".format(text, BASE, HREF_MAP[href])

out, n = re.subn(r'<a href="([^"]+)">([^<]+)</a>', repl, src)
out = out.replace('<ol class="route-list">', '<ol class="route-list" markdown="1">')
n_ol = out.count('<ol class="route-list" markdown="1">')
open(FILE, "w", encoding="utf-8", newline="\n").write(out)
print("links converted: %d, ol markdown=1: %d" % (n, n_ol))
