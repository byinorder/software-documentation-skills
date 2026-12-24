#!/usr/bin/env python3
"""生成软著说明书参考版式模板。需要 python-docx。"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
from safe_io import check_outputs

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.run import Run


CHINESE_PUNCTUATION = frozenset("，。；：？！、（）【】《》〈〉“”‘’「」『』〔〕［］｛｝—…")


def inherited_font(paragraph, run, attribute: str, fallback: str) -> str:
    """按直接格式、字符样式、段落样式及继承关系解析字体。"""
    candidates = [run._r]
    for initial_style in (run.style, paragraph.style):
        style = initial_style
        seen = set()
        while style is not None and style.style_id not in seen:
            seen.add(style.style_id)
            candidates.append(style._element)
            style = style.base_style
    for candidate in candidates:
        rpr = candidate.find(qn("w:rPr"))
        fonts = rpr.find(qn("w:rFonts")) if rpr is not None else None
        if fonts is not None and fonts.get(qn("w:" + attribute)):
            return fonts.get(qn("w:" + attribute))
    return fallback


def format_chinese_punctuation(paragraph, runs=None) -> None:
    """仅处理调用者确认属于中文叙述的run，保留文字与格式。"""
    for run in list(paragraph.runs if runs is None else runs):
        if not any(char in CHINESE_PUNCTUATION for char in run.text):
            continue
        # 域、图片及手工换行等复合run不在此处重建。
        if any(child.tag not in {qn("w:rPr"), qn("w:t")} for child in run._r):
            continue
        chinese_font = inherited_font(paragraph, run, "eastAsia", "宋体")
        pieces = []
        for char in run.text:
            is_punctuation = char in CHINESE_PUNCTUATION
            if pieces and pieces[-1][0] == is_punctuation:
                pieces[-1][1] += char
            else:
                pieces.append([is_punctuation, char])
        for is_punctuation, text in pieces:
            element = deepcopy(run._r)
            replacement = Run(element, paragraph)
            replacement.text = text
            if is_punctuation:
                set_east_asia_font(replacement, chinese_font, chinese_font)
            run._r.addprevious(element)
        run._r.getparent().remove(run._r)


def add_content_runs(paragraph, content, *, bold=None, size=None) -> None:
    """按内容用途生成文字；混合段落可传入text/role片段，原样文本不转换。"""
    segments = [{"text": content, "role": "zh_prose"}] if isinstance(content, str) else content
    for segment in segments:
        role = segment.get("role", "zh_prose")
        if role not in {"zh_prose", "en_prose", "verbatim"}:
            raise ValueError("未知文字用途：" + str(role))
        run = paragraph.add_run(segment["text"])
        if segment.get("style"):
            run.style = segment["style"]
        if bold is not None:
            run.bold = bold
        if size is not None:
            run.font.size = Pt(size)
        if role == "zh_prose":
            chinese_font = inherited_font(paragraph, run, "eastAsia", "宋体")
            latin_font = inherited_font(paragraph, run, "ascii", "Times New Roman")
            set_east_asia_font(run, chinese_font, latin_font)
            format_chinese_punctuation(paragraph, runs=[run])


def add_prose_paragraph(doc: Document, text: str, style: str):
    paragraph = doc.add_paragraph(style=style)
    add_content_runs(paragraph, text)
    return paragraph


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成软著说明书Word参考模板")
    parser.add_argument("output", help="输出docx路径")
    parser.add_argument("--software-name", default="{{软件全称}}")
    parser.add_argument("--version", default="{{版本号}}")
    parser.add_argument("--features-position", choices=["overview", "introduction", "none"], default="overview",
                        help="按已确定的章节职责安排特点，缺少独立特点时选择none")
    parser.add_argument("--include-workflow", action="store_true",
                        help="仅在流程概览提供独立信息或用户要求时增加相应小节")
    parser.add_argument("--program-form", choices=["gui", "cli", "api", "library", "background", "mixed", "other"],
                        default="gui", help="按真实使用方式生成起稿提示；模板不包含已经核实的软件事实")
    return parser.parse_args()


def set_east_asia_font(target, east_asia: str, ascii_font: str) -> None:
    rpr = target._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), east_asia)
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)


def set_style_font(style, east_asia: str, ascii_font: str, size: float, bold: bool = False) -> None:
    style.font.name = ascii_font
    style.font.size = Pt(size)
    style.font.bold = bold
    set_east_asia_font(style, east_asia, ascii_font)


def set_outline_level(style, level: int) -> None:
    ppr = style._element.get_or_add_pPr()
    node = ppr.find(qn("w:outlineLvl"))
    if node is None:
        node = OxmlElement("w:outlineLvl")
        ppr.append(node)
    node.set(qn("w:val"), str(level))


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    run.font.size = Pt(10.5)
    set_east_asia_font(run, "宋体", "Times New Roman")
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def add_label_paragraph(doc: Document, label: str, text, *, style: str = "软著模块说明"):
    p = doc.add_paragraph(style=style)
    add_content_runs(p, label + "：", bold=True)
    add_content_runs(p, text, bold=False)
    return p


def add_operation(doc: Document, number: int, title: str, text, *, number_separator: str = "", style: str = "软著操作段落"):
    p = doc.add_paragraph(style=style)
    add_content_runs(p, f"{number}.{number_separator}{title}。", bold=True)
    add_content_runs(p, text, bold=False)
    return p


def add_operation_continuation(doc: Document, text, *, style: str = "软著操作续段"):
    """自然续段使用与操作正文一致的布局，用户样式优先。"""
    p = doc.add_paragraph(style=style)
    add_content_runs(p, text, bold=False)
    return p


def add_feature_paragraph(doc: Document, title: str, text, *, style: str = "软著特点段落"):
    p = doc.add_paragraph(style=style)
    add_content_runs(p, title + "：", bold=True)
    add_content_runs(p, text, bold=False)
    return p


def configure_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    set_style_font(normal, "宋体", "Times New Roman", 12)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    h1 = doc.styles.add_style("软著一级标题", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(h1, "黑体", "黑体", 16, True)
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h1.paragraph_format.space_before = Pt(10)
    h1.paragraph_format.space_after = Pt(6)
    h1.paragraph_format.line_spacing = 1.45
    h1.paragraph_format.keep_with_next = True
    set_outline_level(h1, 0)

    h2 = doc.styles.add_style("软著二级标题", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(h2, "黑体", "黑体", 15, True)
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h2.paragraph_format.space_before = Pt(6)
    h2.paragraph_format.space_after = Pt(6)
    h2.paragraph_format.line_spacing = 1.45
    h2.paragraph_format.keep_with_next = True
    set_outline_level(h2, 1)

    body = doc.styles.add_style("软著正文", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(body, "宋体", "Times New Roman", 12)
    body.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    body.paragraph_format.first_line_indent = Cm(0.85)
    body.paragraph_format.line_spacing = 1.5
    body.paragraph_format.space_after = Pt(0)

    env = doc.styles.add_style("软著环境分点", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(env, "宋体", "Times New Roman", 12)
    env.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    env.paragraph_format.line_spacing = 1.15
    env.paragraph_format.space_after = Pt(10)

    module = doc.styles.add_style("软著模块说明", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(module, "宋体", "Times New Roman", 12)
    module.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    module.paragraph_format.line_spacing = 1.45
    module.paragraph_format.space_after = Pt(6)

    feature = doc.styles.add_style("软著特点段落", WD_STYLE_TYPE.PARAGRAPH)
    feature.base_style = module
    feature.paragraph_format.first_line_indent = body.paragraph_format.first_line_indent
    feature.paragraph_format.left_indent = Cm(0)
    feature.paragraph_format.right_indent = Cm(0)

    operation = doc.styles.add_style("软著操作段落", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(operation, "宋体", "Times New Roman", 12)
    operation.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    operation.paragraph_format.first_line_indent = body.paragraph_format.first_line_indent
    operation.paragraph_format.left_indent = Cm(0)
    operation.paragraph_format.right_indent = Cm(0)
    operation.paragraph_format.line_spacing = 1.45
    operation.paragraph_format.space_after = Pt(6)
    operation.paragraph_format.widow_control = True

    continuation = doc.styles.add_style("软著操作续段", WD_STYLE_TYPE.PARAGRAPH)
    continuation.base_style = operation

    caption = doc.styles.add_style("软著图题", WD_STYLE_TYPE.PARAGRAPH)
    set_style_font(caption, "宋体", "Times New Roman", 10.5)
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.line_spacing = 1.45
    caption.paragraph_format.space_after = Pt(8)


def build(output: Path, software_name: str, version: str, *, features_position: str = "overview", include_workflow: bool = False,
          program_form: str = "gui") -> None:
    if features_position not in {"overview", "introduction", "none"}:
        raise ValueError("未知特点位置：" + features_position)
    if program_form not in {"gui", "cli", "api", "library", "background", "mixed", "other"}:
        raise ValueError("未知软件使用方式：" + program_form)
    doc = Document()
    configure_styles(doc)
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(3.17)
    section.right_margin = Cm(3.17)
    section.header_distance = Cm(1.27)
    section.footer_distance = Cm(1.27)

    settings = doc.settings._element
    if settings.find(qn("w:doNotAutoCompressPictures")) is None:
        settings.append(OxmlElement("w:doNotAutoCompressPictures"))
    zoom = settings.find(qn("w:zoom"))
    if zoom is not None:
        zoom.set(qn("w:percent"), "100")
    theme_lang = settings.find(qn("w:themeFontLang"))
    if theme_lang is not None:
        theme_lang.set(qn("w:eastAsia"), "zh-CN")

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    hr = header.add_run(software_name + version)
    set_east_asia_font(hr, "宋体", "Times New Roman")
    hr.font.size = Pt(10.5)

    footer = section.footer.paragraphs[0]
    add_page_field(footer)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(105)
    tr = title.add_run(software_name)
    set_east_asia_font(tr, "宋体", "Times New Roman")
    tr.font.size = Pt(24)
    tr.bold = True

    manual = doc.add_paragraph()
    manual.alignment = WD_ALIGN_PARAGRAPH.CENTER
    manual.paragraph_format.space_before = Pt(115)
    for index, char in enumerate("使用手册"):
        if index:
            manual.add_run().add_break()
        rr = manual.add_run(char)
        set_east_asia_font(rr, "宋体", "Times New Roman")
        rr.font.size = Pt(24)
        rr.bold = True

    doc.add_page_break()
    add_prose_paragraph(doc, "一、引言", "软著一级标题")
    add_prose_paragraph(doc, "1.1 背景", "软著二级标题")
    add_prose_paragraph(doc, "{{从相关行业任务或使用场景引出管理需要，顺着信息与处理关系介绍软件；宏观内容适量，不列出全部模块。}}", "软著正文")
    if features_position == "introduction":
        add_prose_paragraph(doc, "1.2 软件主要特点", "软著二级标题")
        add_feature_paragraph(doc, "{{经核对的特点名称}}", "{{概括实际机制与用途，具体说明按章节职责展开，不在总体功能中重复另设同一特点节。}}")

    add_prose_paragraph(doc, "二、开发环境", "软著一级标题")
    interface_hint = {
        "gui": "界面开发：{{真实界面开发方式}}",
        "cli": "调用方式：{{真实命令入口、参数形式和输入文件约定}}",
        "api": "调用方式：{{真实接口协议、认证方式和请求约定}}",
        "library": "调用方式：{{真实导入入口、初始化与方法调用约定}}",
        "background": "触发方式：{{真实配置入口、触发条件与结果位置}}",
        "mixed": "使用入口：{{各组件的实际入口、使用方式与衔接}}",
        "other": "使用方式：{{真实触发、输入、处理与结果取得方式}}",
    }[program_form]
    for text in [
        "（1）开发语言：{{开发语言}}。",
        "（2）程序形态：{{按申请版本填写真实软件形态}}。",
        "（3）" + interface_hint + "。",
        "（4）数据存储：{{按需要保留真实存储方式，不虚构数据库，不展开内部目录}}。",
        "（5）运行环境：{{操作系统与真实运行依赖，显示条件仅在适用时说明}}。",
    ]:
        add_prose_paragraph(doc, text, "软著环境分点")

    add_prose_paragraph(doc, "三、软件总体功能", "软著一级标题")
    add_prose_paragraph(doc, "3.1 功能组成", "软著二级标题")
    add_prose_paragraph(doc, "{{说明主要功能的职责、输入来源与结果关系；无界面软件按实际调用组织。}}", "软著正文")
    subsection = 2
    if features_position == "overview":
        add_prose_paragraph(doc, "3.2 软件特点与设计", "软著二级标题")
        add_feature_paragraph(doc, "{{有实际机制依据的特点名称}}", "{{说明任务专属性、程序处理、可查看结果及用途；数量按独立机制确定，与功能组成和操作步骤各有信息贡献。}}")
        subsection += 1
    if include_workflow:
        add_prose_paragraph(doc, f"3.{subsection} 业务处理与功能衔接", "软著二级标题")
        add_prose_paragraph(doc, "{{只说明尚未交代的依赖、分支或结果交接；操作章已完整说明的过程不再次展开。}}", "软著正文")

    add_prose_paragraph(doc, "四、软件操作说明", "软著一级标题")
    heading, entry_label, entry_hint, action_label = {
        "gui": ("{{页面名称}}", "页面内容", "{{帮助定位对象、页签、主要工作区与结果，不重复全部字段或操作。}}", "操作方式"),
        "cli": ("{{命令行任务名称}}", "调用入口", "{{提供真实命令、参数与输入格式，保留原样语法。}}", "执行方式"),
        "api": ("{{接口任务名称}}", "调用入口", "{{提供真实接口、认证与请求格式，按证据说明必要调用顺序。}}", "调用方式"),
        "library": ("{{程序库任务名称}}", "调用入口", "{{提供真实导入、初始化与调用示例，保留原样语法。}}", "调用方式"),
        "background": ("{{后台任务名称}}", "触发条件", "{{说明真实配置、调度或触发机制，不制造手工界面。}}", "执行与检查"),
        "mixed": ("{{跨组件任务名称}}", "使用入口", "{{说明真实组件入口及输入输出交接，不把各组件混成同一种交互。}}", "使用过程"),
        "other": ("{{实际任务名称}}", "使用入口", "{{按实际触发、输入、处理和反馈说明入口。}}", "使用过程"),
    }[program_form]
    add_prose_paragraph(doc, "4.1 " + heading, "软著二级标题")
    add_label_paragraph(doc, "功能说明", "{{说明使用者或调用方在什么场景完成什么任务。}}")
    add_label_paragraph(doc, entry_label, entry_hint)
    if program_form == "gui":
        image_note = add_prose_paragraph(doc, "{{在此插入申请版本的高清页面截图}}", "Normal")
        image_note.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_prose_paragraph(doc, "图4-1 {{页面名称}}", "软著图题")
    label = add_label_paragraph(doc, action_label, "")
    label.paragraph_format.keep_with_next = True
    add_operation(doc, 1, "{{完整任务名称}}", "{{写明场景、真实入口、关键输入、处理与反馈；窗口、状态及后续只在实际存在时说明。}}")
    add_operation(doc, 2, "{{下一项独立任务名称}}", "{{保留完整功能与必要条件，特色机制融入相应操作；不为每个字段或按钮编号。}}")
    add_label_paragraph(doc, "页面作用" if program_form == "gui" else "结果用途", "{{交代结果进入哪里或任务在哪里结束，不重述本模块功能。}}")

    check_outputs([output])
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)


def main() -> int:
    args = parse_args()
    output = Path(args.output).expanduser().resolve()
    build(output, args.software_name, args.version, features_position=args.features_position,
          include_workflow=args.include_workflow, program_form=args.program_form)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
