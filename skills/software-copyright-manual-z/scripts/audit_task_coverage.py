#!/usr/bin/env python3
"""核对任务清单、证据记录与说明书位置；不替代真实运行和语义判断。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from safe_io import check_outputs
from xml.etree import ElementTree as ET

from audit_manual_docx import W, attr, child, numbered_texts, paragraph_text
from figure_binding import embedded_at_captions, bind_figures


def task_anchor_key(text: str) -> str:
    """仅兼容动作编号后的间隔，不改变英文词组、路径或正文中的空格。"""
    return re.sub(r"^(\d+[.．])[ \t\u3000]+(?=[^\d\s][^。]*。)", r"\1", text)


def outline_level(paragraph, styles_root):
    ppr = child(paragraph, "pPr")
    level = child(ppr, "outlineLvl")
    if level is not None:
        return int(attr(level, "val", "9"))
    styles = {attr(s, "styleId"): s for s in styles_root.findall(W + "style")}
    identifier = attr(child(ppr, "pStyle"), "val", "")
    seen = set()
    while identifier and identifier not in seen:
        seen.add(identifier)
        style = styles.get(identifier)
        if style is None:
            break
        level = child(child(style, "pPr"), "outlineLvl")
        if level is not None:
            return int(attr(level, "val", "9"))
        identifier = attr(child(style, "basedOn"), "val", "")
    return None


def audit(docx: Path, evidence_file: Path, screenshot_root=None) -> dict:
    evidence = json.loads(evidence_file.read_text(encoding="utf-8-sig"))
    if not isinstance(evidence, dict):
        raise ValueError("证据图根节点必须是对象")
    with zipfile.ZipFile(docx) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))
        styles = ET.fromstring(archive.read("word/styles.xml"))
        numbering = ET.fromstring(archive.read("word/numbering.xml")) if "word/numbering.xml" in archive.namelist() else None
        body = child(document, "body")
        paragraphs = list(body.iter(W + "p")) if body is not None else []
        texts, _ = numbered_texts(paragraphs, numbering, styles)
        captions = embedded_at_captions(archive, paragraphs, texts)
        header_texts = []
        for name in archive.namelist():
            if re.fullmatch(r"word/header\d+\.xml", name):
                header = ET.fromstring(archive.read(name))
                header_texts.extend(paragraph_text(p) for p in header.findall(".//" + W + "p"))
    issues = []

    def issue(location, problem):
        issues.append({"location": location, "problem": problem})

    for field in ("software_name", "version", "snapshot_id"):
        if not isinstance(evidence.get(field), str) or not evidence[field].strip():
            issue("证据图", "缺少有效字段：" + field)
    full_text = "\n".join(texts + header_texts)
    for field in ("software_name", "version"):
        value = evidence.get(field)
        if not isinstance(value, str) or not value:
            continue
        pattern = re.escape(value)
        if field == "version":
            prefix = re.escape(str(evidence.get("software_name","")))
            pattern = rf"(?:(?<![A-Za-z0-9])|{prefix}){pattern}(?![A-Za-z0-9]|\.\d)"
        if not re.search(pattern, full_text):
            issue("身份对应", field + "未出现在正文中，需核对封面和版本")

    sections = {}
    current = None
    current_level = None
    raw_features = evidence.get("features", [])
    declared_sections = {f.get("manual_section") for f in raw_features if isinstance(f, dict) and isinstance(f.get("manual_section"), str)} if isinstance(raw_features, list) else set()
    for paragraph, text in zip(paragraphs, texts):
        level = outline_level(paragraph, styles)
        if text in declared_sections or re.match(r"^\d+\.\d+\s+", text):
            current = text
            current_level = level if level is not None and level < 9 else 1
            if current in sections:
                issue(current, "二级标题重复，不能唯一定位任务")
            sections.setdefault(current, [])
        elif re.match(r"^[一二三四五六七八九十百]+、", text) or (level is not None and level < 9 and current_level is not None and level <= current_level):
            current = None
            current_level = None
        elif current:
            sections[current].append(text)
    figures = set()
    figure_sections = {t: section for section, items in sections.items() for t in items if t.startswith("图")}
    actual_sections = {}
    for text in texts:
        match = re.match(r"^图\s*(\d+)(?:[-－](\d+))?\s+", text)
        if match:
            figure_id = "图" + match.group(1) + ("-" + match.group(2) if match.group(2) else "")
            figures.add(figure_id)
            actual_sections[figure_id] = figure_sections.get(text)

    inventory = evidence.get("task_inventory")
    if not isinstance(inventory, list):
        issue("任务清单", "尚未建立task_inventory，无法确认从实际软件调查得到的任务覆盖")
        inventory = []
    inventory_ids = []
    expected = set()
    for item in inventory:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
            issue("任务清单", "存在无有效id的任务")
            continue
        identifier = item["id"]
        inventory_ids.append(identifier)
        if item.get("disposition") == "documented":
            expected.add(identifier)
        elif item.get("disposition") == "excluded":
            if not isinstance(item.get("reason"), str) or not item["reason"].strip():
                issue(identifier, "排除任务缺少具体理由")
        else:
            issue(identifier, "任务范围未决定，应填写documented或excluded")
    for identifier, count in Counter(inventory_ids).items():
        if count > 1:
            issue(identifier, "调查任务清单中id重复")

    features = evidence.get("features")
    if not isinstance(features, list) or not features:
        issue("功能证据", "features不是非空列表")
        features = []
    task_ids = []
    task_sections = {}
    records = []
    task_figure_refs = []
    required_strings = ("title", "trigger", "feedback", "manual_anchor")
    required_lists = ("entry_path", "process", "evidence_refs")
    for feature in features:
        if not isinstance(feature, dict):
            issue("功能证据", "功能记录必须是对象")
            continue
        section = feature.get("manual_section", "")
        if not isinstance(section, str):
            section = ""
        if section not in sections:
            issue(str(section), "模块标题未在正文中找到")
        tasks = feature.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            issue(str(section), "尚未建立用户任务，原输入输出清单不能替代操作覆盖")
            continue
        for task in tasks:
            if not isinstance(task, dict) or not isinstance(task.get("id"), str) or not task["id"].strip():
                issue(str(section), "任务记录缺少有效id")
                continue
            identifier = task["id"]
            task_ids.append(identifier)
            task_sections[identifier] = section
            interaction = task.get("interaction_kind", "gui")
            if interaction not in {"gui", "cli", "api", "library", "background", "mixed", "other"}:
                issue(identifier, "交互类型无效，不能据此选择核对方式")
            if interaction in {"gui", "mixed"} and not isinstance(task.get("window_behavior"), str):
                issue(identifier, "图形交互任务未记录页面或窗口行为")
            elif interaction in {"gui", "mixed"} and not task["window_behavior"].strip():
                issue(identifier, "图形交互任务的页面或窗口行为为空")
            if interaction == "other" and not str(task.get("interaction_description", "")).strip():
                issue(identifier, "其他交互类型未说明实际触发、输入和反馈方式")
            for field in required_strings:
                if not isinstance(task.get(field), str) or not task[field].strip():
                    issue(identifier, "未记录" + field)
            for field in required_lists:
                value = task.get(field)
                if not isinstance(value, list) or not value or any(not isinstance(v, str) or not v.strip() for v in value):
                    issue(identifier, "未记录有效的" + field)
            anchor = task.get("manual_anchor")
            matches = [t for t in sections.get(section, [])
                       if task_anchor_key(anchor) in task_anchor_key(t)] if isinstance(anchor, str) and anchor.strip() else []
            anchor_hits = len(matches)
            anchor_found = anchor_hits == 1
            if anchor_hits > 1:
                issue(identifier, "正文锚点对应多段，请选取有区分度的原文")
            elif not anchor_found:
                issue(identifier, "编号任务锚点未在其声明模块中找到")
            # 只核对编辑前明确指定的原文片段。不跨任务借用同名词，也不猜测语义等价。
            locked = task.get("critical_text", [])
            if not isinstance(locked, list) or not all(isinstance(x,str) and x.strip() for x in locked):
                issue(identifier, "critical_text 需要非空原文组成的列表")
            elif anchor_found:
                for pos, phrase in enumerate(locked, 1):
                    left = r"(?<![A-Za-z0-9_])" if re.match("[A-Za-z0-9_]", phrase) else ""
                    right = r"(?![A-Za-z0-9_])" if re.search("[A-Za-z0-9_]$", phrase) else ""
                    if not re.search(left + re.escape(phrase) + right, matches[0]):
                        issue(identifier, f"锚点段落的第{pos}项关键原文发生变化，请核对条件或界面原文")
            verification = task.get("verification")
            if not isinstance(verification, dict):
                verification = {}
            status = verification.get("status", "pending")
            if status != "verified":
                issue(identifier, "任务验证尚未完成，不能自动宣称操作已核对")
            if not all(isinstance(verification.get(k), str) and verification[k].strip() for k in ("method", "reference")):
                issue(identifier, "验证方式或验证依据未记录")
            checks = verification.get("checks")
            if checks is not None:
                if not isinstance(checks, list) or not checks:
                    issue(identifier, "分项验证需要非空检查列表")
                    checks = []
                for check in checks:
                    if not isinstance(check, dict) or not str(check.get("aspect", "")).strip():
                        issue(identifier, "分项验证缺少检查方面")
                        continue
                    check_status = check.get("status")
                    if check_status == "verified":
                        if not all(isinstance(check.get(k), str) and check[k].strip() for k in ("method", "reference")):
                            issue(identifier, "分项验证通过但没有方式与依据：" + str(check["aspect"]))
                    elif check_status == "not_applicable":
                        if not isinstance(check.get("reason"), str) or not check["reason"].strip():
                            issue(identifier, "不适用检查未记录理由：" + str(check["aspect"]))
                    else:
                        issue(identifier, "分项验证未完成或状态无效：" + str(check["aspect"]))
                if not any(isinstance(c, dict) and c.get("status") == "verified" for c in checks):
                    issue(identifier, "分项验证没有已核对依据，不能将全部不适用视为已验证")
            references = task.get("screenshots", [])
            if not isinstance(references, list) or any(not isinstance(v, str) for v in references):
                issue(identifier, "screenshots应为图号字符串列表，纯文字任务允许空列表")
                references = []
            for figure in references:
                task_figure_refs.append((identifier, figure))
                if figure not in figures:
                    issue(identifier, "正文未找到引用图号：" + figure)
            steps = task.get("required_steps", [])
            if not isinstance(steps, list) or any(not isinstance(v,str) or not v.strip() for v in steps) or len(steps) != len(set(steps)):
                issue(identifier, "required_steps需要唯一的非空环节标识")
                steps = []
            records.append({"id": identifier, "section": section, "title": task.get("title"),
                            "required_steps": steps, "anchor_found": anchor_found, "declared_verification": status})
        gaps = feature.get("gaps", [])
        if gaps:
            issue(str(section), "仍有未解决证据缺口：" + json.dumps(gaps, ensure_ascii=False))
    for identifier, count in Counter(task_ids).items():
        if count > 1:
            issue(identifier, "已写任务id重复")
    actual = set(task_ids)
    for identifier in sorted(expected - actual):
        issue(identifier, "调查清单中的主要任务未分配正文与证据")
    for identifier in sorted(actual - expected):
        issue(identifier, "已写任务未与调查清单的documented任务对应")

    screenshot_records = evidence.get("screenshots", [])
    if not isinstance(screenshot_records, list):
        issue("截图清单", "screenshots应为列表")
        screenshot_records = []
    mapped_figures = []
    entries, reverse_links = [], set()
    for record in screenshot_records:
        if not isinstance(record, dict):
            issue("截图清单", "截图记录必须是对象")
            continue
        figure = record.get("figure", "")
        if not isinstance(figure, str):
            issue("截图清单", "figure应为图号字符串")
            figure = ""
        mapped_figures.append(figure)
        if figure not in figures:
            issue(str(figure), "截图图号与正文不对应")
        file = record.get("file")
        if not isinstance(file, str) or not file:
            issue(str(figure), "未记录截图文件")
        else:
            source = Path(file)
            if not source.is_absolute():
                source = evidence_file.parent / source
            boundary = Path(screenshot_root or evidence_file.parent).resolve()
            if not source.resolve().is_relative_to(boundary):
                issue(str(figure), "截图路径超出指定截图目录")
            elif not source.is_file():
                issue(str(figure), "截图文件不存在：" + str(source))
            elif figure:
                entries.append((record, source))
        if not isinstance(record.get("purpose"), str) or not record["purpose"].strip():
            issue(str(figure), "未记录图片解释用途")
        module = record.get("module")
        if not isinstance(module, str) or module not in sections:
            issue(str(figure), "截图模块没有对应正文标题")
        elif actual_sections.get(figure) and actual_sections[figure] != module:
            issue(figure, "正文图题所在章节与截图登记模块不一致")
        if record.get("visual_review") != "verified":
            issue(str(figure), "图片内容与可读性尚待视觉核对")
        references = record.get("task_ids", [])
        if not isinstance(references, list):
            issue(str(figure), "task_ids应为列表")
            references = []
        for identifier in references:
            if not isinstance(identifier, str) or identifier not in actual:
                issue(str(figure), "截图关联任务不存在：" + str(identifier))
            elif module != task_sections[identifier]:
                issue(str(figure), "截图模块与关联任务所在模块不一致：" + identifier)
            else:
                reverse_links.add((identifier, figure))
    for figure, count in Counter(mapped_figures).items():
        if count > 1:
            issue(str(figure), "截图图号重复登记")
    for identifier, figure in task_figure_refs:
        if figure not in mapped_figures:
            issue(identifier, "引用图号没有截图状态记录：" + figure)
    for figure in sorted(figures - set(mapped_figures)):
        issue(figure, "正文图片未登记截图来源与核对状态")
    for identifier, figure in sorted(reverse_links.symmetric_difference(task_figure_refs)):
        issue(identifier, "任务和图号未双向对应：" + figure)
    bindings, notes = bind_figures(entries, captions, issue)

    return {
        "contract": "manual-task-review/1", "scope": evidence.get("scope", "unspecified"),
        "identity": {k: evidence.get(k) for k in ("software_name", "version", "snapshot_id")},
        "document_sha256": hashlib.sha256(docx.read_bytes()).hexdigest(),
        "map_sha256": hashlib.sha256(evidence_file.read_bytes()).hexdigest(),
        "figure_bindings": bindings, "review_notes": notes,
        "document": str(docx), "evidence_map": str(evidence_file),
        "expected_tasks": len(expected), "mapped_tasks": len(actual), "tasks": records,
        "structural_check_passed": not issues, "issues": issues,
        "checked_scope": ["任务清单与证据分配", "模块内正文锚点", "必要操作记录", "图号与原图及内嵌图对应", "声明的核对状态"],
        "manual_checks_required": ["调查清单是否真的覆盖软件", "填写内容与真实行为是否一致", "角色及状态流转", "图中文字与业务关系", "自然表达与章节重复", "PDF实际显示"],
        "notice": "脚本核对内部记录与正文结构，verified是执行者声明，结构通过不证明真实运行已完成。",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx")
    parser.add_argument("evidence_map")
    parser.add_argument("--out", required=True)
    parser.add_argument("--screenshot-root", help="截图实际根目录，默认使用证据表目录")
    args = parser.parse_args()
    try:
        report = audit(Path(args.docx).resolve(), Path(args.evidence_map).resolve(), args.screenshot_root)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as error:
        raise SystemExit("覆盖核对未完成：" + str(error)) from error
    check_outputs([args.out], [args.docx, args.evidence_map])
    output = Path(args.out).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)
    return 0 if report["structural_check_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
