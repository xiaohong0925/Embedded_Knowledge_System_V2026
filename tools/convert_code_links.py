# -*- coding: utf-8 -*-
"""把裸 HTML <a data-code-viewer ...> 代码链接转成 markdown 链接 + attr_list 写法。

原因：mkdocs 只会重写 markdown 链接的相对路径（结合 url_slug_hook 的 slug 改写），
裸 HTML 的 href 原样透传，导致弹窗 fetch 404。
"""
import re

FILES = [
    r"docs/B. 总线协议/D. 专用网络总线/B-D.10.6_实战PCIe_EP卡BAR访问与DMA驱动开发.md",
    r"docs/B. 总线协议/D. 专用网络总线/B-D.10.5_CXL与PCIe生态扩展.md",
]

# 属性顺序与书中实际一致：href, data-code-viewer, data-code-title, data-code-path, data-code-lines
RE = re.compile(
    r'<a href="([^"]+)" data-code-viewer="true"'
    r' data-code-title="([^"]*)"'
    r' data-code-path="([^"]*)"'
    r' data-code-lines="([^"]*)">(.*?)</a>'
)

def repl(m):
    href, title, path, lines, text = m.groups()
    text = text.strip()
    if not text.startswith("`"):
        text = "`%s`" % text
    return "[{0}]({1}){{: data-code-viewer=\"true\" data-code-title=\"{2}\" data-code-path=\"{3}\" data-code-lines=\"{4}\"}}".format(
        text, href, title, path, lines
    )

total = 0
for f in FILES:
    src = open(f, encoding="utf-8").read()
    out, n = RE.subn(repl, src)
    open(f, "w", encoding="utf-8", newline="\n").write(out)
    total += n
    print("%s: %d 处" % (f, n))
print("total:", total)
