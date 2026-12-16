---
name: embedded-book-authoring
description: 在《嵌入式 Linux 知识体系 V2026》项目中规划、新写正文、局部修补、复检、整篇重写、跨章职责调整、Framework Lab 创建或修改以及章节验收时使用。按最小资料集恢复任务并选择验收范围，不用于与本书无关的一般问答或纯代码任务。
---

# 嵌入式书写任务路由

本技能只负责低轮次路由，不携带另一套写作规则。`agent.md` 与 `plan.md` 是唯一规则真源。

## 建立最小上下文（第一轮并行读完）

1. 并行读取 `agent.md`、`plan.md`、目标正文及直接前后文，检查 `git status --short` 保留他人修改。
2. 按 `agent.md` §2 最多追加一类领域资料，且只读当前篇目对应条目。
3. 内核与 SDK 源码定位优先用 `python tools/kfind.py [-s v6.6|v6.18|rk6.1|rkuboot] <符号名> [--show 40]` 毫秒级直达文件路径与行号（`-s v6.6` 为项目默认缓存，`-s v6.18` 为本地完整 Linux 6.18.68，`-s rk6.1` 为 RK3576 SDK kernel-6.1，`-s rkuboot` 为 RK3576 U-Boot；查 RK3576 定制项先看 `D:\HongWork\MySelf\MyKnowledge\rk3576_sdk\代码索引-AI速查.md`），再用 `read` 配合 `offset/limit` 只读必要切片；长设计归档先 `grep` 定位，严禁全文通读。
4. 若 `reviews/sections/<节号>.json` 已存在，仅作证据恢复；T0/T1 日常任务不刷新、不运行 `check_review.py`。
5. 按 `agent.md` §13 判定 T0～T4 影响面，选择对应验收范围。

## 按任务选择规则入口

| 当前任务特征 | 对应入口 |
|---|---|
| 机制理解（协议/扫描/地址/寄存器/状态机） | `agent.md` §12.1（80/20 第一性直觉 + 先过程后结构体）与 §12.8（6 色语义彩图 / 交互沙盘配方） |
| 手册参数改变接线、命令、地址或判断 | `agent.md` §12.2、§12.8 首次依赖与证据链 |
| 用户态操作进入内核框架或驱动 | `agent.md` §12.1、§12.4 先全路后局部 |
| 命令操作、调试或破坏性实验 | `agent.md` §12.7 与 `plan.md` R29 |
| 自有程序或代码密集页 | `agent.md` §12.6、`plan.md` R26/R27；Framework Lab 先读 `docs/00-模板/framework-lab-template/README.md` |
| 终稿 1～2 轮高阶润色 | `agent.md` §13.2，不重挖源码与画图，只做直觉提炼、删冗和顺序校正 |

## 执行与低轮次验收

1. 先出诊断与方案，用户确认后整块落盘；已确认方案或终稿润色不重复全量诊断。
2. 改完后统一执行单命令静态检查：
   ```bash
   "/c/Users/75672/AppData/Local/Python/pythoncore-3.14-64/python.exe" tools/check_section_quick.py "<目标.md>"
   ```
   有新增/修改 SVG 预览 PNG 时，用 `read` 回读确认无乱码、无裁切。
3. T0/T1 不默认运行全站构建、浏览器检查或刷新验收 JSON；T2/T3 需要构建时统一使用项目 Python：
   ```bash
   "/c/Users/75672/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m mkdocs build --strict
   ```
4. 汇报分别登记文档构建、浏览器（未执行写 `not_verified（待统一桌面验收）`，不做窄屏）、教学代码编译、目标运行与硬件测量。
