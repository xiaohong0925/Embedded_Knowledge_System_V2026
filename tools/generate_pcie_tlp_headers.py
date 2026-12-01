from generate_pcie_enumeration_figures import Drawing


def field_row(d, x, y, dw, fields, height=92):
    d.text(x - 18, y + height // 2 + 6, dw, 16, "end", True)
    total = sum(weight for _, weight, _ in fields)
    cursor = x
    for label, weight, shaded in fields:
        width = 660 * weight / total
        d.rect(cursor, y, width, height, shaded=shaded, width=1)
        lines = label.split("\n")
        for i, line in enumerate(lines):
            d.text(cursor + width / 2, y + 27 + i * 28, line, 14 if i == 0 else 12, "middle", i == 0)
        cursor += width


def build():
    d = Drawing(1500, 900)
    d.text(750, 42, "32 位地址的 Memory Read Request 与 Completion with Data", 28, "middle", True)
    d.text(750, 77, "完整 3DW 头部：字段名下方标 bit 位宽；每个 DW＝4 字节，像素宽度不按 bit 比例", 18, "middle")

    for x, title, subtitle in [
        (30, "Memory Read Request", "RC → NVMe Endpoint；3DW＝12 B，无数据"),
        (760, "Completion with Data", "NVMe Endpoint → RC；3DW＝12 B，数据＝4 B"),
    ]:
        d.rect(x, 110, 710, 680, shaded=False)
        d.text(x + 355, 145, title, 22, "middle", True)
        d.text(x + 355, 177, subtitle, 16, "middle")

    common = [
        ("Fmt\n3 bit", 0.8, True), ("Type\n5 bit", 0.8, True),
        ("TC\n3 bit", 0.65, False), ("R\n5 bit", 0.65, False),
        ("TD\n1 bit", 0.45, False), ("EP\n1 bit", 0.45, False),
        ("Attr\n2 bit", 0.55, False), ("R\n2 bit", 0.55, False),
        ("Length\n10 bit＝1", 1.25, True),
    ]
    field_row(d, 55, 210, "DW0", common, 100)
    field_row(d, 785, 210, "DW0", common, 100)

    field_row(d, 55, 330, "DW1", [
        ("Requester ID\n16 bit", 2.0, True), ("Tag\n8 bit", 1.0, True),
        ("Last BE\n4 bit", 0.8, False), ("First BE\n4 bit", 0.8, False),
    ])
    field_row(d, 55, 450, "DW2", [("Address[31:2]\n30 bit", 4.0, True), ("00\n2 bit", 0.55, False)])
    field_row(d, 55, 570, "Data", [("无数据载荷\nVS 仍在 Endpoint 中", 1.0, False)], 92)

    field_row(d, 785, 330, "DW1", [
        ("Completer ID\n16 bit", 2.0, False),
        ("Cpl Status\n3 bit＝000", 1.2, True),
        ("BCM\n1 bit＝0", 0.65, False),
        ("Byte Count\n12 bit＝4", 1.2, True),
    ])
    field_row(d, 785, 450, "DW2", [
        ("Requester ID\n16 bit", 2.0, True), ("Tag\n8 bit", 1.0, True),
        ("R\n1 bit", 0.5, False), ("Lower Address\n7 bit", 1.0, False),
    ])
    field_row(d, 785, 570, "Data", [("0x00010400\n4 字节 VS", 1.0, True)], 92)

    d.text(375, 730, "请求：地址＋长度＋回程匹配信息", 17, "middle", True)
    d.text(1115, 730, "完成：状态＋匹配信息＋4 字节结果", 17, "middle", True)
    d.text(750, 805, "R＝保留位。First BE／Last BE 分别标记首末 DW 的有效字节；BCM 在本例为 0。", 17, "middle")
    d.text(750, 845, "依据：AMD WP350 v1.2 第 4 页 Figure 3、AMD PG213 Completion 字段说明；本图是字段布局改绘，不是抓包。", 16, "middle")
    d.save("10.1-pcie-memory-read-tlp-headers")


if __name__ == "__main__":
    build()
