"""逐环节核对选入范围。动作和代码的实际含义仍由审查者判定。"""
from collections import defaultdict
from source_material_core import digest
from line_review import program_indices

LEVELS = {"declaration": 0, "data": 1, "integration": 2, "implementation": 3}
CORE_KINDS = {"calculation", "rule", "domain"}
KINDS = CORE_KINDS | {"business", "integration", "support", "ui", "comment", "unclassified"}


def named(value):
    return isinstance(value, str) and bool(value.strip())


def labels(values):
    return (isinstance(values, list) and bool(values) and all(named(v) for v in values)
            and len(values) == len(set(values)))


def link_tasks(plan, coverage, audit, manual, review_path=None):
    """可单独运行；联办时核对文稿、任务清单与环节，不猜测标题对应关系。"""
    errors, pending = [], []
    linked = (plan.get("coverage_policy", {}).get("joint_review") is True
              or "manual_audit_sha256" in coverage.get("review", {})
              or any("task_ids" in f for f in coverage.get("features", [])))
    if audit is None:
        return (["联办缺少说明书任务审查报告"] if linked else []), [], []
    if audit.get("contract") != "manual-task-review/1" or audit.get("structural_check_passed") is not True or audit.get("issues"):
        errors.append("说明书任务报告不合格或版本不支持")
    if audit.get("scope") != "full":
        errors.append("联办需要说明书全文核对")
    if not manual or audit.get("document_sha256") != digest(manual):
        errors.append("说明书审查报告与最终文稿不一致")
    if review_path and coverage.get("review", {}).get("manual_audit_sha256") != digest(review_path):
        errors.append("功能表未绑定本次任务审查报告")
    for field in ("software_name", "version", "snapshot_id"):
        if audit.get("identity", {}).get(field) != plan.get(field):
            errors.append("说明书与源程序不一致："+field)
    tasks = {}
    for task in audit.get("tasks", []):
        tid = task.get("id")
        if not named(tid) or tid in tasks or not task.get("anchor_found") or task.get("declared_verification") != "verified":
            errors.append("说明书任务编号或状态不合格："+str(tid))
            continue
        tasks[tid] = task
    if not tasks or len(tasks) != audit.get("expected_tasks") or len(tasks) != audit.get("mapped_tasks"):
        errors.append("说明书任务清单不完整")
    links = []
    for f in coverage.get("features", []):
        ids = f.get("task_ids", [f.get("id")])
        if not labels(ids):
            errors.append("无效的task_ids："+str(f.get("id")))
            continue
        for tid in ids:
            task = tasks.get(tid)
            if not task:
                errors.append("代码表出现未知任务："+tid)
                continue
            if f.get("manual_section") != task.get("section"):
                errors.append("任务章节不一致："+tid)
            needed = task.get("required_steps", [])
            if needed and (not labels(needed) or not labels(f.get("required_steps")) or
                           not set(needed).issubset(f["required_steps"])):
                errors.append("代码表缺少说明书必需环节："+tid)
            links.append({"task_id": tid, "feature_id": f["id"], "section": task["section"]})
    for tid in sorted(set(tasks) - {l["task_id"] for l in links}):
        errors.append("说明书任务未进入代码表："+tid)
    return errors, pending, links


def coverage_check(coverage, selected, full, policy, manual=None, physical_lines=None, *, repository_only=False):
    errors, unknown, results = [], [], []
    review = coverage.get("review", {})
    if not (review.get("manual_complete") is True and named(review.get("basis")) and named(review.get("reviewed_at"))):
        unknown.append("说明书逐节完整性尚未人工核实")
    if manual is None:
        unknown.append("未提供实际说明书文件，无法核对功能表所指版本")
    elif review.get("manual_sha256") != digest(manual):
        errors.append("功能表与实际说明书哈希不一致")
    by_file, last = defaultdict(dict), dict(physical_lines or {})
    program = program_indices(full)
    for x in full:
        file, number = x["file"], x["source_line"]
        last[file] = max(last.get(file, 0), number)
        if x["index"] in program:
            by_file[file][number] = x["index"]
    chosen = {x["index"]: x.get("submission_page") for x in selected if x["text"].strip()}
    ids, core, classified = set(), set(), set()
    categories = defaultdict(set)
    features = coverage.get("features", [])
    if not isinstance(features, list) or not features:
        errors.append("功能证据表为空")
        features = []
    for f in features:
        fid, tier = f.get("id"), f.get("tier")
        if not named(fid) or fid in ids:
            errors.append("功能编号缺失或重复")
            continue
        ids.add(fid)
        if tier not in {"core","major","ordinary","detail"} or not named(f.get("manual_section")) or not named(f.get("name")):
            errors.append("功能分类或说明书位置缺失："+fid)
        minimum = f.get("minimum_evidence", "implementation" if tier == "core" else "integration")
        if minimum not in LEVELS or minimum == "declaration" or (tier == "core" and minimum != "implementation"):
            errors.append("最低证据无效或降低特色核心要求："+fid)
            minimum = "implementation"
        required = f.get("required", tier != "detail" or policy.get("minor_details_may_be_omitted") is False)
        if not isinstance(required, bool) or (tier in {"core","major"} and policy.get("all_major_required", True) and not required):
            errors.append("本次要求主要功能涉及，不能自行豁免："+fid)
            required = True
        if not required and tier == "detail" and policy.get("minor_details_may_be_omitted") is False:
            errors.append("本次要求包含交互细节："+fid)
        evidences = f.get("evidence", [])
        explicit = "required_steps" in f
        steps = f.get("required_steps", [f"part-{i+1}" for i in range(len(evidences))])
        if explicit and not labels(steps):
            errors.append("必需环节须为非空且唯一的标识列表："+fid)
            steps = []
        if not explicit and any("step" in ev or "auxiliary" in ev for ev in evidences):
            errors.append("命名环节或辅助证据必须显式声明required_steps："+fid)
        matched, passed, listed, evidence_rows, selected_core, counted = set(), set(), set(), [], set(), set()
        for i, ev in enumerate(evidences):
            step = ev.get("step") if explicit else steps[i]
            aux = ev.get("auxiliary", False)
            if not isinstance(aux, bool) or (not aux and step not in steps) or (aux and step in steps):
                errors.append(f"未定义环节或辅助项占用必需环节：{fid}/{step}")
                continue
            if not aux:
                listed.add(step)
            file = str(ev.get("file","")).replace("\\","/")
            start, end, level = ev.get("start_line"), ev.get("end_line"), ev.get("level")
            kind = ev.get("kind", "unclassified")
            if type(start) is not int or type(end) is not int or not 1 <= start <= end or level not in LEVELS or kind not in KINDS:
                errors.append("证据范围、层级或类型无效："+fid)
                continue
            if end > last.get(file, 0):
                errors.append(f"功能证据范围超出源文件：{fid}：{file}")
                continue
            pool = by_file[file]
            lines = {pool[n] for n in range(start, end+1) if n in pool}
            hits = lines.intersection(chosen)
            matched.update(hits)
            if not lines:
                errors.append("证据范围内无可识别程序行，注释和空行不作为实现："+fid)
            desc = ev.get("semantic_review")
            semantic = (named(desc) and len(desc.strip()) >= 6 and len(set(desc.strip())) >= 3
                        and not any(t in desc.lower() for t in ("待核实", "待填写", "未核实", "placeholder", "todo")))
            if not semantic:
                unknown.append("证据缺少语义核实："+fid)
            complete = bool(lines) and lines == hits
            good = (complete and semantic and not aux and LEVELS[level] >= LEVELS[minimum]
                    and kind != "comment" and (tier != "core" or kind in CORE_KINDS | {"unclassified"}))
            if good:
                passed.add(step)
                if tier == "core":
                    selected_core.update(hits)
                    if kind in CORE_KINDS:
                        counted.update(hits)
            if semantic:
                categories[kind].update(hits)
            evidence_rows.append({"file":file,"start_line":start,"end_line":end,"level":level,"step":step,
                                  "auxiliary":aux,"kind":kind,"qualifies":good,
                                  "submission_pages":sorted({chosen[n] for n in hits if chosen[n] is not None}),
                                  "matched_original_lines":len(hits),"range_original_lines":len(lines),
                                  "status":"full_selected" if complete else "partial" if hits else "not_in_submission",
                                  "semantic_review_supplied":semantic})
        missing = [step for step in steps if step not in passed]
        complete = bool(steps) and not missing
        if explicit and set(steps) - listed:
            errors.append("必需环节无证据："+fid+"："+",".join(sorted(set(steps)-listed)))
        if required and not complete:
            errors.append(f"功能未达到本次最低涉及层级：{fid}："+(",".join(missing) or "无有效证据"))
        if complete and tier == "core":
            core.update(selected_core)
            classified.update(counted)
            if selected_core - counted and not repository_only:
                unknown.append("特色权重含未分类的实现范围："+fid)
        hit_levels = {ev["level"] for ev in evidence_rows if ev["matched_original_lines"]}
        detail = ("not_in_submission" if not matched else "integration_only" if hit_levels == {"integration"} else
                  "data_only" if hit_levels == {"data"} else "complete" if complete else "partial")
        results.append({"id":fid,"name":f.get("name"),"tier":tier,"required":required,"minimum_evidence":minimum,
                        "status":"pass" if complete else "fail" if required else "omitted_detail",
                        "extent":detail, "levels_included":sorted(hit_levels),
                        "missing_steps":missing, "passed_steps":sorted(passed),
                        "unique_matched_original_lines":len(matched),"evidence":evidence_rows})
    # 类别按原行去重；同一行含冲突的核心/非核心标注时不计入审定占比。
    noncore = set().union(*(v for k,v in categories.items() if k not in CORE_KINDS and k != "unclassified"))
    if classified & noncore:
        unknown.append("特色权重存在相互冲突的原行分类")
    classified -= noncore
    total = len(chosen)
    share = len(classified) / total if total else 0
    threshold = None if repository_only else policy.get("core_min_share")
    if threshold is not None:
        if type(threshold) not in (int,float) or not 0 <= threshold <= 1:
            errors.append("core_min_share需为0至1的本次约定值")
        elif share < threshold:
            errors.append("特色原行并集占比未达到本次约定")
    if not repository_only and not named(review.get("weight_basis")):
        unknown.append("特色取舍尚缺少本次权重比较依据")
    weights = {"core_unique_original_lines":len(core),"classified_core_lines":len(classified),
               "submission_nonblank_original_lines":total, "submission_program_lines":len(program.intersection(chosen)),"core_share":share,"requested_minimum":threshold,
               "category_lines":{k:len(v) for k,v in categories.items()},
               "unmapped_lines":total-len(set().union(*categories.values())),
               "notice":"core_unique_original_lines为声明范围；core_share只计完整功能中已分类且无冲突的核心行。分类之间可重叠，不可相加。"}
    return results, weights, errors, unknown


def evidence_brief(report):
    """内部报告的简短摘要。只引用当前核对阶段的内容，完整问题仍留在明细中。"""
    static = report["stage"] == "repository_only"
    features = report["repository_features" if static else "features"]
    checks = report.get("checks", {})
    if not static and checks.get("source_and_continuity") != "pass":
        return "完整源码与材料的对应关系尚未核实，暂不确认功能入选范围。"
    if checks.get("task_alignment") == "fail":
        return "说明书与功能表未能对应，需核对任务、章节和版本。"
    if static and report.get("alignment_errors"):
        return "说明书与功能表未能对应，需核对任务、章节和版本。"
    required = [x for x in features if x.get("required")]
    scope = "源码核对" if static else "提交材料核对"
    if not required:
        return scope + "：没有可统计的必查功能。"
    gaps = [x for x in required if x["status"] != "pass"]
    if gaps:
        first = gaps[0]
        title = first.get("name") or first["id"]
        steps = first.get("missing_steps", [])
        reason = "缺少符合要求的证据"
        if not static and first.get("extent") == "integration_only":
            reason = "只选入了调用代码"
        elif not static and first.get("extent") == "not_in_submission" and first.get("evidence"):
            reason = "登记的代码段未入选"
        if steps and not all(x.startswith("part-") for x in steps):
            reason += "，待核对环节：" + "、".join(steps[:3])
        return f"{scope}：{len(gaps)} 项必查功能证据不足。{title}{reason}。"
    if report["status"] != "pass":
        return scope + "：功能表中的必查项已有对应记录，仍有未通过或未核实的项目。"
    calls = sum(x.get("extent") == "integration_only" for x in required)
    result = f"{scope}：{len(required)} 项必查功能均达到约定的证据要求。"
    return result + (f"其中 {calls} 项只核对到调用代码。" if calls else "")


def review_repository(plan, coverage, manual, audit_path=None):
    """只检查源码全量范围。登记规则、分页及选取权重不属于本阶段。"""
    from source_material_core import read_json, validate_plan
    report, rows = validate_plan(plan, repository_only=True)
    errors = list(report["errors"])
    pending = list(report["unverified"])
    audit = read_json(audit_path) if audit_path else None
    problems, waiting, links = link_tasks(plan,coverage,audit,manual,audit_path)
    alignment_errors = bool(problems)
    errors.extend(problems)
    pending.extend(waiting)
    features, _, problems, waiting = coverage_check(
        coverage,rows,rows,plan.get("coverage_policy",{}),manual,
        {x["file"]:x["physical_lines"] for x in report["source_files"]},repository_only=True)
    errors.extend(problems)
    pending.extend(waiting)
    for feature in features:
        for item in feature["evidence"]:
            item.pop("submission_pages",None)
            item["status"] = "in_repository" if item["status"] == "full_selected" else "missing"
        if feature["extent"] == "not_in_submission":
            feature["extent"] = "no_repository_evidence"
    result = {"stage":"repository_only","status":"fail" if errors else "unverified" if pending else "pass",
            "errors":errors,"unverified":pending,"task_links":links,"repository_features":features,"alignment_errors":alignment_errors,
            "missing_candidates":report["missing_candidates"],"sensitive_locations":report["sensitive_locations"],
            "boundary_sha256":report["boundary_sha256"],"plan_status":"unverified",
            "notice":"仅核对已登记的任务与完整源码范围。未执行软件，未检查交存窗口、排版、权重或登记规则。"}
    result["brief"] = evidence_brief(result)
    return result


def main():
    import argparse
    from pathlib import Path
    from safe_io import check_outputs
    from source_material_core import read_json, write_json, exit_status
    parser = argparse.ArgumentParser(description=review_repository.__doc__)
    parser.add_argument("plan")
    parser.add_argument("--coverage",required=True)
    parser.add_argument("--manual",required=True)
    parser.add_argument("--manual-audit")
    parser.add_argument("--report",required=True)
    args = parser.parse_args()
    try:
        plan = read_json(args.plan)
        check_outputs([args.report], [v for k,v in vars(args).items() if k != "report"], [plan.get("project_root")])
        dest = Path(args.report).resolve()
        inputs = {k:Path(v).resolve() for k,v in vars(args).items() if k!="report" and v}
        if dest in inputs.values() or dest.is_relative_to(Path(plan["project_root"]).resolve()):
            raise ValueError("报告必须位于冻结目录外，不得覆盖输入")
        result = review_repository(plan,read_json(args.coverage),args.manual,args.manual_audit)
        result["inputs"] = {k:digest(v) for k,v in inputs.items()}
        write_json(dest,result)
        print(result["status"],dest)
        return exit_status(result)
    except (OSError,TypeError,AttributeError,KeyError,ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
