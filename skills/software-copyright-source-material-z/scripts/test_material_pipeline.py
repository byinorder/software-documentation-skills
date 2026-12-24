#!/usr/bin/env python3
"""材料不变量回归，临时合成源码仅作测试，不作为登记源码。"""
from __future__ import annotations
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from source_material_core import digest, read_json, write_json, validate_plan, ordinary_window
from build_source_material import generate, paginate, lossless_parts
from verify_source_material import verify, coverage_check
from compare_plans import compare
from coverage_review import link_tasks, review_repository, evidence_brief
from source_review import python_structure, call_candidates, sensitive

from datetime import date
from runtime_fonts import resolve_fonts

LATIN_FONT = CJK_FONT = None


class MaterialPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="copyright-material-tests-")
        cls.root = Path(cls.temp.name)
        cls.source = cls.root / "source"
        cls.source.mkdir()
        # 不同语言、空行、中文和宽行用于验证来源与排版，不代表业务软件。
        (cls.source / "cli.py").write_text("\n".join(f'value_{i} = {i}  # 样例校验' for i in range(180)) + "\n", encoding="utf-8")
        (cls.source / "rules.js").write_text("\n".join(f'const sample{i} = {i};' for i in range(183)) + "\n", encoding="utf-8")
        (cls.source / "vendor.js").write_text("// synthetic third-party fixture\n", encoding="utf-8")
        cls.manual = cls.root / "manual.md"
        cls.manual.write_text("测试说明书：入口和规则，分页属于可省略细节。", encoding="utf-8")
        cls.plan = {"schema_version": 2, "software_name": "材料管线测试软件", "version": "V1.0",
                    "snapshot_id": "test-only", "project_root": str(cls.source), "deposit_mode": "ordinary",
                    "blank_line_policy": "omit", "blank_line_reason": "仅省略纯空行",
                    "source_inventory": [{"file": name, "classification": kind, "encoding": "utf-8", "sha256": digest(cls.source / name), "reason": "独立测试夹具分类"}
                                         for name, kind in (("cli.py", "first_party_production"), ("rules.js", "first_party_production"), ("vendor.js", "third_party"))],
                    "inventory_review": {"complete": True, "basis": "测试夹具全目录", "reviewed_at": "2026-10-12"},
                    "rules_review": {"date": date.today().isoformat(), "url": "https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html", "basis": "测试夹具：第十条一般交存"},
                    "source_sequence": [{"file": "cli.py"}, {"file": "rules.js"}],
                    "layout": {"columns": 1}, "coverage_policy": {"all_major_required": True, "core_min_share": None}}
        cls.plan_path = cls.root / "plan.json"
        write_json(cls.plan_path, cls.plan)
        global LATIN_FONT, CJK_FONT
        LATIN_FONT, CJK_FONT = resolve_fonts(LATIN_FONT, CJK_FONT)
        if not LATIN_FONT.is_file() or not CJK_FONT.is_file():
            raise RuntimeError("完整回归需要真实字体；用--font-path和--cjk-font-path指定，不把未测试标成通过")
        cls.doc = generate(cls.plan_path, cls.root / "output", LATIN_FONT, CJK_FONT, True)
        cls.evidence_path = cls.root / "output/material-evidence.json"
        from verify_source_material import restore
        cls.evidence = read_json(cls.evidence_path)
        restore(cls.evidence, validate_plan(cls.plan)[1])
        # 在旧版明文证据上保留所有篡改测试；新版无正文证据另测。
        cls.evidence["schema_version"] = 2

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def plan_with(self, data):
        return validate_plan(data)[0]

    def artifact_with(self, evidence=None, plan=None, doc=None):
        evidence_path = self.root / "case-evidence.json"
        plan_path = self.root / "case-plan.json"
        write_json(plan_path, plan or self.plan)
        evidence = copy.deepcopy(evidence or self.evidence)
        evidence["plan_sha256"] = digest(plan_path)
        write_json(evidence_path, evidence)
        return verify(plan_path, evidence_path, doc or self.doc)

    def test_valid_full_file_plan(self):
        self.assertEqual(self.plan_with(self.plan)["status"], "pass")

    def test_legacy_is_not_final_pass(self):
        plan = copy.deepcopy(self.plan)
        del plan["schema_version"]
        self.assertEqual(self.plan_with(plan)["status"], "unverified")

    def test_fragment_gap_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan["source_sequence"] = [{"file": "cli.py", "start_line": 1, "end_line": 50}, {"file": "cli.py", "start_line": 100, "end_line": 180}]
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_reverse_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan["source_sequence"] = [{"file": "cli.py", "start_line": 91, "end_line": 180}, {"file": "cli.py", "start_line": 1, "end_line": 90}]
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_business_file_omitted_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan["source_sequence"].pop()
        self.assertTrue(any("遗漏" in x for x in self.plan_with(plan)["errors"]))

    def test_source_changed_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan["source_inventory"][0]["sha256"] = "0" * 64
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_third_party_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan["source_sequence"].append({"file": "vendor.js"})
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_escape_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan["source_sequence"].append({"file": "../manual.md"})
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_wrong_encoding_not_silently_replaced(self):
        path = self.source / "encoding-fixture.py"
        path.write_bytes("说明".encode("gbk"))
        plan = copy.deepcopy(self.plan)
        plan["source_inventory"].append({"file": path.name, "classification": "first_party_production", "encoding": "utf-8", "sha256": digest(path), "reason": "编码测试"})
        plan["source_sequence"].append({"file": path.name})
        self.assertEqual(self.plan_with(plan)["status"], "fail")
        plan["source_inventory"][-1]["encoding"] = "gbk"
        self.assertEqual(self.plan_with(plan)["status"], "pass")

    def test_unknown_inventory_not_pass(self):
        plan = copy.deepcopy(self.plan)
        plan["inventory_review"] = {}
        self.assertEqual(self.plan_with(plan)["status"], "unverified")

    def test_exception_not_silently_used(self):
        plan = copy.deepcopy(self.plan)
        plan["deposit_mode"] = "exceptional"
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_columns_rejected_in_plan(self):
        plan = copy.deepcopy(self.plan)
        plan["layout"]["columns"] = 2
        self.assertEqual(self.plan_with(plan)["status"], "fail")

    def test_lossless_wrap(self):
        line = '  value = "温控数据" + "' + "x" * 400 + '"'
        parts = lossless_parts(line, len, 45)
        self.assertEqual("".join(parts), line)
        self.assertGreater(len(parts), 1)

    def test_last_page_balanced_without_padding(self):
        records = [{"index": i + 1, "text": "code", "parts": ["code"]} for i in range(101)]
        pages = paginate(records, 70)
        self.assertEqual([x["nonblank_original_lines"] for x in pages], [51, 50])
        self.assertEqual(sum(len(x["record_indices"]) for x in pages), 101)

    def test_short_program_does_not_get_fabricated(self):
        with self.assertRaises(ValueError):
            paginate([{"index": i + 1, "text": "code", "parts": ["code"]} for i in range(49)], 70)

    def test_output_cannot_pollute_frozen_source(self):
        with self.assertRaisesRegex(ValueError, "污染"):
            generate(self.plan_path, self.source / "generated", "unused", "unused")

    def test_window_59_60_61(self):
        self.assertEqual(ordinary_window(59), list(range(1, 60)))
        self.assertEqual(ordinary_window(60), list(range(1, 61)))
        self.assertEqual(ordinary_window(61), list(range(1, 31)) + list(range(32, 62)))

    def test_generated_artifact_without_pdf_is_unverified(self):
        report = self.artifact_with()
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["status"], "unverified")

    def test_truncated_full_sequence_rejected(self):
        data = copy.deepcopy(self.evidence)
        data["full_records"].pop(100)
        self.assertTrue(any("完整打印记录" in x for x in self.artifact_with(data)["errors"]))

    def test_repeated_record_rejected(self):
        data = copy.deepcopy(self.evidence)
        data["full_records"].insert(10, data["full_records"][9])
        self.assertEqual(self.artifact_with(data)["status"], "fail")

    def test_invalid_wrap_rejected(self):
        data = copy.deepcopy(self.evidence)
        data["full_records"][0]["parts"] = ["changed"]
        self.assertTrue(any("无损" in x for x in self.artifact_with(data)["errors"]))

    def test_wrong_selected_window_rejected(self):
        data = copy.deepcopy(self.evidence)
        data["submission_sequence_pages"] = data["submission_sequence_pages"][:-1]
        self.assertTrue(any("窗口" in x for x in self.artifact_with(data)["errors"]))

    def test_dropped_selected_record_rejected(self):
        data = copy.deepcopy(self.evidence)
        data["selected_records"].pop(1)
        self.assertTrue(any("提交记录" in x for x in self.artifact_with(data)["errors"]))

    def coverage(self, tier="core", level="implementation", start=1, end=5):
        return {"features": [{"id": "F001", "name": "规则", "manual_section": "1", "tier": tier,
                             "required": True, "minimum_evidence": "implementation" if tier == "core" else "integration",
                             "evidence": [{"file": "cli.py", "start_line": start, "end_line": end,
                                           "level": level, "semantic_review": "仅测试证据结构"}]}],
                "review": {"manual_complete": True, "basis": "测试说明书", "reviewed_at": "2026-10-12",
                           "manual_sha256": digest(self.manual), "weight_basis": "测试范围计数"}}

    def check_coverage(self, data):
        return coverage_check(data, self.evidence["selected_records"], self.evidence["full_records"], {}, self.manual)

    def test_call_does_not_prove_core(self):
        self.assertTrue(self.check_coverage(self.coverage(level="integration"))[2])

    def paired(self):
        data = self.coverage()
        feature = data["features"][0]
        feature["required_steps"] = ["split", "sum"]
        first = feature["evidence"][0]
        first.update(step="split", kind="rule")
        feature["evidence"].append(dict(first, step="sum", kind="calculation",start_line=12,end_line=20))
        return data

    def test_required_steps_cannot_hide_behind_one_hit(self):
        data = self.paired()
        result, weight, errors, _ = coverage_check(data, self.evidence["selected_records"][:15],
                                                self.evidence["full_records"], {}, self.manual)
        self.assertTrue(errors)
        self.assertEqual(result[0]["missing_steps"], ["sum"])
        self.assertEqual(result[0]["extent"],"partial")
        self.assertEqual(weight["classified_core_lines"],0)
        data["features"][0]["evidence"].pop()
        self.assertTrue(self.check_coverage(data)[2])

    def test_legacy_multirange_requires_all(self):
        data = self.paired()
        del data["features"][0]["required_steps"]
        for ev in data["features"][0]["evidence"]:
            del ev["step"]
        result = coverage_check(data,self.evidence["selected_records"][:5],self.evidence["full_records"],{},self.manual)
        self.assertTrue(result[2])

    def test_substitute_and_auxiliary_ranges(self):
        data = self.paired()
        evs = data["features"][0]["evidence"]
        evs.append(dict(evs[1],start_line=6,end_line=8))
        evs.append(dict(evs[1],step="log",auxiliary=True,kind="support",start_line=9,end_line=11))
        features, w, errors, pending = coverage_check(data,self.evidence["selected_records"][:11],
                                             self.evidence["full_records"],{},self.manual)
        self.assertEqual((errors,pending),([],[]))
        self.assertEqual(features[0]["extent"],"complete")
        self.assertEqual(w["classified_core_lines"],8)
        self.assertAlmostEqual(w["core_share"],8/11)

    def test_legacy_unclassified_cannot_pass_share_threshold(self):
        _, w, errors, pending = coverage_check(self.coverage(),self.evidence["selected_records"],
                                               self.evidence["full_records"],{"core_min_share":0.001},self.manual)
        self.assertTrue(errors and pending)
        self.assertEqual(w["core_share"],0)

    def test_conflicting_classifications_do_not_inflate_share(self):
        data = self.paired()
        evs = data["features"][0]["evidence"]
        evs.append(dict(evs[0],step="support",kind="support",auxiliary=True))
        _, w, _, pending = self.check_coverage(data)
        self.assertTrue(pending)
        self.assertEqual(w["classified_core_lines"],9)

    def test_new_production_file_absent_from_manifest(self):
        with tempfile.TemporaryDirectory(dir=self.source,prefix="check-") as tmp:
            path = Path(tmp)/"runtime"/"reports"/"engine.py"
            path.parent.mkdir(parents=True)
            path.write_text("pass",encoding="utf-8")
            result = self.plan_with(self.plan)
            self.assertEqual(result["status"],"fail")
            self.assertTrue(result["missing_candidates"][0].endswith("engine.py"))

    def test_boundary_digest_changes_with_unknown_files(self):
        with tempfile.TemporaryDirectory(dir=self.source) as tmp:
            path = Path(tmp)/"rules.special"
            path.write_text("custom",encoding="utf-8")
            data = copy.deepcopy(self.plan)
            first = self.plan_with(data)
            self.assertEqual(first["status"],"unverified")
            data["inventory_review"].update(boundary_sha256=first["boundary_sha256"],boundary_basis="合成资源")
            self.assertEqual(self.plan_with(data)["status"],"pass")
            (Path(tmp)/"addon.special").write_text("new",encoding="utf-8")
            self.assertEqual(self.plan_with(data)["status"],"unverified")

    def test_secret_review_bound_to_snapshot_and_redacted(self):
        with tempfile.TemporaryDirectory(dir=self.source) as tmp:
            path = Path(tmp)/"example.py"
            value = "synthetic-value-for-test-only"
            path.write_text('password = "'+value+'"',encoding="utf-8")
            name = path.relative_to(self.source).as_posix()
            data = copy.deepcopy(self.plan)
            data["source_inventory"].append(dict(data["source_inventory"][0],file=name,sha256=digest(path)))
            data["source_sequence"].append({"file":name})
            report = self.plan_with(data)
            self.assertEqual(report["status"],"unverified")
            self.assertNotIn(value,json.dumps(report))
            risk = report["sensitive_locations"][0]
            data["sensitive_review"] = [dict(risk,result="false_positive",basis="隔离测试",reviewed_at="2026-12-24",sha256="x")]
            self.assertEqual(self.plan_with(data)["status"],"unverified")
            data["sensitive_review"][0]["sha256"]=digest(path)
            self.assertEqual(self.plan_with(data)["status"],"pass")
        self.assertFalse(list(sensitive("x.py",["password = os.getenv('DB_PASSWORD')","url='http://127.0.0.1'"])))

    def test_python_call_locations_without_execution(self):
        record = {"file":"bill.py","structure":python_structure("def charge(x):\n if x<0: return 0\n return hours(x)\n")}
        other = {"file":"calc.py","structure":python_structure("def hours(x): return x/60")}
        call_candidates([record,other])
        self.assertEqual(record["structure"]["possible_targets"]["hours"][0]["file"],"calc.py")
        self.assertEqual(record["structure"]["functions"][0]["literal_returns"],1)
        self.assertEqual(python_structure("def broken(")["status"],"parse_error")

    def test_joint_review_coverage_and_identity(self):
        data = self.paired()
        f = data["features"][0]
        f["task_ids"] = ["settle"]
        audit = {"contract":"manual-task-review/1","scope":"full","identity":self.plan,
                 "structural_check_passed":True,"expected_tasks":1,"mapped_tasks":1,"document_sha256":digest(self.manual),
                 "tasks":[{"id":"settle","anchor_found":True,"declared_verification":"verified","section":"1",
                           "required_steps":["split","sum"]}]}
        self.assertEqual(link_tasks(self.plan,data,audit,self.manual)[0],[])
        self.assertTrue(link_tasks(self.plan,data,None,self.manual)[0])
        for case in (dict(audit,scope="local"),dict(audit,identity=dict(self.plan,snapshot_id="other")),
                     dict(audit,document_sha256="bad"),dict(audit,structural_check_passed=False)):
            self.assertTrue(link_tasks(self.plan,data,case,self.manual)[0])
        f["required_steps"] = ["split"]
        self.assertTrue(link_tasks(self.plan,data,audit,self.manual)[0])
        f["task_ids"] = ["wrong"]
        self.assertGreaterEqual(len(link_tasks(self.plan,data,audit,self.manual)[0]),2)

    def test_static_report_does_not_claim_submission(self):
        plan = copy.deepcopy(self.plan)
        del plan["rules_review"]
        data = self.paired()
        report = review_repository(plan,data,self.manual)
        self.assertEqual((report["stage"],report["status"],report["plan_status"]),
                         ("repository_only","pass","unverified"))
        self.assertNotIn("submission_pages",json.dumps(report))
        self.assertNotIn("core_share",report)
        self.assertNotIn("提交",report["brief"])
        self.assertNotIn("入选",report["brief"])
        data["features"][0]["evidence"].pop()
        self.assertEqual(review_repository(plan,data,self.manual)["status"],"fail")

    def test_brief_distinguishes_partial_from_absent(self):
        rows = self.evidence["full_records"]
        features = coverage_check(self.paired(),self.evidence["selected_records"][:7],rows,{},self.manual)[0]
        report = {"stage":"final_artifact","checks":{"source_and_continuity":"pass"},
                  "features":features,"status":"fail"}
        self.assertIn("sum",evidence_brief(report))
        self.assertNotIn("没有实现",evidence_brief(report))
        report["checks"]["source_and_continuity"]="unverified"
        self.assertNotIn("sum",evidence_brief(report))

    def test_brief_distinguishes_calls_from_calculation(self):
        data = self.coverage(tier="ordinary",level="integration")
        summary = review_repository(self.plan,data,self.manual)["brief"]
        self.assertIn("调用代码",summary)
        self.assertNotIn("实现完整",summary)
        self.assertNotIn("运行通过",summary)

    def test_compare_whole_files_across_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = copy.deepcopy(self.plan)
            data.update(project_root=tmp,source_inventory=[],source_sequence=[])
            for name, n in [("a.py",2450),("cli.py",70),("b.py",2450)]:
                file = Path(tmp)/name
                file.write_text("x=1\n"*n,encoding="utf-8")
                data["source_inventory"].append(dict(self.plan["source_inventory"][0],file=name,sha256=digest(file)))
                data["source_sequence"].append({"file":name})
            order = {"name":"业务入口","basis":"入口在前","files":["cli.py","a.py","b.py"]}
            report = compare(data,[order],self.paired(),self.manual,LATIN_FONT,CJK_FONT)
            self.assertEqual(report["recommended_for_render"],"业务入口")
            self.assertEqual(report["options"][0]["features"][0]["extent"],"not_in_submission")
            self.assertTrue(report["options"][0]["designed_pages"]>60)
            order["files"].pop()
            with self.assertRaises(ValueError):
                compare(data,[order],self.paired(),self.manual,LATIN_FONT,CJK_FONT)

    def test_name_does_not_prove_major(self):
        self.assertTrue(self.check_coverage(self.coverage(tier="major", level="declaration"))[2])

    def test_ordinary_integration_allowed(self):
        result = self.check_coverage(self.coverage(tier="ordinary", level="integration"))
        self.assertEqual(result[2], [])
        self.assertEqual(result[0][0]["extent"],"integration_only")

    def test_semantic_unknown_not_pass(self):
        data = self.coverage()
        data["features"][0]["evidence"][0].pop("semantic_review")
        self.assertTrue(self.check_coverage(data)[3])

    def test_unique_core_union(self):
        data = self.coverage()
        other = copy.deepcopy(data["features"][0])
        other["id"] = "F002"
        data["features"].append(other)
        self.assertEqual(self.check_coverage(data)[1]["core_unique_original_lines"], 5)

    def test_wrong_manual_snapshot(self):
        data = self.coverage()
        data["review"]["manual_sha256"] = "0" * 64
        self.assertTrue(any("说明书哈希" in x for x in self.check_coverage(data)[2]))

    def test_evidence_range_cannot_extend_beyond_source(self):
        data = self.coverage(end=99999)
        self.assertTrue(any("超出" in x for x in self.check_coverage(data)[2]))

    def test_major_cannot_be_silently_waived(self):
        data = self.coverage(tier="major")
        data["features"][0]["required"] = False
        self.assertTrue(any("不能自行豁免" in x for x in self.check_coverage(data)[2]))

    def test_visual_wrap_does_not_pad_original_line_count(self):
        data = copy.deepcopy(self.evidence)
        first = data["full_pages"][0]
        cut = first["record_indices"][30:]
        first["record_indices"] = first["record_indices"][:30]
        data["full_pages"][1]["record_indices"] = cut + data["full_pages"][1]["record_indices"]
        self.assertTrue(any("不足五十" in x for x in self.artifact_with(data)["errors"]))

    def test_actual_docx_columns_detected(self):
        path = self.root / "columns.docx"
        with zipfile.ZipFile(self.doc) as archive, zipfile.ZipFile(path, "w") as changed:
            for entry in archive.infolist():
                content = archive.read(entry.filename)
                if entry.filename == "word/document.xml":
                    content = content.replace(b'w:num="1"', b'w:num="2"')
                changed.writestr(entry, content)
        report = self.artifact_with(doc=path)
        self.assertTrue(any("分栏" in x for x in report["errors"]))


if __name__ == "__main__":
    import argparse
    import sys
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--font-path")
    parser.add_argument("--cjk-font-path")
    args, remaining = parser.parse_known_args()
    if args.font_path:
        LATIN_FONT = Path(args.font_path)
    if args.cjk_font_path:
        CJK_FONT = Path(args.cjk_font_path)
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
