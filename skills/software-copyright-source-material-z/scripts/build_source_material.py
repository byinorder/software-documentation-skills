#!/usr/bin/env python3
"""生成可追溯的单栏源程序Word；成功仍需实际渲染核对。"""
from __future__ import annotations
import argparse
import math
from line_review import program_indices
from runtime_fonts import resolve_fonts, load_font
from safe_io import guard
from pathlib import Path
from source_material_core import digest, read_json, write_json, validate_plan, ordinary_window


def lossless_parts(text, measure, width):
    if not text:
        return [""]
    parts = []
    while text:
        low, high = 1, len(text)
        if measure(text[0]) > width:
            raise ValueError("单个字符超出正文宽度")
        while low < high:
            middle = (low + high + 1) // 2
            if measure(text[:middle]) <= width:
                low = middle
            else:
                high = middle - 1
        parts.append(text[:low])
        text = text[low:]
    return parts


def paginate(records, capacity, minimum=50):
    """以原始行计数的全序列动态规划，末页同样不填充。"""
    n = len(records)
    costs = [len(x["parts"]) for x in records]
    nonblank = [int(bool(x["text"].strip())) for x in records]
    counted = program_indices(records)
    code = [int(x["index"] in counted) for x in records]
    infinity = n + 1
    best, next_index = [infinity] * (n + 1), [None] * (n + 1)
    best[n] = 0
    for i in range(n - 1, -1, -1):
        rows, source_lines = 0, 0
        for j in range(i, n):
            rows += costs[j]
            source_lines += code[j]
            if rows > capacity:
                break
            if source_lines >= minimum and best[j + 1] + 1 <= best[i]:
                best[i], next_index[i] = best[j + 1] + 1, j + 1
    if not n or next_index[0] is None:
        raise ValueError("无法在可读单栏容量内让全部页面达到五十条可识别程序原行，注释、空行及未识别行不计；须调整完整分页或核对特殊情形，不得填充")
    pages, i = [], 0
    while i < n:
        j = next_index[i]
        page = len(pages) + 1
        indices = []
        for record in records[i:j]:
            record["sequence_page"] = page
            indices.append(record["index"])
        pages.append({"sequence_page": page, "record_indices": indices,
                      "program_lines": sum(code[i:j]), "visual_rows": sum(costs[i:j]), "nonblank_original_lines": sum(nonblank[i:j])})
        i = j
    return pages


def make_docx(path, data, pages, records, layout):
    from docx import Document
    from docx.shared import Mm, Pt
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.text import WD_LINE_SPACING
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    margin = layout["margin_mm"]
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Mm(margin)
    section.header_distance = section.footer_distance = Mm(8)
    cols = section._sectPr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        section._sectPr.append(cols)
    cols.set(qn("w:num"), "1")
    normal = doc.styles["Normal"]
    normal.font.name = layout["font_name"]
    normal.font.size = Pt(layout["font_size_pt"])
    normal._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), layout["cjk_font_name"])
    normal.paragraph_format.space_before = normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    normal.paragraph_format.line_spacing = Pt(layout["line_spacing_pt"])
    normal.paragraph_format.widow_control = False
    header = section.header.paragraphs[0]
    header.text = str(data["software_name"]) + " " + str(data["version"])
    for run in header.runs:
        run.font.size = Pt(8)
    footer = section.footer.paragraphs[0]
    footer.alignment = 2
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    mapping = {x["index"]: x for x in records}
    for pnum, page in enumerate(pages):
        first = True
        for index in page["record_indices"]:
            for part in mapping[index]["parts"]:
                paragraph = doc.add_paragraph()
                paragraph.paragraph_format.page_break_before = pnum > 0 and first
                paragraph.add_run(part)
                first = False
    doc.save(path)


def prepare(records, data, font_path, cjk_font_path):
    from functools import lru_cache
    layout = {"font_name": "Consolas", "cjk_font_name": "SimSun", "font_size_pt": 9,
              "line_spacing_pt": 10.5, "margin_mm": 18, "columns": 1, **data.get("layout", {})}
    size, spacing, margin = [float(layout[k]) for k in ("font_size_pt", "line_spacing_pt", "margin_mm")]
    if size <= 0 or spacing < size or not 8 <= margin <= 35:
        raise ValueError("字号、行距或页边距不适合固定单栏分页")
    scale = 8
    latin = load_font(font_path, round(size * scale))
    cjk = load_font(cjk_font_path, round(size * scale))
    for key, font in (("font_name", latin), ("cjk_font_name", cjk)):
        if key not in data.get("layout", {}):
            layout[key] = font.getname()[0]
    @lru_cache(maxsize=8192)
    def char_width(c):
        return (latin if ord(c) < 256 else cjk).getlength(c) / scale
    def measure(text):
        # 与Word字体替代仍可能不同，预留宽度并要求实际渲染核对。
        return sum(char_width(c) for c in text.replace("\t", "    "))
    width = (210 - 2 * margin) * 72 / 25.4 - 8
    capacity = math.floor(((297 - 2 * margin) * 72 / 25.4 - 8) / spacing)
    if capacity < 50:
        raise ValueError("设计行容量低于五十，请调整可读排版")
    for record in records:
        record["parts"] = lossless_parts(record["text"], measure, width)
    return layout, capacity


def design(records, capacity):
    pages = paginate(records, capacity)
    window = ordinary_window(len(pages))
    selected_pages = [pages[n - 1] for n in window]
    selected = []
    mapping = {x["index"]: x for x in records}
    for pnum, page in enumerate(selected_pages, 1):
        selected.extend(dict(mapping[i], submission_page=pnum) for i in page["record_indices"])
    return pages, window, selected_pages, selected


def generate(plan_path, output, font_path, cjk_font_path, full_document=False):
    data = read_json(plan_path)
    report, records = validate_plan(data, plan_path)
    if report["status"] != "pass":
        raise ValueError("计划尚未通过：" + "；".join(report["errors"] + report["unverified"]))
    output = Path(output).resolve()
    if output.is_relative_to(Path(data["project_root"]).expanduser().resolve()):
        raise ValueError("输出必须位于冻结源码目录之外，不能污染申请版本")
    font_path, cjk_font_path = resolve_fonts(font_path, cjk_font_path)
    targets = [output/"源程序鉴别材料-提交版.docx", output/"material-evidence.json"]
    if full_document:
        targets.append(output/"完整打印序列-仅内部核对.docx")
    guard(targets, [plan_path, font_path, cjk_font_path], [data["project_root"]])
    layout, capacity = prepare(records, data, font_path, cjk_font_path)
    pages, window, selected_pages, selected = design(records, capacity)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "源程序鉴别材料-提交版.docx"
    make_docx(path, data, selected_pages, records, layout)
    if full_document:
        make_docx(output / "完整打印序列-仅内部核对.docx", data, pages, records, layout)
    def pack(rows):
        return [{**{k: v for k, v in row.items() if k not in ("text", "parts", "line_kind")},
                 "part_lengths": [len(p) for p in row["parts"]]} for row in rows]
    evidence = {"schema_version": 3, "status": "generation_only", "plan_sha256": digest(plan_path),
                "snapshot_id": data["snapshot_id"], "document_sha256": digest(path), "source_files": report["source_files"],
                "layout": layout, "font_files": [{"sha256": digest(font_path)}, {"sha256": digest(cjk_font_path)}],
                "designed_capacity": capacity, "full_records": pack(records), "full_pages": pages,
                "submission_sequence_pages": window, "selected_records": pack(selected)}
    if full_document:
        evidence["full_document_sha256"] = digest(output / "完整打印序列-仅内部核对.docx")
    write_json(output / "material-evidence.json", evidence)
    return path


def main():
    parser = argparse.ArgumentParser(description="无损生成单栏源程序Word；须后续实际渲染")
    parser.add_argument("plan")
    parser.add_argument("--output", required=True)
    parser.add_argument("--font-path")
    parser.add_argument("--cjk-font-path")
    parser.add_argument("--full-document", action="store_true")
    args = parser.parse_args()
    try:
        path = generate(Path(args.plan), args.output, args.font_path, args.cjk_font_path, args.full_document)
        print(str(path))
        print("generation_only：请实际导出PDF并运行最终校验")
        return 0
    except (ValueError, OSError, ImportError, TypeError, AttributeError, KeyError) as exc:
        print("生成失败：" + str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
