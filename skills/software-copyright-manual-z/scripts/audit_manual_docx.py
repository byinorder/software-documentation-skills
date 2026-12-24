#!/usr/bin/env python3
"""检查软著说明书DOCX的主要内容结构和参考版式。"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import zipfile
from collections import Counter
from io import BytesIO
from pathlib import Path
from safe_io import check_outputs
from xml.etree import ElementTree as ET

try:
    from PIL import Image
except ImportError:  # 图片尺寸检查降级，不影响其他审查
    Image = None


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="审核软著说明书DOCX内容结构和Word格式")
    parser.add_argument("docx", help="需要审核的docx文件")
    parser.add_argument("--software-name", default="")
    parser.add_argument("--version", default="")
    parser.add_argument("--risk-term", action="append", default=[])
    parser.add_argument("--json-out")
    parser.add_argument("--md-out")
    parser.add_argument("--allow-placeholders", action="store_true")
    parser.add_argument("--module-layout", choices=["labeled", "integrated"], default="labeled",
                        help="labeled检查默认标签；integrated允许融合叙述，内容仍须人工核对")
    parser.add_argument("--operation-chapter", type=int, default=4)
    parser.add_argument("--format-profile", choices=["default", "custom"], default="default",
                        help="default核对内置版式；custom保留通用检查，指定模板另行核对")
    parser.add_argument("--operation-layout", choices=["numbered", "free"], default="numbered",
                        help="free不要求编号动作形式，仍须通过证据图核对任务覆盖")
    parser.add_argument("--fail-on-issues", action="store_true",
                        help="发现结构问题时返回非零退出码；语境候选仍须实际核对")
    return parser.parse_args()


def attr(node, name: str, default=None):
    return node.get(W + name, default) if node is not None else default


def child(node, tag: str):
    return node.find(W + tag) if node is not None else None


def paragraph_text(p) -> str:
    return "".join((x.text or "") for x in p.iter() if x.tag in {W + "t", W + "instrText"})


def numbered_texts(paragraphs, numbering_root, styles_root):
    """还原一级十进制列表的可见编号，避免把Word真实列表误判为缺少编号。"""
    definitions = {}
    if numbering_root is not None:
        abstracts = {attr(n, "abstractNumId"): n for n in numbering_root.findall(W + "abstractNum")}
        for n in numbering_root.findall(W + "num"):
            abstract = abstracts.get(attr(child(n, "abstractNumId"), "val"))
            if abstract is None:
                continue
            for lvl in abstract.findall(W + "lvl"):
                level = attr(lvl, "ilvl", "0")
                if level != "0" or attr(child(lvl, "numFmt"), "val") != "decimal":
                    continue
                start = int(attr(child(lvl, "start"), "val", "1"))
                label = attr(child(lvl, "lvlText"), "val", "%1.")
                for override in n.findall(W + "lvlOverride"):
                    if attr(override, "ilvl") == level:
                        start = int(attr(child(override, "startOverride"), "val", str(start)))
                definitions[(attr(n, "numId"), level)] = (start, label)
    styles = {attr(s, "styleId"): s for s in styles_root.findall(W + "style")}
    counters = {}
    texts, prefixes = [], []
    for p in paragraphs:
        text = paragraph_text(p).strip()
        ppr = child(p, "pPr")
        numpr = child(ppr, "numPr")
        sid = attr(child(ppr, "pStyle"), "val", "")
        seen = set()
        while numpr is None and sid and sid not in seen:
            seen.add(sid)
            style = styles.get(sid)
            if style is None:
                break
            numpr = child(child(style, "pPr"), "numPr")
            sid = attr(child(style, "basedOn"), "val", "")
        key = (attr(child(numpr, "numId"), "val"), attr(child(numpr, "ilvl"), "val", "0"))
        prefix = ""
        if key in definitions:
            start, label = definitions[key]
            counters[key] = counters.get(key, start - 1) + 1
            prefix = label.replace("%1", str(counters[key])) + " "
        texts.append(prefix + text)
        prefixes.append(len(prefix))
    return texts, prefixes


def operation_run_checks(p, heading_length, prefix_length, styles, defaults):
    """检查真实文本中的动作名与正文；列表自动编号由Word定义控制。"""
    ppr = child(p, "pPr")
    offset = prefix_length
    heading_bold, body_plain = True, False
    for run in p.findall(W + "r"):
        text = "".join(x.text or "" for x in run.findall(".//" + W + "t"))
        is_bold = effective_bold(p, run, styles, defaults)
        end = offset + len(text)
        if offset < heading_length and text.strip() and not is_bold:
            heading_bold = False
        if end > heading_length and text[max(0, heading_length - offset):].strip() and not is_bold:
            body_plain = True
        offset = end
    return heading_bold, body_plain


def style_maps(styles_root):
    styles = {}
    defaults = {"pPr": None, "rPr": None}
    doc_defaults = styles_root.find(W + "docDefaults")
    if doc_defaults is not None:
        pdef = doc_defaults.find("./" + W + "pPrDefault/" + W + "pPr")
        rdef = doc_defaults.find("./" + W + "rPrDefault/" + W + "rPr")
        defaults = {"pPr": pdef, "rPr": rdef}
    for s in styles_root.findall(W + "style"):
        sid = attr(s, "styleId", "")
        styles[sid] = {
            "pPr": s.find(W + "pPr"),
            "rPr": s.find(W + "rPr"),
            "basedOn": attr(s.find(W + "basedOn"), "val", ""),
        }
    return styles, defaults


def merge_prop(direct, style, default, tag: str):
    for source in (direct, style, default):
        value = child(source, tag)
        if value is not None:
            return value
    return None


def first_text_run(p):
    for r in p.findall(W + "r"):
        text = "".join((x.text or "") for x in r.findall(".//" + W + "t"))
        if text:
            return r, text
    return None, ""


def style_chain(identifier, styles):
    """最近样式优先；循环或缺失的继承关系在此终止。"""
    seen = set()
    while identifier in styles and identifier not in seen:
        seen.add(identifier)
        style = styles[identifier]
        yield style
        identifier = style.get("basedOn", "")


def paragraph_sources(p, styles, defaults):
    ppr = child(p, "pPr")
    chain = list(style_chain(attr(child(ppr, "pStyle"), "val", ""), styles))
    return [ppr, *(s.get("pPr") for s in chain), defaults.get("pPr")]


def run_sources(p, run, styles, defaults):
    ppr = child(p, "pPr")
    rpr = child(run, "rPr")
    character = list(style_chain(attr(child(rpr, "rStyle"), "val", ""), styles))
    paragraph = list(style_chain(attr(child(ppr, "pStyle"), "val", ""), styles))
    return [rpr, *(s.get("rPr") for s in character),
            *(s.get("rPr") for s in paragraph), defaults.get("rPr")]


def property_value(sources, tag, attribute="val", default=None):
    """复合属性按单个属性继承，显式零值仍覆盖上级。"""
    for source in sources:
        value = attr(child(source, tag), attribute)
        if value is not None:
            return value
    return default


def effective_bold(p, run, styles, defaults):
    sources = run_sources(p, run, styles, defaults)
    direct = child(sources[0], "b")
    if direct is not None:
        return attr(direct, "val", "1") not in {"0", "false", "off"}
    # b在样式中是切换属性；上级加粗与下级加粗同时出现会取消加粗。
    base = child(defaults.get("rPr"), "b")
    enabled = base is not None and attr(base, "val", "1") not in {"0", "false", "off"}
    for source in reversed(sources[1:-1]):
        value = child(source, "b")
        if value is not None and attr(value, "val", "1") not in {"0", "false", "off"}:
            enabled = not enabled
    return enabled


def effective_format(p, styles, defaults):
    ppr = p.find(W + "pPr")
    sid = attr(child(ppr, "pStyle"), "val", "")
    run, _ = first_text_run(p)
    rs = run_sources(p, run, styles, defaults)
    ps = paragraph_sources(p, styles, defaults)
    return {
        "style": sid,
        "eastAsia": property_value(rs, "rFonts", "eastAsia", ""),
        "ascii": property_value(rs, "rFonts", "ascii", ""),
        "size": int(property_value(rs, "sz", default="0")),
        "bold": effective_bold(p, run, styles, defaults),
        "alignment": property_value(ps, "jc", default=""),
        "before": int(property_value(ps, "spacing", "before", "0")),
        "after": int(property_value(ps, "spacing", "after", "0")),
        "line": int(property_value(ps, "spacing", "line", "0")),
        "firstLine": int(property_value(ps, "ind", "firstLine", "0")),
    }


def add_issue(issues, severity: str, location: str, problem: str, suggestion: str) -> None:
    issues.append({
        "severity": severity,
        "location": location,
        "problem": problem,
        "suggestion": suggestion,
    })


def close(actual: int, expected: int, tolerance: int = 25) -> bool:
    return abs(actual - expected) <= tolerance


def prose_indent_matches(p, styles, defaults):
    """核对内置显式编号布局；真实列表的位置由列表定义和视觉检查确认。"""
    ppr = child(p, "pPr")
    sources = [ppr]
    sid = attr(child(ppr, "pStyle"), "val", "")
    seen = set()
    while sid in styles and sid not in seen:
        seen.add(sid)
        source = styles[sid]
        sources.append(source.get("pPr"))
        sid = source.get("basedOn", "")
    sources.append(defaults.get("pPr"))
    indents = [child(source, "ind") for source in sources]
    first = None
    for ind in indents:
        if ind is None:
            continue
        if any(attr(ind, name) is not None for name in ("hanging", "hangingChars")):
            return False
        if attr(ind, "firstLineChars") is not None:
            # 字符单位按内置12磅正文两字符检查，不换算用户模板。
            first = close(int(attr(ind, "firstLineChars")), 200, 10)
            break
        if attr(ind, "firstLine") is not None:
            first = close(int(attr(ind, "firstLine")), 482, 5)
            break
    for names in (("startChars", "leftChars", "start", "left"),
                  ("endChars", "rightChars", "end", "right")):
        for ind in indents:
            present = next((attr(ind, name) for name in names if attr(ind, name) is not None), None)
            if present is not None:
                if int(present) != 0:
                    return False
                break
    return bool(first)


def main() -> int:
    args = parse_args()
    path = Path(args.docx).expanduser().resolve()
    if not path.is_file():
        raise SystemExit("文件不存在: " + str(path))
    if path.suffix.lower() != ".docx":
        raise SystemExit("只支持docx文件")

    json_out = Path(args.json_out).expanduser().resolve() if args.json_out else path.with_suffix(".audit.json")
    md_out = Path(args.md_out).expanduser().resolve() if args.md_out else path.with_suffix(".audit.md")
    check_outputs([args.json_out or json_out, args.md_out or md_out], [path])
    issues = []
    review_notes = []

    def profile_issue(*values):
        if args.format_profile == "default":
            add_issue(*values)

    try:
        zf = zipfile.ZipFile(path)
        document_root = ET.fromstring(zf.read("word/document.xml"))
        styles_root = ET.fromstring(zf.read("word/styles.xml"))
    except Exception as exc:
        raise SystemExit("DOCX包或XML无效: " + str(exc))

    styles, defaults = style_maps(styles_root)
    body = document_root.find(W + "body")
    paragraphs = list(body.iter(W + "p")) if body is not None else []
    numbering_root = ET.fromstring(zf.read("word/numbering.xml")) if "word/numbering.xml" in zf.namelist() else None
    texts, numbered_prefixes = numbered_texts(paragraphs, numbering_root, styles_root)
    full_text = "\n".join(texts)

    sect = body.find(W + "sectPr") if body is not None else None
    pg_size = child(sect, "pgSz")
    margins = child(sect, "pgMar")
    if pg_size is None or not close(int(attr(pg_size, "w", "0")), 11906, 35) or not close(int(attr(pg_size, "h", "0")), 16838, 35):
        profile_issue(issues, "中", "页面设置", "纸张尺寸不是A4纵向参考值。", "设置为21.00厘米×29.70厘米A4纵向。")
    expected_margins = {"top": 1440, "bottom": 1440, "left": 1797, "right": 1797, "header": 720, "footer": 720}
    if margins is None:
        profile_issue(issues, "中", "页面设置", "未读取到页边距。", "按参考版式设置页边距和页眉页脚距离。")
    else:
        for key, expected in expected_margins.items():
            actual = int(attr(margins, key, "0"))
            if not close(actual, expected, 35):
                profile_issue(issues, "一般", "页面设置", f"{key}边距为{actual} twip，与参考值{expected}不一致。", "统一为参考版式参数。")

    header_texts = []
    footer_texts = []
    for name in zf.namelist():
        if re.fullmatch(r"word/header\d+\.xml", name):
            root = ET.fromstring(zf.read(name))
            header_texts.append("".join((x.text or "") for x in root.iter() if x.tag == W + "t"))
        if re.fullmatch(r"word/footer\d+\.xml", name):
            root = ET.fromstring(zf.read(name))
            footer_texts.append("".join((x.text or "") for x in root.iter() if x.tag in {W + "t", W + "instrText"}))
    expected_header = args.software_name + args.version
    if expected_header and not any(expected_header in x for x in header_texts):
        profile_issue(issues, "高", "页眉", "页眉未找到指定的软件全称和版本号。", "将所有页眉统一为软件全称加版本号。")
    if not footer_texts or not any("PAGE" in x.upper() for x in footer_texts):
        profile_issue(issues, "中", "页脚", "页脚未找到自动PAGE页码域。", "使用居中的自动页码域，避免手工输入页码。")

    if not args.allow_placeholders and ("{{" in full_text or "}}" in full_text):
        review_notes.append("检测到双花括号，需区分未替换占位符与正文中合法的模板语法或原样技术内容。")
    if body is not None and body.findall(".//" + W + "tbl"):
        review_notes.append("文档含表格，需检查列宽、跨页和单元格内容；存在表格本身不属于缺陷。")
    if any(x == "目录" for x in texts) or " TOC " in full_text:
        profile_issue(issues, "一般", "全文", "文档包含目录。", "参考版式默认不设置目录；用户明确要求时保留。")
    if document_root.findall(".//" + W + "ins") or document_root.findall(".//" + W + "del"):
        add_issue(issues, "高", "全文", "文档含修订标记。", "交付前接受或拒绝所有修订并复核正文。")
    if any(name.startswith("word/comments") for name in zf.namelist()):
        add_issue(issues, "中", "全文", "文档含批注。", "提交版删除全部批注。")

    if args.software_name and args.software_name not in full_text and not any(args.software_name in x for x in header_texts):
        add_issue(issues, "高", "全文", "未找到指定的软件全称。", "核对封面、页眉和正文的软件名称。")
    if args.version and args.version not in full_text and not any(args.version in x for x in header_texts):
        add_issue(issues, "高", "全文", "未找到指定的版本号。", "核对封面、页眉、正文和截图版本。")
    for term in args.risk_term:
        count = full_text.lower().count(term.lower())
        if count:
            review_notes.append(f"指定检索词“{term}”出现{count}次，需结合来源核对，不能仅按命中判为错误。")

    heading1 = re.compile(r"^[一二三四五六七八九十百]+、")
    heading2 = re.compile(r"^\d+\.\d+\s+")
    caption_re = re.compile(r"^图\s*(\d+)(?:[-－](\d+))?\s+")
    operation_re = re.compile(r"^(\d+)[.．]\s*([^\d\s][^。]*。)")
    environment_re = re.compile(r"^（\d+）")
    labels = ["功能说明", "页面内容", "操作方式", "特色功能", "特色模型", "页面作用"]
    caption_numbers = []
    module_sections = []
    current_module = None

    for index, (p, text_value) in enumerate(zip(paragraphs, texts), start=1):
        if not text_value:
            continue
        fmt = effective_format(p, styles, defaults)
        if args.software_name and text_value == args.software_name:
            if fmt["eastAsia"] != "宋体" or fmt["size"] != 48 or not fmt["bold"] or fmt["alignment"] != "center":
                profile_issue(issues, "一般", f"段落{index}", "封面软件名称格式不符合宋体24磅加粗居中。", "统一封面标题格式。")
        elif heading1.match(text_value):
            if current_module:
                module_sections.append(current_module)
                current_module = None
            if fmt["eastAsia"] != "黑体" or fmt["size"] != 32 or not fmt["bold"]:
                profile_issue(issues, "一般", f"段落{index}", f"一级标题“{text_value}”字体或字号不符合黑体16磅加粗。", "统一使用软著一级标题样式。")
        elif heading2.match(text_value):
            if current_module:
                module_sections.append(current_module)
                current_module = None
            if text_value.startswith(str(args.operation_chapter) + "."):
                current_module = {"heading": text_value, "labels": [], "operations": [], "paragraphs": []}
            if fmt["eastAsia"] != "黑体" or fmt["size"] != 30 or not fmt["bold"]:
                profile_issue(issues, "一般", f"段落{index}", f"二级标题“{text_value}”字体或字号不符合黑体15磅加粗。", "统一使用软著二级标题样式。")
        else:
            for label in labels:
                if text_value.startswith(label + "："):
                    if current_module:
                        current_module["labels"].append(label)
                    if fmt["eastAsia"] != "宋体" or fmt["size"] != 24 or not fmt["bold"]:
                        profile_issue(issues, "一般", f"段落{index}", f"模块标签“{label}”格式不符合宋体12磅加粗。", "统一模块分点标签和正文格式。")
                    break
        if current_module and not heading2.match(text_value):
            current_module["paragraphs"].append({"index": index, "text": text_value})
            operation = operation_re.match(text_value)
            if operation and args.operation_layout == "numbered":
                current_module["operations"].append(int(operation.group(1)))
                if not numbered_prefixes[index - 1] and not prose_indent_matches(p, styles, defaults):
                    profile_issue(issues, "一般", f"段落{index}", "同段编号操作的有效缩进不符合内置正文约定。", "首行缩进0.85厘米或内置12磅正文2字符，左右整段缩进为0；核对直接格式和样式继承。")
                if not text_value[operation.end():].strip():
                    add_issue(issues, "一般", f"段落{index}", "编号动作名与正文未在同一段。", "将动作名和对应正文连写，续段可单独保留。")
                else:
                    heading_bold, body_plain = operation_run_checks(p, operation.end(), numbered_prefixes[index - 1], styles, defaults)
                    if not heading_bold or not body_plain:
                        add_issue(issues, "一般", f"段落{index}", "编号动作名或正文加粗范围不符合约定。", "动作名称加粗，解释正文不全段加粗。")
            sid = attr(child(child(p, "pPr"), "pStyle"), "val", "")
            if sid == "软著操作续段" and not prose_indent_matches(p, styles, defaults):
                profile_issue(issues, "一般", f"段落{index}", "操作自然续段的有效缩进不符合内置正文约定。", "续段继承操作正文缩进，清除冲突的直接格式。")
        if caption_re.match(text_value):
            caption = caption_re.match(text_value)
            caption_numbers.append("图" + caption.group(1) + ("-" + caption.group(2) if caption.group(2) else ""))
            if fmt["eastAsia"] != "宋体" or fmt["size"] != 21 or fmt["alignment"] != "center":
                profile_issue(issues, "一般", f"段落{index}", f"图题“{text_value}”格式不符合宋体10.5磅居中。", "统一使用软著图题样式。")
        elif environment_re.match(text_value):
            if fmt["eastAsia"] != "宋体" or fmt["size"] != 24 or fmt["alignment"] not in {"left", ""}:
                profile_issue(issues, "一般", f"段落{index}", "开发环境分点格式不符合宋体12磅左对齐。", "统一使用软著环境分点样式。")
    if current_module:
        module_sections.append(current_module)

    manual_title_indices = [i for i, value in enumerate(texts) if value == "使用手册"]
    if not manual_title_indices:
        for i in range(max(0, len(texts) - 3)):
            if texts[i:i + 4] == ["使", "用", "手", "册"]:
                manual_title_indices = list(range(i, i + 4))
                break
    if not manual_title_indices:
        profile_issue(issues, "中", "封面", "未识别到“使用手册”封面文字。", "按参考版式补充居中的纵向“使用手册”。")
    else:
        for i in manual_title_indices:
            fmt = effective_format(paragraphs[i], styles, defaults)
            if fmt["eastAsia"] != "宋体" or fmt["size"] != 48 or not fmt["bold"] or fmt["alignment"] != "center":
                profile_issue(issues, "一般", "封面", "“使用手册”格式不符合宋体24磅加粗居中。", "统一封面手册标题格式。")
                break

    for section in module_sections:
        if args.module_layout == "labeled":
            missing = [x for x in ["功能说明", "页面内容", "操作方式", "页面作用"] if x not in section["labels"]]
            if missing:
                add_issue(issues, "中", section["heading"], "缺少默认模块标签：" + "、".join(missing), "核对信息覆盖；用户采用融合叙述时使用--module-layout integrated。")
        if args.operation_layout == "free":
            continue
        operations = section["operations"]
        if not operations:
            add_issue(issues, "中", section["heading"], "未识别到编号业务操作。", "按完整任务组织编号；复杂多级列表另核对Word显示。")
        elif operations != list(range(1, len(operations) + 1)):
            add_issue(issues, "中", section["heading"], "业务操作编号未从1开始连续排列。", "每个模块独立从1开始，检查漏号、重复和列表续号。")

    groups = {}
    for number in caption_numbers:
        match = re.fullmatch(r"图(\d+)(?:-(\d+))?", number)
        chapter = match.group(1) if match.group(2) else "单级图号"
        groups.setdefault(chapter, []).append(int(match.group(2) or match.group(1)))
    for chapter, values in groups.items():
        if values != list(range(1, len(values) + 1)):
            add_issue(issues, "中", "图片与图题", f"图号组{chapter}未从1开始连续排列。", "核对漏号、重复及顺序。")

    repeated = Counter(t for t in texts if len(t) >= 100 and not t.startswith("图"))
    for value, count in repeated.items():
        if count > 1:
            add_issue(issues, "一般", "全文", f"同一长段落重复{count}次：{value[:40]}", "结合章节职责核对，勿按重复计数自动删除独立信息。")

    drawings = document_root.findall(".//" + W + "drawing")
    if args.format_profile == "default" and not args.allow_placeholders and len(caption_numbers) != len(drawings):
        add_issue(issues, "中", "图片与图题", f"检测到{len(drawings)}张内嵌图片和{len(caption_numbers)}个图题。", "逐一核对图片、图号和图题是否对应。")

    section_widths = []
    for section in document_root.findall(".//" + W + "sectPr"):
        size = child(section, "pgSz")
        margin = child(section, "pgMar")
        if size is not None and margin is not None:
            width = int(attr(size, "w", "0")) - int(attr(margin, "left", "0")) - int(attr(margin, "right", "0")) - int(attr(margin, "gutter", "0"))
            if width > 0:
                section_widths.append(width * 635)
    content_width_emu = max(section_widths) if section_widths else None
    rels = {}
    if "word/_rels/document.xml.rels" in zf.namelist():
        rel_root = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
        for rel in rel_root.findall(REL + "Relationship"):
            rels[rel.get("Id", "")] = rel.get("Target", "")
    image_records = []
    skipped_checks = []
    for index, drawing in enumerate(drawings, start=1):
        ext = drawing.find(".//" + WP + "extent")
        cx = int(ext.get("cx", "0")) if ext is not None else 0
        cy = int(ext.get("cy", "0")) if ext is not None else 0
        if content_width_emu is not None and cx > content_width_emu + 36000:
            add_issue(issues, "中", f"图片{index}", "图片宽度超过文档各节的正文可用区域。", "按所在节、表格或文本框的实际可用区域调整，保持图像比例。")
        blip = drawing.find(".//" + A + "blip")
        rid = blip.get(R + "embed", "") if blip is not None else ""
        target = rels.get(rid, "")
        media_name = (target.lstrip("/") if target.startswith("/") else posixpath.normpath("word/" + target)) if target else ""
        record = {"index": index, "width_cm": round(cx / 360000, 3), "height_cm": round(cy / 360000, 3), "media": media_name}
        if Image is not None and media_name in zf.namelist():
            try:
                with Image.open(BytesIO(zf.read(media_name))) as im:
                    width, height = im.size
                record["pixels"] = [width, height]
                record["pixel_check"] = "checked"
                if cy > 0 and height > 0 and abs((cx / cy) / (width / height) - 1) > 0.01:
                    add_issue(issues, "中", f"图片{index}", "嵌入图片比例与原图不一致。", "保持原始宽高比后重新导出检查。")
                landscape = width / max(height, 1) >= 1.3
                low = (landscape and (width < 1200 or height < 675)) or (not landscape and (width < 900 or height < 900))
                if low:
                    record["readability_review"] = "像素低于模板参考值，需按实际嵌入尺寸和关键文字检查可读性，不据此自动判错。"
            except Exception as exc:
                record["pixels"] = None
                record["pixel_check"] = "skipped"
                record["skip_reason"] = "无法解码图片：" + str(exc)
        else:
            record["pixel_check"] = "skipped"
            record["skip_reason"] = "缺少Pillow" if Image is None else "未找到可读取的内嵌图片来源"
        if record.get("pixel_check") == "skipped":
            skipped_checks.append({"check": "图片原始尺寸与比例", "location": f"图片{index}", "reason": record["skip_reason"]})
        image_records.append(record)

    if skipped_checks:
        review_notes.append("部分图片原始尺寸与比例未检查，原因见skipped_checks；需补齐依赖或来源后重新核对。")

    language_patterns = {
        "不是……而是句式": re.compile(r"不是.{0,40}而是"),
        "机械顺序词": re.compile(r"首先.{0,200}其次.{0,200}(?:最后|再次)"),
        "宣传化用语": re.compile(r"全面赋能|行业领先|智能生态|颠覆性|革命性"),
        "防御性表述": re.compile(r"可能有人(?:会)?(?:质疑|认为)|遗憾的是|虽然.{0,16}(?:仅能|仅提供|只是|不足).{0,18}但|并非为了|为避免(?:质疑|误解)"),
        "过程或空泛评价": re.compile(r"本次(?:修订|补充|审查)|经反复核查|下文将|下面将详细|充分体现了|彰显了|具有重要意义|为.{1,18}提供(?:了)?有力支撑"),
        "重复预告": re.compile(r"^(?:本节|本章|本部分|接下来)(?:将|会|主要|重点|详细){0,3}(?:介绍|说明|阐述)"),
        "缺少具体结果的评价": re.compile(r"(?:从而|进而|有效|大幅|显著|全面)(?:地)?(?:提高|提升|增强|改善)了?(?:整体|业务|工作|管理|操作|系统|用户|使用){0,2}(?:效率|水平|体验|质量)[。！；]?$"),
        "无关辩解": re.compile(r"(?:尽管|虽然).{0,16}(?:功能|设计|操作).{0,10}(?:简单|基础|有限)|(?:但|也|已经)(?:完全|基本|仍能|能够|足以)满足(?:日常|一般|基本)(?:业务|使用|工作)?需求"),
    }
    language_review, openings, seen_sentences = [], [], {}
    for index, value in enumerate(texts, 1):
        prose = re.sub(r'“[^”]*”|「[^」]*」|「[^」]*$|"[^"]*"|‘[^’]*’|\x60[^\x60]*\x60', "◊", value).strip()
        if not prose or re.match(r"^(?:图\s*\d|[{\[<]|(?:GET|POST|PUT|PATCH|DELETE) |https?://)", prose):
            openings.clear()
            continue
        for label, pattern in language_patterns.items():
            if pattern.search(prose):
                language_review.append({"paragraph": index, "reason": label})
        opening = re.match(r"^(?:本系统|系统|本软件|该模块|用户|工作人员)(?:可以|能够|支持|通过|提供|显示)", prose)
        openings.append(opening[0] if opening else None)
        if opening and len(openings) >= 3 and len(set(openings[-3:])) == 1 and (len(openings) == 3 or openings[-4] != opening[0]):
            language_review.append({"paragraph": index, "reason": "连续三段同一开头"})
        for sentence in re.split(r"[。！？]", prose):
            key = sentence.strip()
            if "◊" in key:
                continue
            if len(key) >= 22 and re.search(r"[\u4e00-\u9fff]", key):
                other = seen_sentences.setdefault(key, index)
                if other != index:
                    language_review.append({"paragraph": index, "also_in": other, "reason": "跨段重复陈述"})
    for label, count in Counter(x["reason"] for x in language_review).items():
        where = "、".join(str(x["paragraph"]) for x in language_review if x["reason"] == label)
        review_notes.append(f"{label}：第{where}段，共{count}处。")

    counts = Counter(x["severity"] for x in issues)
    report = {
        "document": str(path),
        "paragraphs": len(paragraphs),
        "images": image_records,
        "tables": len(body.findall(".//" + W + "tbl")) if body is not None else 0,
        "module_sections": [dict(section, paragraphs=[{"index": p["index"]} for p in section["paragraphs"]])
                            for section in module_sections],
        "issue_counts": dict(counts),
        "issues": issues,
        "review_notes": review_notes,
        "language_review": language_review,
        "skipped_checks": skipped_checks,
        "structural_check_passed": not issues,
        "format_profile": args.format_profile,
        "operation_layout": args.operation_layout,
        "checked_scope": (["默认版式"] if args.format_profile == "default" else ["通用结构；自定义模板需另核对"]) +
                         (["显式编号与一级十进制列表"] if args.operation_layout == "numbered" else []) +
                         ["标准图号与图片显示尺寸"] +
                         (["全部内嵌图片原始尺寸与比例"] if drawings and not skipped_checks else []) +
                         ["正文含表格的文字", "长段落完全重复", "部分表达模式"],
        "manual_checks_required": ["功能与当前版本一致", "业务任务无遗漏", "实际入口与反馈", "章节语义重复", "必要条件和独立信息保留", "截图内容及实际文档尺寸下可读性", "PDF全部页面视觉检查", "自定义模板及未识别的标题编号图号", "多节文档中每张图片的所在节、表格或文本框边界"],
        "notice": "自动检查结果只覆盖已列范围，不能据此宣称业务、操作、语言和视觉验收全部通过。",
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        "# 软著说明书自动审查报告",
        "",
        f"- 文档：{path}",
        f"- 段落：{len(paragraphs)}",
        f"- 图片：{len(image_records)}",
        f"- 问题：高风险{counts.get('高', 0)}项，中风险{counts.get('中', 0)}项，一般问题{counts.get('一般', 0)}项",
        "- 检查范围：" + "、".join(report["checked_scope"]) + "。",
        "- 待人工核对：功能真实性、任务完整性、操作与反馈、语义重复、信息保留、截图内容及PDF逐页显示。",
        "",
        "## 问题清单",
        "",
    ]
    if not issues:
        md.append("- 未发现自动检查范围内的问题。")
    for note in review_notes:
        md.append("- [待语境核对] " + note)
    for skipped in skipped_checks:
        md.append(f"- [未执行] {skipped['location']}：{skipped['check']}，{skipped['reason']}。")
    for item in issues:
        md.append(f"- [{item['severity']}] {item['location']}：{item['problem']} 建议：{item['suggestion']}")
    md_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.write_text("\n".join(md) + "\n", encoding="utf-8")
    zf.close()
    print(json_out)
    print(md_out)
    return 1 if args.fail_on_issues and issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
