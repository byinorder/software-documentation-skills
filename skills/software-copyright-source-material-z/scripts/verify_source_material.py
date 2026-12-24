#!/usr/bin/env python3
"""对最终DOCX及证据执行确定性核对，人工语义和视觉声明单独列示。"""
from __future__ import annotations
import argparse
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from safe_io import check_outputs
from source_material_core import read_json, write_json, digest, validate_plan, ordinary_window, exit_status

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
from coverage_review import coverage_check, link_tasks, evidence_brief


def docx_pages(path):
    """按显式逻辑分页提取正文；实际分页另用PDF检查。"""
    with zipfile.ZipFile(path) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))
    body = document.find(W + "body")
    errors, pages, rows = [], [], []
    if body.find(W + "tbl") is not None:
        errors.append("代码正文含表格，须单独适配来源核对，不能自动认证")
    for section in document.iter(W + "sectPr"):
        size = section.find(W + "pgSz")
        if size is None or abs(int(size.get(W + "w", 0)) - 11906) > 30 or abs(int(size.get(W + "h", 0)) - 16838) > 30:
            errors.append("页面不是纵向A4")
        columns = section.find(W + "cols")
        if columns is not None and (int(columns.get(W + "num", "1")) != 1 or len(columns.findall(W + "col")) > 1):
            errors.append("Word包含分栏，违反单栏交付约束")
    for paragraph in body.findall(W + "p"):
        if paragraph.find("./" + W + "pPr/" + W + "pageBreakBefore") is not None:
            flag = paragraph.find("./" + W + "pPr/" + W + "pageBreakBefore")
            if flag.get(W + "val", "true") not in {"false", "0", "off"} and rows:
                pages.append(rows)
                rows = []
        text, pieces, has_text, pagebreak = "", [], False, False
        for node in paragraph.iter():
            if node.tag == W + "t":
                text += node.text or ""
                has_text = True
            elif node.tag == W + "tab":
                text += "\t"
                has_text = True
            elif node.tag == W + "br":
                if node.get(W + "type") == "page":
                    if text or has_text:
                        pieces.append(text)
                    rows.extend(pieces)
                    if rows:
                        pages.append(rows)
                    rows, pieces, text, has_text = [], [], "", False
                    pagebreak = True
                else:
                    pieces.append(text)
                    text, has_text = "", True
        if has_text or text or not pagebreak:
            pieces.append(text)
        rows.extend(pieces)
    if rows:
        pages.append(rows)
    # 生成工具可能留下末尾控制空段，保留它供正文精确比较识别，不静默抹除代码空行。
    return pages, errors


def compact(text):
    return re.sub(r"\s+", "", text)


def restore(evidence, original):
    """还原只保留位置和长度的 v3 证据。分类一律取自冻结文件。"""
    version = evidence.get("schema_version")
    if version not in (2, 3):
        raise ValueError("不支持的证据版本")
    source = {x["index"]: x for x in original}
    for key in ("full_records", "selected_records"):
        for item in evidence[key]:
            index = item.get("index")
            if type(index) is not int or index not in source:
                raise ValueError("原行索引无效")
            row = source[index]
            if version == 3:
                if any(k in item for k in ("text", "parts", "line_kind")):
                    raise ValueError("版本三证据不接受外部正文或分类")
                lengths = item.pop("part_lengths")
                line = row["text"]
                if (not isinstance(lengths, list) or not lengths
                        or any(type(n) is not int or n < 0 or (not n and line) for n in lengths)
                        or sum(lengths) != len(line) or (not line and lengths != [0])):
                    raise ValueError("无损折行长度与冻结文件不符")
                pieces, start = [], 0
                for length in lengths:
                    pieces.append(line[start:start+length])
                    start += length
                item.update(text=line, parts=pieces)
            item["line_kind"] = row["line_kind"]


def check_pdf(path, expected, evidence, errors, label="提交"):
    """比对实际页、纵向 A4 和正文字符顺序。空白与缩进由 DOCX 逐行比较。"""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    margin = float(evidence["layout"]["margin_mm"]) * 72 / 25.4
    try:
        with open(path, "rb") as stream:
            reader = PdfReader(stream)
            if len(reader.pages) != len(expected):
                errors.append(f"{label}PDF实际{len(reader.pages)}页，设计为{len(expected)}页")
            for i, page in enumerate(reader.pages):
                box = page.cropbox
                h = float(box.height)
                if abs(float(box.width)-595.276) > 2 or abs(h-841.89) > 2 or page.rotation or page.user_unit != 1:
                    errors.append(f"{label}PDF第{i+1}页不是纵向A4")
                pieces = []
                def visitor(text, cm, tm, font, size):
                    y = tm[4]*cm[1] + tm[5]*cm[3] + cm[5] - float(box.bottom)
                    if text.strip() and margin-6 <= y <= h-margin+6:
                        pieces.append(text)
                page.extract_text(visitor_text=visitor)
                if i < len(expected) and compact("".join(pieces)) != compact("".join(expected[i])):
                    errors.append(f"{label}PDF第{i+1}页正文与设计不同，请核对截断、重排或文字提取异常")
    except (PyPdfError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError) as exc:
        raise ValueError("PDF解析失败，需人工复核") from exc


def verify(plan_path, evidence_path, document_path, pdf=None, coverage=None, render_review=None, manual=None, full_document=None, full_pdf=None, manual_audit=None):
    plan, evidence = read_json(plan_path), read_json(evidence_path)
    initial, original = validate_plan(plan, plan_path)
    errors, unknown = list(initial["errors"]), list(initial["unverified"])
    warnings = list(initial["warnings"])
    groups = {}
    if evidence.get("plan_sha256") != digest(plan_path):
        errors.append("证据未绑定本次计划哈希")
    if evidence.get("source_files") != initial["source_files"]:
        errors.append("冻结文件清单、原始行数或哈希与本次证据不符")
    if evidence.get("snapshot_id") != plan.get("snapshot_id"):
        errors.append("证据快照标识不一致")
    if evidence.get("document_sha256") != digest(document_path):
        errors.append("证据未绑定实际交付Word哈希")
    try:
        restore(evidence, original)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        errors.append("无法还原完整打印记录：" + str(exc))
        return {"stage": "final_artifact", "status": "fail", "checks": {"source_and_continuity":"fail"},
                "errors": errors, "unverified": unknown}
    full = evidence.get("full_records", [])
    raw = lambda items: [(x.get("index"), x.get("file"), x.get("source_line"), x.get("text")) for x in items]
    if raw(full) != raw(original):
        errors.append("完整打印记录与全部冻结生产源码不一致，存在遗漏、重复、重排或删改")
    by_index = {x.get("index"): x for x in full}
    for record in full:
        parts = record.get("parts", [])
        if not isinstance(parts, list) or not parts or "".join(parts) != record.get("text"):
            errors.append(f"无损折行还原失败：索引{record.get('index')}")
            break
    pages = evidence.get("full_pages", [])
    flattened = []
    selected = evidence.get("selected_records", [])
    expected_selected, expected_rows = [], []
    window = ordinary_window(len(pages))
    if evidence.get("submission_sequence_pages") != window:
        errors.append("提交窗口不是同一完整序列前后各连续三十页或不足六十页的全部")
    counts = []
    for pnum, page in enumerate(pages, 1):
        indices = page.get("record_indices", [])
        if page.get("sequence_page") != pnum:
            errors.append("完整分页页号不连续")
        flattened.extend(indices)
        rows, nonblank, program = [], 0, 0
        for index in indices:
            record = by_index.get(index)
            if record is None:
                errors.append("分页引用未知原行")
                continue
            if record.get("sequence_page") != pnum:
                errors.append("原行页码与完整分页不一致")
            rows.extend(record.get("parts", []))
            nonblank += bool(record.get("text", "").strip())
            program += record["line_kind"] == "code"
        if program < 50:
            errors.append(f"完整序列第{pnum}页不足五十条可识别程序原行")
        if evidence.get("schema_version") == 3 and (page.get("program_lines") != program
                or page.get("visual_rows") != len(rows) or page.get("nonblank_original_lines") != nonblank):
            errors.append(f"第{pnum}页统计与冻结文件不符")
        if pnum in window:
            submission_page = window.index(pnum) + 1
            expected_rows.append(rows)
            expected_selected.extend(dict(by_index[i], submission_page=submission_page) for i in indices if i in by_index)
            counts.append({"submission_page": submission_page, "sequence_page": pnum,
                           "nonblank_original_lines": nonblank, "program_lines": program, "visual_rows": len(rows)})
            if nonblank < 50:
                errors.append(f"提交第{submission_page}页不足五十条非空原始程序行")
    if flattened != [x.get("index") for x in full]:
        errors.append("完整分页没有逐行连续覆盖完整序列，存在跳跃或重复")
    if selected != expected_selected:
        errors.append("提交记录与完整打印序列窗口不一致")
    groups["source_and_continuity"] = "fail" if errors else "unverified" if unknown else "pass"
    if len(pages) > 60:
        if not full_document or not full_pdf:
            unknown.append("完整程序超过六十页，尚缺完整序列的实际渲染页数与前后窗口交叉核对")
            if groups["source_and_continuity"] == "pass":
                groups["source_and_continuity"] = "unverified"
        else:
            try:
                if evidence.get("full_document_sha256") != digest(full_document):
                    errors.append("完整Word未绑定本次证据")
                full_rows, full_xml_errors = docx_pages(full_document)
                errors.extend(full_xml_errors)
                designed_rows = [sum((by_index[i].get("parts", []) for i in page["record_indices"] if i in by_index), []) for page in pages]
                if full_rows != designed_rows:
                    errors.append("实际完整Word正文与冻结完整序列不同")
                check_pdf(full_pdf, designed_rows, evidence, errors, "完整")
                if errors:
                    groups["source_and_continuity"] = "fail"
            except (ImportError, OSError, ValueError) as exc:
                unknown.append("无法核对完整实际渲染序列：" + str(exc))
                groups["source_and_continuity"] = "unverified"
    before = len(errors)
    actual_rows, xml_errors = docx_pages(document_path)
    errors.extend(xml_errors)
    if actual_rows != expected_rows:
        errors.append("实际Word正文或设计分页与逐行证据不同")
    if not pdf:
        unknown.append("没有实际渲染PDF，Word真实分页尚未验证")
        groups["format"] = "fail" if len(errors) > before else "unverified"
    else:
        try:
            check_pdf(pdf, expected_rows, evidence, errors)
            groups["format"] = "fail" if len(errors) > before else "pass"
        except (ImportError, OSError, ValueError) as exc:
            unknown.append("无法核对实际PDF：" + str(exc))
            groups["format"] = "unverified"
    features, weights, links = [], {}, []
    groups["task_alignment"] = "unverified" if plan.get("coverage_policy", {}).get("joint_review") or manual_audit else "not_requested"
    if coverage:
        coverage_data = read_json(coverage)
        features, weights, c_errors, c_unknown = coverage_check(coverage_data, selected, full,
                                                               plan.get("coverage_policy", {}), manual,
                                                               {x["file"]: x["physical_lines"] for x in initial["source_files"]})
        cross_errors, cross_pending, links = link_tasks(plan, coverage_data, read_json(manual_audit) if manual_audit else None, manual, manual_audit)
        if cross_errors or cross_pending or manual_audit:
            groups["task_alignment"] = "fail" if cross_errors else "unverified" if cross_pending else "pass"
        c_errors.extend(cross_errors)
        c_unknown.extend(cross_pending)
        errors.extend(c_errors)
        unknown.extend(c_unknown)
        groups["functional_coverage"] = "fail" if c_errors else "unverified" if c_unknown else "pass"
        groups["weighted_selection"] = "fail" if any("占比" in x or "core_min_share" in x for x in c_errors) else "unverified" if c_errors or c_unknown else "pass"
    else:
        unknown.append("缺少本次说明书功能证据和权重核对")
        groups["functional_coverage"] = groups["weighted_selection"] = "unverified"
    groups["render_readability"] = "unverified"
    if render_review and pdf:
        visual = read_json(render_review)
        bound = visual.get("document_sha256") == digest(document_path) and visual.get("pdf_sha256") == digest(pdf)
        flags = ("all_pages_reviewed", "readable", "no_clipping", "headers_and_page_numbers_correct")
        if not bound:
            errors.append("视觉核对记录未绑定实际Word和PDF")
            groups["render_readability"] = "fail"
        elif any(visual.get(k) is False for k in flags):
            errors.append("视觉核对记录存在未通过项")
            groups["render_readability"] = "fail"
        elif all(visual.get(k) is True for k in flags) and visual.get("reviewed_at") and visual.get("basis"):
            groups["render_readability"] = "pass"
    if groups["render_readability"] == "unverified":
        unknown.append("全部页可读性、截断和页眉页码尚无本次视觉核对")
    result = {"stage": "final_artifact", "status": "fail" if errors else "unverified" if unknown else "pass",
            "document_sha256": digest(document_path), "checks": groups, "page_counts": counts,
            "designed_full_pages": len(pages), "submission_pages": len(expected_rows), "features": features,
            "weights": weights, "task_links": links, "errors": list(dict.fromkeys(errors)), "unverified": list(dict.fromkeys(unknown)),
            "warnings": warnings, "attestation_boundary": "语义、分类、完整说明书和视觉结论为有依据的人工记录；本脚本不判断权属或登记结果。"}
    result["brief"] = evidence_brief(result)
    return result


def main():
    parser = argparse.ArgumentParser(description="核对实际提交Word及冻结来源，未知不能视为通过")
    parser.add_argument("plan")
    parser.add_argument("evidence")
    parser.add_argument("document")
    for flag in ("pdf", "coverage", "render-review", "manual", "full-document", "full-pdf", "manual-audit", "report"):
        parser.add_argument("--" + flag, required=flag == "report")
    args = parser.parse_args()
    try:
        check_outputs([args.report], [v for k,v in vars(args).items() if k != "report"], [read_json(args.plan).get("project_root")])
        report = verify(args.plan, args.evidence, args.document, args.pdf, args.coverage, args.render_review, args.manual, args.full_document, args.full_pdf, args.manual_audit)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile, ET.ParseError) as exc:
        report = {"stage": "final_artifact", "status": "fail", "errors": ["核对中止：" + str(exc)], "unverified": []}
    check_outputs([args.report], [v for k,v in vars(args).items() if k != "report"])
    write_json(args.report, report)
    print(str(args.report))
    print(report["status"])
    return exit_status(report)


if __name__ == "__main__":
    raise SystemExit(main())
