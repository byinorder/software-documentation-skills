#!/usr/bin/env python3
"""源程序材料共享不变量。不推断权属或功能语义。"""
from __future__ import annotations
import hashlib
import json
import math
import os
from pathlib import Path
from source_review import DEFAULT_EXTENSIONS, discover, boundary_digest, sensitive, private_config
from line_review import classify
from datetime import date
from urllib.parse import urlsplit


def rules_current(rules):
    if not isinstance(rules, dict):
        return False
    try:
        text = rules["date"]
        day = date.fromisoformat(text)
        link = urlsplit(rules["url"])
        basis = rules["basis"].strip()
        hosts = ("ncac.gov.cn", "ccopyright.com.cn", "gov.cn")
        site = link.hostname or ""
        return (day.isoformat() == text and 0 <= (date.today()-day).days <= 30
                and link.scheme == "https" and not link.username and not link.password
                and link.port in (None, 443) and link.path.strip("/") not in ("", "index.html")
                and any(site == h or site.endswith("." + h) for h in hosts)
                and len(basis) >= 8 and not any(t in basis.lower() for t in ("待核", "待填", "占位", "示例", "todo", "http")))
    except (TypeError, KeyError, ValueError, AttributeError):
        return False


CLASSIFICATIONS = {"first_party_production", "third_party", "generated", "test", "tool", "resource"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def source_path(root, value):
    rel = str(value).replace("\\", "/")
    if not rel or Path(rel).is_absolute() or ":" in rel:
        raise ValueError("需要项目内相对路径")
    if ".." in Path(rel).parts:
        raise ValueError("相对路径不得包含上级目录")
    candidate = root / rel
    target = candidate.resolve()
    if candidate != target:
        raise ValueError("清单不接受符号链接或重解析路径")
    if not target.is_relative_to(root):
        raise ValueError("路径越出冻结项目")
    if private_config(target.name):
        raise ValueError("凭据配置不作为源码读取，请在独立副本中排除")
    if not target.is_file():
        raise ValueError("源文件不存在")
    return target, target.relative_to(root).as_posix()


def ordinary_window(total):
    return list(range(1, total + 1)) if total <= 60 else list(range(1, 31)) + list(range(total - 29, total + 1))


def validate_plan(data, plan_path=None, *, repository_only=False):
    errors, warnings, unverified = [], [], []
    pending_risks, gaps, boundary = [], [], None
    records, files = [], []
    root = Path(str(data.get("project_root", ""))).expanduser().resolve()
    v2 = data.get("schema_version") == 2
    if not v2:
        unverified.append("legacy_plan_requires_migration：旧计划仅审查，不能生成新提交版")
    for field in ("software_name", "version", "snapshot_id", "project_root"):
        if not str(data.get(field, "")).strip():
            errors.append(f"缺少{field}")
    if not root.is_dir():
        errors.append("project_root不是有效目录")
    policy = data.get("blank_line_policy", "preserve")
    if policy not in {"preserve", "omit"}:
        errors.append("blank_line_policy只能preserve或omit")
    if v2 and policy == "omit" and not data.get("blank_line_reason"):
        errors.append("省略纯空行须记录blank_line_reason")
    if v2:
        for option in ("joint_review","all_major_required","minor_details_may_be_omitted"):
            cp = data.get("coverage_policy",{})
            if option in cp and type(cp[option]) is not bool:
                errors.append("coverage_policy布尔值无效："+option)
        if not repository_only and data.get("deposit_mode") != "ordinary":
            errors.append("该自动流水线仅支持明确的ordinary一般交存；例外交存需另行适用方案")
        if not repository_only and data.get("layout", {}).get("columns", 1) != 1:
            errors.append("生成约束要求单栏")
        review = data.get("inventory_review", {})
        if not (review.get("complete") is True and review.get("basis") and review.get("reviewed_at")):
            unverified.append("完整程序边界及排除依据尚未人工复核")
        rules = data.get("rules_review", {})
        if not repository_only and not rules_current(rules):
            unverified.append("规则核对未完成：需近30天实际核对日期、官方 HTTPS 详情页及具体适用依据")
    manifest = {}
    entries = data.get("source_inventory", [])
    if v2 and not entries:
        errors.append("版本二缺少完整source_inventory")
    if not str(data.get("project_root") or "").strip():
        entries = []
    for item in entries:
        if not isinstance(item, dict):
            errors.append("inventory项不是对象")
            continue
        try:
            full, rel = source_path(root, item.get("file", ""))
            key = os.path.normcase(str(full))
            if key in manifest:
                errors.append(f"清单重复文件：{rel}")
                continue
            if item.get("classification") not in CLASSIFICATIONS:
                errors.append(f"分类不明：{rel}")
            if not item.get("reason"):
                errors.append(f"缺少分类依据：{rel}")
            if item.get("sha256") != digest(full):
                errors.append(f"快照哈希缺失或不一致：{rel}")
            manifest[key] = dict(item, _relative=rel, _path=full)
        except (ValueError, OSError) as exc:
            errors.append(f"清单路径错误：{item.get('file')}：{exc}")
    if v2 and root.is_dir() and str(data.get("project_root") or "").strip():
        extensions = DEFAULT_EXTENSIONS | {"."+x.lower().lstrip(".") for x in data.get("extra_extensions", [])}
        scan = discover(root, extensions, data.get("include_dependencies") is True)
        known = {os.path.normcase(info["_relative"]) for info in manifest.values()}
        gaps = [file for file in scan["candidates"] if os.path.normcase(file) not in known]
        if gaps:
            errors.append("清单遗漏项目候选文件，需逐一分类："+"、".join(gaps[:12]))
        unseen = [file for file in scan["unknown_files"] if os.path.normcase(file) not in known]
        boundary = boundary_digest(scan, unseen)
        if boundary and (review.get("boundary_sha256") != boundary or not isinstance(review.get("boundary_basis"),str)
                         or not review["boundary_basis"].strip()):
            unverified.append("未知文件或依赖目录未复核，见boundary_sha256及盘点报告")
        if scan["blocked"]:
            unverified.append("未跟随链接或路径不可读，请提供可独立读取的冻结副本："+"、".join(x["file"] for x in scan["blocked"][:10]))
    reviewed = {(v.get("file"),v.get("line"),v.get("category"),v.get("sha256")) for v in data.get("sensitive_review", [])
                if v.get("result") == "false_positive" and all(isinstance(v.get(k),str) and v[k].strip() for k in ("basis","reviewed_at"))}
    sequence = data.get("source_sequence", [])
    if not str(data.get("project_root") or "").strip():
        sequence = []
    if not isinstance(sequence, list) or not sequence:
        errors.append("source_sequence必须非空")
        sequence = []
    seen = set()
    for pos, item in enumerate(sequence, 1):
        if not isinstance(item, dict):
            errors.append(f"序列第{pos}项不是对象")
            continue
        try:
            full, rel = source_path(root, item.get("file", ""))
            key = os.path.normcase(str(full))
            if key in seen:
                errors.append(f"同一文件重复或分段出现，可能跳跃或反向：{rel}")
            seen.add(key)
            info = manifest.get(key, {})
            if v2 and info.get("classification") != "first_party_production":
                errors.append(f"序列文件未分类为自研生产程序：{rel}")
            encoding = info.get("encoding", item.get("encoding", "utf-8-sig"))
            raw = full.read_bytes()
            actual_hash = hashlib.sha256(raw).hexdigest()
            if v2 and actual_hash != info.get("sha256"):
                errors.append("生产文件与已复核快照不一致："+rel)
            lines = raw.decode(encoding, errors="strict").splitlines()
            for risk in sensitive(rel,lines):
                if (rel,risk["line"],risk["category"],actual_hash) not in reviewed:
                    pending_risks.append(risk)
            start = item.get("start_line", 1)
            end = item.get("end_line", len(lines))
            if not isinstance(start, int) or not isinstance(end, int) or start != 1 or end != len(lines):
                errors.append(f"完整序列不得截取文件内部范围：{rel}，应为1至{len(lines)}")
            if item.get("sha256") and item["sha256"] != actual_hash:
                errors.append(f"序列哈希不一致：{rel}")
            files.append({"file": rel, "sha256": actual_hash, "encoding": encoding, "physical_lines": len(lines)})
            kinds = classify(rel, lines)
            if "unknown" in kinds:
                warnings.append("含未识别行，未计入程序行数，请复核语言及分词结果："+rel)
            for number, line in enumerate(lines, 1):
                if policy == "omit" and not line.strip():
                    continue
                records.append({"index": len(records) + 1, "file": rel, "source_line": number, "text": line, "line_kind": kinds[number-1]})
        except (ValueError, OSError, UnicodeError, LookupError) as exc:
            errors.append(f"序列第{pos}项读取失败：{item.get('file')}：{exc}")
    for key, item in manifest.items():
        if item.get("classification") == "first_party_production" and key not in seen:
            errors.append(f"自研生产文件被遗漏：{item['_relative']}")
    if pending_risks:
        unverified.append("生产源码存在未核实的敏感内容，见sensitive_locations，暂不生成材料")
    estimate = None
    if not repository_only and data.get("lines_per_page"):
        try:
            n = int(data["lines_per_page"])
            if n < 50:
                errors.append("计划行数低于本次保守最低值五十")
            else:
                estimate = math.ceil(len(records) / n)
                warnings.append("lines_per_page仅作估算，不能证明Word实际分页或有效程序行数")
        except (TypeError, ValueError):
            errors.append("lines_per_page不是有效整数")
    report = {"stage": "plan_only", "status": "fail" if errors else "unverified" if unverified else "pass",
              "sensitive_locations": pending_risks,"missing_candidates": gaps, "boundary_sha256": boundary,
              "plan": str(plan_path) if plan_path else None, "software_name": data.get("software_name"),
              "version": data.get("version"), "snapshot_id": data.get("snapshot_id"), "source_files": files,
              "original_records": len(records), "original_nonblank_lines": sum(bool(x['text'].strip()) for x in records),
              "line_counts": {k: sum(x["line_kind"] == k for x in records) for k in ("code", "comment", "blank", "unknown")},
              "estimated_pages_not_actual": estimate, "errors": errors, "warnings": warnings, "unverified": unverified,
              "notice": "仅计划校验；不代表Word、功能语义、权属或登记结果通过。"}
    return report, records


def exit_status(report):
    return 1 if report.get("errors") else 2 if report.get("unverified") else 0
