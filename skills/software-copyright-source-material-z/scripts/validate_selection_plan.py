#!/usr/bin/env python3
from __future__ import annotations
import argparse
from pathlib import Path
from safe_io import check_outputs
from source_material_core import read_json, write_json, validate_plan, exit_status


def main():
    parser = argparse.ArgumentParser(description="校验完整源程序计划；不认证最终Word")
    parser.add_argument("plan")
    parser.add_argument("--report")
    parser.add_argument("--text-report")
    args = parser.parse_args()
    path = Path(args.plan).resolve()
    plan = {}
    try:
        plan = read_json(path)
        report, _ = validate_plan(plan, path)
    except (ValueError, OSError, TypeError, AttributeError, KeyError) as exc:
        report = {"stage": "plan_only", "status": "fail", "errors": [str(exc)], "unverified": [], "warnings": []}
    target = Path(args.report) if args.report else path.with_name(path.stem + "-validation.json")
    check_outputs([target, args.text_report], [path], [plan.get("project_root") if isinstance(plan, dict) else None])
    write_json(target, report)
    if args.text_report:
        text = ["检查阶段：计划，不是最终Word", "状态：" + report["status"]]
        for field in ("errors", "unverified", "warnings"):
            text.append(field + ":")
            text.extend("- " + item for item in report.get(field, []))
        Path(args.text_report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.text_report).write_text("\n".join(text) + "\n", encoding="utf-8")
    print(str(target))
    print(report["status"])
    return exit_status(report)


if __name__ == "__main__":
    raise SystemExit(main())
