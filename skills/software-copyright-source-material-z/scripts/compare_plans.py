"""比较同一快照和排版下有业务依据的完整文件顺序。只作试排，不生成提交版。"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
from safe_io import check_outputs

from build_source_material import design, prepare
from coverage_review import coverage_check, link_tasks, named
from source_material_core import digest, read_json, validate_plan, write_json


def compare(plan, orders, coverage, manual, latin, cjk, audit_path=None):
    checked, records = validate_plan(plan)
    if checked["status"] != "pass":
        raise ValueError("；".join(checked["errors"]+checked["unverified"]))
    if not isinstance(orders,list) or not 1 <= len(orders) <= 4:
        raise ValueError("提供1至4个有模块组织依据的备选顺序")
    policy = plan.get("coverage_policy",{})
    cross, pending, _ = link_tasks(plan,coverage,read_json(audit_path) if audit_path else None, manual,audit_path)
    if cross or pending:
        raise ValueError("；".join(cross+pending))
    original = [x["file"] for x in checked["source_files"]]
    physical = {x["file"]:x["physical_lines"] for x in checked["source_files"]}
    options = [{"name":"原计划","basis":"原计划的完整文件顺序","files":original}] + orders
    seen, names = set(), set()
    for opt in options:
        name, files = opt.get("name"), opt.get("files")
        if (not named(name) or not named(opt.get("basis")) or name in names or not isinstance(files,list)
                or Counter(files) != Counter(original) or tuple(files) in seen):
            raise ValueError("备选需要唯一名称、依据和相同的完整文件集合，不能重复顺序、增删或截取文件")
        seen.add(tuple(files))
        names.add(name)
    layout, capacity = prepare(records,plan,latin,cjk)
    by_file = defaultdict(list)
    for row in records:
        by_file[row["file"]].append(row)
    eligible, reports = [], []
    for opt in options:
        rows = [row for name in opt["files"] for row in by_file[name]]
        for index, row in enumerate(rows,1):
            row["index"] = index
        try:
            pages, window, _, chosen = design(rows,capacity)
        except ValueError as exc:
            reports.append({**opt,"status":"infeasible","errors":[str(exc)]})
            continue
        features, weights, errors, pending = coverage_check(coverage,chosen,rows,policy,manual,physical)
        counts = {}
        for tier in ("core","major","ordinary","detail"):
            group = [f for f in features if f["tier"]==tier]
            counts[tier] = {"complete":sum(f["extent"]=="complete" for f in group),
                            "meets_minimum":sum(f["status"]=="pass" for f in group),"total":len(group)}
        valid = not errors and not pending
        if valid:
            eligible.append(((counts["major"]["complete"]+counts["core"]["complete"],
                             counts["core"]["complete"],weights["core_share"],
                             -weights["category_lines"].get("support",0)),opt["name"]))
        reports.append({**opt, "status":"candidate" if valid else "incomplete",
                        "designed_pages":len(pages),"submission_sequence_pages":window,"counts":counts,
                        "weights":weights,"features":features,"errors":errors,"unverified":pending})
    best = max(eligible,key=lambda pair:pair[0])[1] if eligible else None
    return {"stage":"design_comparison_only","layout":layout,"recommended_for_render":best,
            "notice":"仅比较设计分页。只推荐满足证据要求的方案，依次比较主要及核心完整项数、核心完整项数、审定特色占比、已标注支持行数；同分沿用较早方案。仍须核对真实分页。",
            "options":reports}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan")
    for flag in ("orders","coverage","manual","font-path","cjk-font-path","report"):
        p.add_argument("--"+flag,required=flag not in {"font-path","cjk-font-path"})
    p.add_argument("--manual-audit")
    args = p.parse_args()
    try:
        from runtime_fonts import resolve_fonts
        args.font_path, args.cjk_font_path = (str(x) for x in resolve_fonts(args.font_path, args.cjk_font_path))
        plan = read_json(args.plan)
        check_outputs([args.report], [v for k,v in vars(args).items() if k != "report"], [plan.get("project_root")])
        dest = Path(args.report).resolve()
        sources = {Path(v).resolve() for k,v in vars(args).items() if k != "report" and v}
        if dest in sources or dest.is_relative_to(Path(plan["project_root"]).resolve()):
            raise ValueError("比较报告必须放在冻结目录外，不得覆盖输入")
        report = compare(plan,read_json(args.orders),read_json(args.coverage),args.manual,args.font_path,
                         args.cjk_font_path,args.manual_audit)
        report["inputs"] = {key:digest(value) for key,value in vars(args).items() if value and key != "report"}
        write_json(args.report,report)
        print(args.report)
        return 0 if report["recommended_for_render"] else 2
    except (ValueError,TypeError,KeyError,AttributeError,OSError,ImportError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
