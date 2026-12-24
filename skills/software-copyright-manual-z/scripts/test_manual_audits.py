#!/usr/bin/env python3
"""用隔离DOCX验证遗漏任务、错模块引用、列表续号和图片变形等实际失败情形。"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from xml.etree import ElementTree as ET

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import Image

from audit_task_coverage import audit
import audit_manual_docx as format_auditor
from create_manual_template import (CHINESE_PUNCTUATION, add_content_runs, add_feature_paragraph, add_label_paragraph,
                                    add_operation, add_operation_continuation, add_prose_paragraph, build,
                                    format_chinese_punctuation, set_east_asia_font)


class ManualAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="manual-skill-validation-")
        self.root = Path(self.temp.name).resolve()
        self.docx = self.root / "fixture.docx"
        self.map = self.root / "evidence.json"
        build(self.docx, "运行任务系统", "V1.0")
        self.doc = Document(self.docx)
        body = self.doc._element.body
        # 保留封面、页眉页脚及模板样式，另建隔离验证正文。
        for element in list(body)[3:]:
            if element.tag != qn("w:sectPr"):
                body.remove(element)
        self.doc.add_paragraph("四、软件操作说明", style="软著一级标题")
        self.doc.add_paragraph("4.1 记录管理", style="软著二级标题")
        add_label_paragraph(self.doc, "功能说明", "办理运行记录。")
        add_label_paragraph(self.doc, "页面内容", "记录列表与登记入口。")
        add_label_paragraph(self.doc, "操作方式", "")
        self.operations = [
            add_operation(self.doc, 1, "登记记录", "点击新增记录，填写时段后保存，列表加入待复核记录。"),
            add_operation(self.doc, 2, "查看历史", "在记录列表查询时段，查看已保存记录。"),
        ]
        add_label_paragraph(self.doc, "页面作用", "记录供后续查询。")
        self.doc.add_paragraph("4.2 查询管理", style="软著二级标题")
        add_label_paragraph(self.doc, "功能说明", "查询设备资料。")
        add_label_paragraph(self.doc, "页面内容", "设备查询工作区。")
        add_label_paragraph(self.doc, "操作方式", "")
        self.operations.append(add_operation(self.doc, 1, "查看设备", "选择设备后查看其资料。"))
        add_label_paragraph(self.doc, "页面作用", "完成本次查看。")
        self.evidence = {
            "software_name": "运行任务系统", "version": "V1.0", "snapshot_id": "isolated-test-fixture",
            "task_inventory": [{"id": "create", "disposition": "documented"}],
            "features": [{"manual_section": "4.1 记录管理", "tasks": [{
                "id": "create", "title": "登记记录", "user_role": "记录人员", "trigger": "本次运行完成",
                "entry_path": ["记录管理", "新增记录"], "window_behavior": "打开登记窗口",
                "inputs": ["时段"], "process": ["保存记录"], "feedback": "列表加入记录",
                "result_state": "待复核", "next_step": "交由质量人员查看", "manual_anchor": "1. 登记记录。",
                "evidence_refs": ["isolated-fixture"],
                "verification": {"status": "verified", "method": "isolated test declaration", "reference": "fixture"},
                "screenshots": [],
            }]}], "screenshots": [],
        }

    def tearDown(self):
        self.temp.cleanup()

    def coverage(self, evidence=None):
        self.doc.save(self.docx)
        self.map.write_text(json.dumps(evidence or self.evidence, ensure_ascii=False), encoding="utf-8")
        return audit(self.docx, self.map)

    def format_report(self, *options):
        self.doc.save(self.docx)
        report = self.root / ("format-" + str(len(list(self.root.glob("format-*.json")))) + ".json")
        script = Path(__file__).with_name("audit_manual_docx.py")
        subprocess.run([sys.executable, str(script), str(self.docx), "--json-out", str(report),
                        "--md-out", str(report.with_suffix(".md")), *options], check=True, capture_output=True)
        return json.loads(report.read_text(encoding="utf-8"))

    def add_native_numbering(self, shared=False):
        root = self.doc.part.numbering_part.element
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), "90")
        level = OxmlElement("w:lvl")
        level.set(qn("w:ilvl"), "0")
        for tag, value in [("start", "1"), ("numFmt", "decimal"), ("lvlText", "%1.")]:
            item = OxmlElement("w:" + tag)
            item.set(qn("w:val"), value)
            level.append(item)
        abstract.append(level)
        first_num = root.find(qn("w:num"))
        root.insert(list(root).index(first_num) if first_num is not None else len(root), abstract)
        for number in [91, 92]:
            instance = OxmlElement("w:num")
            instance.set(qn("w:numId"), str(number))
            ref = OxmlElement("w:abstractNumId")
            ref.set(qn("w:val"), "90")
            instance.append(ref)
            root.append(instance)
        for index, paragraph in enumerate(self.operations):
            paragraph.runs[0].text = re.sub(r"^\d+[.．]\s*", "", paragraph.runs[0].text)
            numpr = OxmlElement("w:numPr")
            for tag, value in [("ilvl", "0"), ("numId", "91" if index < 2 or shared else "92")]:
                node = OxmlElement("w:" + tag)
                node.set(qn("w:val"), value)
                numpr.append(node)
            ppr = paragraph._p.get_or_add_pPr()
            ppr.insert(1 if ppr.find(qn("w:pStyle")) is not None else 0, numpr)

    def test_complete_record_does_not_claim_runtime_truth(self):
        report = self.coverage()
        self.assertTrue(report["structural_check_passed"])
        self.assertTrue(report["manual_checks_required"])

    def test_contract_and_ambiguous_version(self):
        from hashlib import sha256
        self.evidence["features"][0]["tasks"][0]["required_steps"] = ["request", "persist"]
        result = self.coverage()
        self.assertEqual(result["document_sha256"], sha256(self.docx.read_bytes()).hexdigest())
        self.assertEqual(result["tasks"][0]["required_steps"], ["request", "persist"])
        self.evidence["version"] = "V1"
        self.assertFalse(self.coverage()["structural_check_passed"])

    def test_swapped_equal_size_screenshots(self):
        files = []
        for i, colour in enumerate(["blue", "green"], 1):
            path = self.root / f"{i}.png"
            files.append(str(path))
            Image.new("RGB", (240, 160), colour).save(path)
            self.doc.add_picture(str(path), width=Cm(4))
            figure = f"图4-{i}"
            self.doc.add_paragraph(figure+" 查询结果", style="软著图题")
            self.evidence["screenshots"].append({"figure":figure,"file":str(path), "module":"4.2 查询管理",
                                                 "purpose":"查看查询结果","visual_review":"verified"})
        result = self.coverage()
        self.assertTrue(result["structural_check_passed"], result["issues"])
        self.assertEqual(len(result["figure_bindings"]), 2)
        for entry, other in zip(self.evidence["screenshots"], reversed(files)):
            entry["file"] = other
        self.assertEqual(len([x for x in self.coverage()["issues"] if "嵌入图" in x["problem"]]), 2)

    def test_language_notes_preserve_conditions_and_messages(self):
        for line in ("缺少日期时提示“遗憾的是，缺少记录”。", "为避免质疑，本次审查补充了依据。",
                     "系统可以登记。", "系统可以查询。", "系统可以保存。"):
            self.doc.add_paragraph(line)
        report = self.format_report()
        reasons = [x["reason"] for x in report["language_review"]]
        self.assertEqual(reasons.count("防御性表述"), 1)
        self.assertIn("连续三段同一开头", reasons)
        self.assertEqual(Document(self.docx).paragraphs[-5].text, "缺少日期时提示“遗憾的是，缺少记录”。")

    def test_critical_text_bound_to_task(self):
        task = self.evidence["features"][0]["tasks"][0]
        task["critical_text"] = ["点击新增记录", "待复核"]
        self.assertTrue(self.coverage()["structural_check_passed"])
        self.operations[0].text = self.operations[0].text.replace("待复核", "已复核")
        self.assertNotIn("待复核", self.operations[0].text)
        self.doc.add_paragraph("另一项任务仍显示待复核。")
        result = self.coverage()
        self.assertFalse(result["structural_check_passed"])
        self.assertTrue(any("第2项关键原文" in x["problem"] for x in result["issues"]))

    def test_edit_notes_do_not_rewrite_text_or_prompts(self):
        lines = ["本节主要介绍如何导出报表。","虽然功能比较简单，但仍能满足日常需求。",
                 "该操作显著提升工作效率。","当温差超过 5 ℃ 时，显示“该操作显著提升工作效率。”",
                 "PATCH /v1/orders  虽然功能比较简单", "每次只导出一个仓库。"]
        for line in lines:
            self.doc.add_paragraph(line)
        report = self.format_report()
        flags = report["language_review"]
        self.assertEqual([x["reason"] for x in flags],["重复预告","无关辩解","缺少具体结果的评价"])
        self.assertFalse(report["issues"])
        self.assertEqual([p.text for p in Document(self.docx).paragraphs[-len(lines):]], lines)

    def test_compact_and_legacy_operation_spacing_are_both_recognized(self):
        self.assertTrue(self.operations[0].text.startswith("1.登记记录。"))
        self.evidence["features"][0]["tasks"][0]["manual_anchor"] = "1.登记记录。"
        self.assertTrue(self.coverage()["structural_check_passed"])
        self.assertFalse(self.format_report()["issues"])

        for paragraph in self.operations:
            paragraph.runs[0].text = re.sub(r"^(\d+\.)", r"\1 ", paragraph.runs[0].text)
        self.assertTrue(self.coverage()["structural_check_passed"])
        self.assertFalse(self.format_report()["issues"])

    def test_operation_and_continuation_inherit_body_indent(self):
        continuation = add_operation_continuation(self.doc, "保存后查看记录，再核对后续状态。")
        body_indent = self.doc.styles["软著正文"].paragraph_format.first_line_indent
        self.assertEqual(self.operations[0].style.paragraph_format.first_line_indent, body_indent)
        self.assertEqual(continuation.style.base_style.paragraph_format.first_line_indent, body_indent)
        self.assertFalse(self.format_report()["issues"])

    def test_feature_paragraph_retains_inline_emphasis_and_prose_indent(self):
        p = add_feature_paragraph(self.doc, "按对象及时间关联结果", "依据“当前对象”查看相关记录。")
        self.assertEqual(p.style.paragraph_format.first_line_indent, self.doc.styles["软著正文"].paragraph_format.first_line_indent)
        self.assertTrue(any(r.bold for r in p.runs if '按对象' in r.text))
        self.assertTrue(any(r.bold is False for r in p.runs if '依据' in r.text))
        self.doc.save(self.docx)
        self.assertIn(p.text, [x.text for x in Document(self.docx).paragraphs])

    def test_template_feature_location_and_optional_workflow_do_not_duplicate(self):
        for position in ('overview', 'introduction', 'none'):
            target=self.root / (position+'.docx')
            build(target,'流程工具','V1.0',features_position=position)
            headings=[p.text for p in Document(target).paragraphs if p.style.name=='软著二级标题']
            self.assertEqual(sum('软件特点' in h or '软件主要特点' in h for h in headings),0 if position=='none' else 1)
            self.assertFalse(any('功能衔接' in h for h in headings))
        target = self.root / 'workflow.docx'
        build(target,'流程工具','V1.0',features_position='overview',include_workflow=True)
        headings=[p.text for p in Document(target).paragraphs if p.style.name=='软著二级标题']
        self.assertIn('3.2 软件特点与设计',headings)
        self.assertIn('3.3 业务处理与功能衔接',headings)

    def test_direct_zero_indent_overriding_style_is_reported(self):
        self.operations[0].paragraph_format.first_line_indent = Cm(0)
        issues = self.format_report()["issues"]
        self.assertTrue(any("有效缩进" in x["problem"] for x in issues))

    def test_character_indent_and_custom_profile_are_respected(self):
        ind = self.operations[0]._p.get_or_add_pPr().get_or_add_ind()
        ind.set(qn("w:firstLineChars"), "200")
        ind.set(qn("w:firstLine"), "0")
        self.assertFalse(self.format_report()["issues"])
        ind.set(qn("w:firstLineChars"), "0")
        self.assertTrue(any("有效缩进" in x["problem"] for x in self.format_report()["issues"]))
        self.assertFalse(self.format_report("--format-profile", "custom")["issues"])

    def test_paragraph_left_indent_is_not_first_line_indent(self):
        self.operations[0].paragraph_format.left_indent = Cm(0.85)
        self.assertTrue(any("有效缩进" in x["problem"] for x in self.format_report()["issues"]))

    def test_native_list_hanging_layout_is_not_forced_to_prose_indent(self):
        self.add_native_numbering()
        for paragraph in self.operations:
            paragraph.paragraph_format.first_line_indent = Cm(-0.85)
            paragraph.paragraph_format.left_indent = Cm(0.85)
        self.assertFalse(self.format_report()["issues"])

    def test_spacing_compatibility_does_not_change_content(self):
        text = "Windows桌面程序使用Visual Studio Code；文件位于C:\\Program Files\\App；输入10 MPa并运行tool --help。"
        paragraph = add_operation(self.doc, 3, "核对配置", text)
        self.doc.save(self.docx)
        loaded = Document(self.docx)
        self.assertIn("3.核对配置。" + text, [p.text for p in loaded.paragraphs])
        self.evidence["features"][0]["tasks"][0]["manual_anchor"] = "1. 登记 记录。"
        self.assertFalse(self.coverage()["tasks"][0]["anchor_found"])

    def test_inventory_task_missing_from_manual(self):
        self.evidence["task_inventory"].append({"id": "review", "disposition": "documented"})
        report = self.coverage()
        self.assertFalse(report["structural_check_passed"])
        self.assertTrue(any(x["location"] == "review" for x in report["issues"]))

    def test_anchor_in_wrong_module_is_rejected(self):
        data = copy.deepcopy(self.evidence)
        data["features"][0]["manual_section"] = "4.2 查询管理"
        report = self.coverage(data)
        self.assertFalse(report["tasks"][0]["anchor_found"])

    def test_missing_feedback_and_pending_verification(self):
        task = self.evidence["features"][0]["tasks"][0]
        task["feedback"] = ""
        task["verification"]["status"] = "pending"
        self.assertFalse(self.coverage()["structural_check_passed"])

    def test_native_lists_restart_and_anchor_is_visible(self):
        self.add_native_numbering()
        self.assertTrue(self.coverage()["structural_check_passed"])
        report = self.format_report()
        self.assertEqual([x["operations"] for x in report["module_sections"]], [[1, 2], [1]])
        self.assertFalse(report["issues"])

    def test_shared_list_does_not_restart_module(self):
        self.add_native_numbering(shared=True)
        report = self.format_report()
        self.assertEqual(report["module_sections"][1]["operations"], [3])
        self.assertTrue(report["issues"])

    def test_stretched_image_and_skipped_caption(self):
        png = self.root / "screen.png"
        Image.new("RGB", (1920, 1080), "white").save(png)
        self.doc.add_picture(str(png), width=Cm(14.5))
        self.doc.inline_shapes[-1].height = int(self.doc.inline_shapes[-1].height / 2)
        self.doc.add_paragraph("图4-2 记录列表", style="软著图题")
        problems = [x["problem"] for x in self.format_report()["issues"]]
        self.assertTrue(any("比例" in x for x in problems))
        self.assertTrue(any("图号组" in x for x in problems))

    def test_bold_whole_operation_is_rejected(self):
        for run in self.operations[0].runs:
            run.bold = True
        problems = [x["problem"] for x in self.format_report()["issues"]]
        self.assertTrue(any("加粗范围" in x for x in problems))

    def test_quotes_use_chinese_font_without_changing_technical_symbols(self):
        text = '点击“导出”，选择‘当前记录’；Node.js保留名称，命令为tool --name "New York"。'
        paragraph = add_operation(self.doc, 3, "导出记录", text)
        self.doc.save(self.docx)
        paragraph = next(p for p in Document(self.docx).paragraphs if p.text.startswith("3.导出记录。"))
        self.assertEqual(paragraph.text, "3.导出记录。" + text)
        for run in paragraph.runs:
            if any(char in CHINESE_PUNCTUATION for char in run.text):
                fonts = run._r.rPr.rFonts
                self.assertEqual(fonts.get(qn("w:ascii")), "宋体")
                self.assertEqual(fonts.get(qn("w:hAnsi")), "宋体")
                self.assertEqual(fonts.get(qn("w:eastAsia")), "宋体")
            elif "Node.js" in run.text or '"New York"' in run.text:
                self.assertEqual(run._r.rPr.rFonts.get(qn("w:ascii")), "Times New Roman")

    def test_mixed_content_roles_preserve_english_and_verbatim_quotes(self):
        paragraph = self.doc.add_paragraph(style="软著正文")
        segments = [
            {"role": "zh_prose", "text": "报表标题采用“季度计划”；原文为"},
            {"role": "en_prose", "text": '“Project Plan” is ready. '},
            {"role": "verbatim", "text": '{"label": "项目 “甲组”", "path": "C:/Project Files/团队A"}'},
            {"role": "zh_prose", "text": "，确认后保存。"},
        ]
        add_content_runs(paragraph, segments)
        self.doc.save(self.docx)
        paragraph = Document(self.docx).paragraphs[-1]
        self.assertEqual(paragraph.text, "".join(x["text"] for x in segments))
        for segment in segments[1:3]:
            run = next(r for r in paragraph.runs if r.text == segment["text"])
            # 英文原文与数据片段没有被中文标点函数拆分或覆盖。
            self.assertIsNone(run._r.rPr)
        quote = next(r for r in paragraph.runs if r.text == "“")
        self.assertEqual(quote._r.rPr.rFonts.get(qn("w:hAnsi")), "宋体")

    def test_custom_fonts_come_from_document_style(self):
        style = self.doc.styles.add_style("用户正文", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = self.doc.styles["Normal"]
        set_east_asia_font(style, "仿宋", "Calibri")
        paragraph = add_prose_paragraph(self.doc, "选择“计划A”，确认3个文件。", "用户正文")
        for run in paragraph.runs:
            fonts = run._r.rPr.rFonts
            expected = "仿宋" if any(c in CHINESE_PUNCTUATION for c in run.text) else "Calibri"
            self.assertEqual(fonts.get(qn("w:hAnsi")), expected)
            self.assertEqual(fonts.get(qn("w:eastAsia")), "仿宋")

    def test_module_helpers_preserve_custom_style_and_font_size(self):
        style = self.doc.styles.add_style("用户操作正文", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = self.doc.styles["Normal"]
        style.font.size = Pt(14)
        set_east_asia_font(style, "仿宋", "Calibri")
        paragraphs = [add_label_paragraph(self.doc, "说明", "确认“当前对象”。", style=style.name),
                      add_operation(self.doc, 1, "选择对象", "确认“当前对象”。", style=style.name)]
        for paragraph in paragraphs:
            self.assertEqual(paragraph.style.name, style.name)
            for run in paragraph.runs:
                self.assertIsNone(run.font.size)
                self.assertEqual(paragraph.style.font.size.pt, 14)
                if any(c in CHINESE_PUNCTUATION for c in run.text):
                    self.assertEqual(run._r.rPr.rFonts.get(qn("w:hAnsi")), "仿宋")

    def test_character_style_and_emphasis_survive_punctuation_formatting(self):
        style = self.doc.styles.add_style("用户强调", WD_STYLE_TYPE.CHARACTER)
        set_east_asia_font(style, "楷体", "Arial")
        paragraph = self.doc.add_paragraph(style="软著正文")
        run = paragraph.add_run("检查“当前任务”。")
        run.style = style
        run.bold = True
        format_chinese_punctuation(paragraph, runs=[run])
        self.assertEqual(paragraph.text, "检查“当前任务”。")
        for run in paragraph.runs:
            self.assertTrue(run.bold)
            self.assertEqual(run.style.name, "用户强调")
            if any(c in CHINESE_PUNCTUATION for c in run.text):
                self.assertEqual(run._r.rPr.rFonts.get(qn("w:hAnsi")), "楷体")

    def test_headings_follow_heading_font(self):
        paragraph = add_prose_paragraph(self.doc, "一、业务说明", "软著一级标题")
        punctuation = next(r for r in paragraph.runs if r.text == "、")
        self.assertEqual(punctuation._r.rPr.rFonts.get(qn("w:hAnsi")), "黑体")

    def test_table_header_and_footer_use_the_same_content_generation(self):
        table = self.doc.add_table(rows=1, cols=1)
        paragraphs = [table.cell(0, 0).paragraphs[0], self.doc.sections[0].header.add_paragraph(),
                      self.doc.sections[0].footer.add_paragraph()]
        for paragraph in paragraphs:
            paragraph.style = "软著正文"
            add_content_runs(paragraph, "资料名称：“年度计划”。")
            self.assertEqual(paragraph.text, "资料名称：“年度计划”。")
            for run in paragraph.runs:
                if any(c in CHINESE_PUNCTUATION for c in run.text):
                    self.assertEqual(run._r.rPr.rFonts.get(qn("w:hAnsi")), "宋体")

    def test_number_separator_is_a_document_choice(self):
        compact = add_operation(self.doc, 2, "选择对象", "确认对象后继续。")
        spaced = add_operation(self.doc, 3, "选择对象", "确认对象后继续。", number_separator=" ")
        self.assertTrue(compact.text.startswith("2.选择对象。"))
        self.assertTrue(spaced.text.startswith("3. 选择对象。"))

    def test_unknown_content_role_is_rejected(self):
        paragraph = self.doc.add_paragraph(style="软著正文")
        with self.assertRaises(ValueError):
            add_content_runs(paragraph, [{"text": "测试文字", "role": "guess"}])

    def test_protected_content_can_choose_its_own_style(self):
        style = self.doc.styles.add_style("原文代码", WD_STYLE_TYPE.CHARACTER)
        set_east_asia_font(style, "等线", "Consolas")
        paragraph = self.doc.add_paragraph(style="软著正文")
        text = '{"message": "保留 “原文”", "limit": "10 kg"}'
        add_content_runs(paragraph, [{"role": "verbatim", "text": text, "style": "原文代码"}])
        self.assertEqual(paragraph.text, text)
        self.assertEqual(len(paragraph.runs), 1)
        self.assertEqual(paragraph.runs[0].style.name, "原文代码")

    def test_non_gui_tasks_do_not_require_window_roles_or_persistent_state(self):
        task = self.evidence["features"][0]["tasks"][0]
        for key in ("window_behavior", "user_role", "result_state", "next_step"):
            task.pop(key)
        for kind in ("cli", "api", "library", "background"):
            with self.subTest(kind=kind):
                task["interaction_kind"] = kind
                self.assertTrue(self.coverage()["structural_check_passed"])
        task["interaction_kind"] = "gui"
        self.assertFalse(self.coverage()["structural_check_passed"])

    def test_unknown_interaction_can_be_explained_without_gui_fields(self):
        task = self.evidence["features"][0]["tasks"][0]
        task["interaction_kind"] = "other"
        task.pop("window_behavior")
        self.assertFalse(self.coverage()["structural_check_passed"])
        task["interaction_description"] = "调用者发出指令，执行后取得处理结果。"
        self.assertTrue(self.coverage()["structural_check_passed"])

    def test_declared_non_numeric_section_and_table_anchor_are_supported(self):
        self.doc.add_paragraph("接口调用", style="软著二级标题")
        cell = self.doc.add_table(rows=1, cols=1).cell(0, 0)
        add_content_runs(cell.paragraphs[0], "转换输入并取得结果。")
        feature = self.evidence["features"][0]
        feature["manual_section"] = "接口调用"
        feature["tasks"][0]["manual_anchor"] = "转换输入并取得结果。"
        feature["tasks"][0]["interaction_kind"] = "api"
        feature["tasks"][0].pop("window_behavior")
        self.assertTrue(self.coverage()["structural_check_passed"])

    def test_non_numeric_peer_heading_stops_anchor_scope(self):
        self.doc.add_paragraph("接口调用", style="软著二级标题")
        self.doc.add_paragraph("本节介绍输入条件。", style="软著正文")
        self.doc.add_paragraph("其他调用", style="软著二级标题")
        self.doc.add_paragraph("转换输入并取得结果。", style="软著正文")
        feature = self.evidence["features"][0]
        feature["manual_section"] = "接口调用"
        feature["tasks"][0]["manual_anchor"] = "转换输入并取得结果。"
        self.assertFalse(self.coverage()["tasks"][0]["anchor_found"])

    def test_pending_check_cannot_hide_under_verified_summary(self):
        verification = self.evidence["features"][0]["tasks"][0]["verification"]
        verification["checks"] = [
            {"aspect": "code", "status": "verified", "method": "isolated declaration", "reference": "fixture"},
            {"aspect": "runtime", "status": "pending"},
        ]
        self.assertFalse(self.coverage()["structural_check_passed"])
        verification["checks"][1] = {"aspect": "gui", "status": "not_applicable", "reason": "本次隔离记录不涉及界面验证"}
        self.assertTrue(self.coverage()["structural_check_passed"])
        verification["checks"] = verification["checks"][1:]
        self.assertFalse(self.coverage()["structural_check_passed"])

    def test_custom_template_is_not_forced_into_default_cover_or_page_size(self):
        section = self.doc.sections[0]
        section.page_width = Cm(29.7)
        section.page_height = Cm(21)
        section.left_margin = Cm(2)
        section.right_margin = Cm(2)
        for paragraph in self.doc.paragraphs:
            if paragraph.text.replace("\n", "") == "使用手册":
                paragraph.text = "软件说明"
        report = self.format_report("--format-profile", "custom")
        self.assertFalse(report["issues"])
        self.assertEqual(report["format_profile"], "custom")
        self.assertTrue(self.format_report()["issues"])

    def test_free_operation_layout_does_not_require_numeric_prefixes(self):
        for paragraph in self.operations:
            paragraph.runs[0].text = re.sub(r"^\d+\.", "", paragraph.runs[0].text)
        self.assertFalse(self.format_report("--operation-layout", "free")["issues"])
        self.assertTrue(self.format_report()["issues"])

    def test_image_width_uses_actual_page_dimensions(self):
        section = self.doc.sections[0]
        section.page_width = Cm(29.7)
        section.page_height = Cm(21)
        section.left_margin = Cm(2)
        section.right_margin = Cm(2)
        png = self.root / "wide.png"
        Image.new("RGB", (1920, 1080), "white").save(png)
        self.doc.add_picture(str(png), width=Cm(22))
        self.doc.add_paragraph("图4-1 处理结果", style="软著图题")
        report = self.format_report("--format-profile", "custom")
        self.assertFalse(report["issues"])

    def test_technical_template_braces_and_language_patterns_require_context(self):
        self.doc.add_paragraph('接口模板使用{{value}}；首先选择输入，其次执行调用，最后核对输出。', style="软著正文")
        report = self.format_report()
        self.assertFalse(report["issues"])
        self.assertTrue(any("双花括号" in x for x in report["review_notes"]))
        self.assertTrue(any("顺序词" in x for x in report["review_notes"]))

    def test_structural_failure_has_an_explicit_machine_readable_outcome(self):
        for run in self.operations[0].runs:
            run.bold = True
        self.assertFalse(self.format_report()["structural_check_passed"])
        script = Path(__file__).with_name("audit_manual_docx.py")
        result = subprocess.run([sys.executable, str(script), str(self.docx), "--fail-on-issues",
                                 "--json-out", str(self.root / "strict.json"),
                                 "--md-out", str(self.root / "strict.md")], capture_output=True)
        self.assertEqual(result.returncode, 1)

    def test_clean_structure_succeeds_in_strict_mode(self):
        self.doc.save(self.docx)
        script = Path(__file__).with_name("audit_manual_docx.py")
        result = subprocess.run([sys.executable, str(script), str(self.docx), "--fail-on-issues",
                                 "--json-out", str(self.root / "strict.json"),
                                 "--md-out", str(self.root / "strict.md")], capture_output=True)
        self.assertEqual(result.returncode, 0)

    def test_missing_screenshot_source_is_rejected(self):
        self.doc.add_paragraph("图4-1 登记窗口", style="软著图题")
        self.evidence["features"][0]["tasks"][0]["screenshots"] = ["图4-1"]
        self.evidence["screenshots"] = [{"figure": "图4-1", "file": "absent.png", "module": "4.1 记录管理", "task_ids": ["create"],
                                          "purpose": "解释登记窗口", "visual_review": "verified"}]
        self.assertFalse(self.coverage()["structural_check_passed"])

    def test_integrated_prose_does_not_require_literal_labels(self):
        for paragraph in self.doc.paragraphs:
            if paragraph.text.startswith(("功能说明：", "页面内容：", "操作方式：", "页面作用：")):
                paragraph.text = "本段提供相应业务信息。"
        self.doc.save(self.docx)
        script = Path(__file__).with_name("audit_manual_docx.py")
        out = self.root / "integrated.json"
        subprocess.run([sys.executable, str(script), str(self.docx), "--module-layout", "integrated",
                        "--json-out", str(out), "--md-out", str(self.root / "integrated.md")],
                       check=True, capture_output=True)
        report = json.loads(out.read_text(encoding="utf-8"))
        self.assertFalse(report["issues"])
        self.assertTrue(report["manual_checks_required"])

    def test_screenshot_wrong_module_mapping_is_rejected(self):
        png = self.root / "window.png"
        Image.new("RGB", (1920, 1080), "white").save(png)
        self.doc.add_paragraph("图4-1 登记窗口", style="软著图题")
        self.evidence["features"][0]["tasks"][0]["screenshots"] = ["图4-1"]
        self.evidence["screenshots"] = [{"figure": "图4-1", "file": str(png), "module": "4.2 查询管理",
                                          "task_ids": ["create"], "purpose": "解释登记窗口", "visual_review": "verified"}]
        report = self.coverage()
        self.assertFalse(report["structural_check_passed"])
        self.assertTrue(any("模块不一致" in x["problem"] for x in report["issues"]))

    def test_heading_font_and_size_follow_multilevel_style_inheritance(self):
        base = self.doc.styles["软著一级标题"]
        middle = self.doc.styles.add_style("继承一级标题", WD_STYLE_TYPE.PARAGRAPH)
        middle.base_style = base
        derived = self.doc.styles.add_style("再次继承一级标题", WD_STYLE_TYPE.PARAGRAPH)
        derived.base_style = middle
        paragraph = next(p for p in self.doc.paragraphs if p.text == "四、软件操作说明")
        paragraph.style = derived
        self.assertFalse(self.format_report()["issues"])
        paragraph.runs[0].font.size = Pt(12)
        self.assertTrue(any("一级标题" in x["problem"] for x in self.format_report()["issues"]))

    def test_partial_direct_spacing_preserves_inherited_line_spacing(self):
        paragraph = self.operations[0]
        paragraph.paragraph_format.space_after = Pt(8)
        root = ET.fromstring(self.doc.styles.element.xml)
        styles, defaults = format_auditor.style_maps(root)
        fmt = format_auditor.effective_format(paragraph._p, styles, defaults)
        self.assertEqual(fmt["after"], 160)
        self.assertEqual(fmt["line"], 348)

    def test_character_style_inheritance_and_direct_plain_text(self):
        base = self.doc.styles.add_style("动作字符基类", WD_STYLE_TYPE.CHARACTER)
        base.font.bold = True
        derived = self.doc.styles.add_style("动作字符派生", WD_STYLE_TYPE.CHARACTER)
        derived.base_style = base
        paragraph = self.operations[0]
        for run in paragraph.runs:
            if run.bold:
                run.bold = None
                run.style = derived
        self.assertFalse(self.format_report()["issues"])
        paragraph.runs[0].bold = False
        self.assertTrue(self.format_report()["issues"])

    def test_missing_pillow_is_reported_as_unexecuted_image_check(self):
        png = self.root / "image.png"
        Image.new("RGB", (1600, 900), "white").save(png)
        picture = self.doc.add_picture(str(png), width=Cm(10))
        picture.height = Cm(10)
        self.doc.add_paragraph("图4-1 图像检查", style="软著图题")
        self.assertTrue(any("比例与原图不一致" in x["problem"] for x in self.format_report()["issues"]))
        self.doc.save(self.docx)
        out = self.root / "no-pillow.json"
        argv = ["audit_manual_docx", str(self.docx), "--json-out", str(out), "--md-out", str(self.root / "no-pillow.md")]
        with mock.patch.object(format_auditor, "Image", None), mock.patch.object(sys, "argv", argv):
            format_auditor.main()
        report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(report["skipped_checks"][0]["reason"], "缺少Pillow")
        self.assertNotIn("全部内嵌图片原始尺寸与比例", report["checked_scope"])
        self.assertIn("[未执行]", (self.root / "no-pillow.md").read_text(encoding="utf-8"))

    def test_unreadable_image_does_not_claim_ratio_was_checked(self):
        png = self.root / "image.png"
        Image.new("RGB", (1600, 900), "white").save(png)
        self.doc.add_picture(str(png), width=Cm(10))
        self.doc.add_paragraph("图4-1 图像检查", style="软著图题")
        self.doc.save(self.docx)
        import zipfile
        with zipfile.ZipFile(self.docx) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()}
        image_name = next(name for name in parts if name.startswith("word/media/"))
        parts[image_name] = b"not an image"
        with zipfile.ZipFile(self.docx, "w") as archive:
            for name, data in parts.items(): archive.writestr(name, data)
        out = self.root / "unreadable.json"
        argv = ["audit_manual_docx", str(self.docx), "--json-out", str(out), "--md-out", str(self.root / "unreadable.md")]
        with mock.patch.object(sys, "argv", argv): format_auditor.main()
        report = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(report["skipped_checks"])
        self.assertNotIn("全部内嵌图片原始尺寸与比例", report["checked_scope"])

    def test_non_gui_templates_use_actual_invocation_forms(self):
        for form in ("cli", "api", "library", "background", "mixed", "other"):
            with self.subTest(form=form):
                output = self.root / (form + ".docx")
                build(output, "独立工具", "V1.0", program_form=form, features_position="none")
                text = "\n".join(p.text for p in Document(output).paragraphs)
                self.assertNotIn("界面开发：", text)
                self.assertNotIn("{{页面名称}}", text)
                self.assertNotIn("页面内容：", text)
                self.assertNotIn("高清页面截图", text)
                self.assertFalse(Document(output).inline_shapes)

    def test_scripts_work_from_an_unrelated_current_directory(self):
        script = Path(__file__).with_name("create_manual_template.py").resolve()
        output = self.root / "调用输出" / "cli.docx"
        result = subprocess.run([sys.executable, "-X", "utf8", str(script), str(output),
                                 "--program-form", "cli"], cwd=self.root,
                                capture_output=True, check=True)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(output.is_file())


if __name__ == "__main__":
    unittest.main()
