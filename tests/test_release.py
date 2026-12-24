"""非商业发布版补充回归，仅处理合成数据。"""
import copy
from datetime import date, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT/"skills/software-copyright-manual-z"
SOURCE = ROOT/"skills/software-copyright-source-material-z"
EXAMPLE = ROOT/"examples/demo-project"
sys.path[:0] = [str(p) for p in (SOURCE/"scripts", MANUAL/"scripts", ROOT/"tools", EXAMPLE)]
from build_source_material import generate, paginate
from source_material_core import digest, read_json, write_json, validate_plan, rules_current
from source_review import discover, DEFAULT_EXTENSIONS
from line_review import classify
from coverage_review import coverage_check, review_repository
from verify_source_material import verify, check_pdf
from safe_io import guard
from new_workspace import create, FOLDERS
from hours import local_time, report


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.plan = {
            "schema_version": 2, "software_name": "工时演示", "version":"V1.0",
            "project_root":str(EXAMPLE), "snapshot_id":"test", "deposit_mode":"ordinary",
            "inventory_review":{"complete":True, "basis":"合成示例仅一个源文件", "reviewed_at":date.today().isoformat()},
            "source_inventory":[{"file":"hours.py","classification":"first_party_production",
                "reason":"单文件示例", "sha256":digest(EXAMPLE/"hours.py")}],
            "source_sequence":[{"file":"hours.py"}],
            "rules_review":{"date":date.today().isoformat(),
                "url":"https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html",
                "basis":"测试数据：一般交存第十条"}}
        cls.path = cls.root/"fixture.json"
        write_json(cls.path, cls.plan)
        cls.doc = generate(cls.path, cls.root/"output", None, None)
        cls.evidence = cls.doc.parent/"material-evidence.json"
        cls.manual = ROOT/"examples/manual.pdf"

    def coverage(self):
        return {"features":[{"id":"work","manual_section":"1.2","name":"跨日分段","tier":"core",
            "evidence":[{"file":"hours.py","start_line":17,"end_line":31,"kind":"calculation",
                         "level":"implementation","semantic_review":"按午夜切分区间并返回各段分钟数"}]}],
            "review":{"manual_complete":True, "manual_sha256":digest(self.manual), "basis":"仅核对分段",
                      "reviewed_at":date.today().isoformat(), "weight_basis":"示例只看分段"}}

    def test_review_bad_dates(self):
        for day in ("invalid", "2025-02-30", str(date.today()+timedelta(days=1)), str(date.today()-timedelta(days=31))):
            self.assertFalse(rules_current(dict(self.plan["rules_review"], date=day)))

    def test_official_site_only(self):
        for url in ("https://www.ncac.gov.cn/", "https://ncac.gov.cn.example.org/r", "http://gov.cn/x",
                    "https://gov.cn" + "@invalid.example/x", "https://notgov.cn/x", "https://example.org/"):
            self.assertFalse(rules_current(dict(self.plan["rules_review"], url=url)))

    def test_missing_basis(self):
        self.assertFalse(rules_current(dict(self.plan["rules_review"],basis="待核实")))

    def test_static_review_is_independent(self):
        plan = dict(self.plan, layout={"columns":2}, lines_per_page=13)
        del plan["rules_review"], plan["deposit_mode"]
        review = review_repository(plan, self.coverage(), self.manual)
        self.assertEqual(review["status"], "pass", review)
        self.assertEqual(review["plan_status"], "unverified")
        self.assertEqual(validate_plan(plan)[0]["status"], "fail")

    def test_python_doc_and_inline(self):
        self.assertEqual(classify("a.py", ['"""a','b"""','# c','x=1 # d','']),
                         ["comment","comment","comment","code","blank"])

    def test_multiline_comments(self):
        self.assertEqual(classify("b.js", ["/* start","end */","// x","const t = '//';"]),
                         ["comment","comment","comment","code"])

    def test_comment_cannot_supply_implementation(self):
        rows = [{"index":n,"file":"hours.py","source_line":n,"text":"# 只有注释"} for n in range(1,61)]
        features, weight, errors, _ = coverage_check(self.coverage(),rows,rows,{},self.manual)
        self.assertTrue(errors)
        self.assertEqual(features[0]["status"],"fail")
        self.assertEqual(weight["classified_core_lines"],0)

    def test_unknown_not_used_as_code(self):
        self.assertEqual(classify("x.unknown", ["sample", " "]), ["unknown", "blank"])

    def test_comment_and_wrap_do_not_pad_pages(self):
        rows=[{"index":i,"file":"src.js","text":"a();" if i<49 else "// note","parts":["a","b"]} for i in range(51)]
        with self.assertRaises(ValueError):
            paginate(rows,120)

    def test_placeholder_is_not_review(self):
        coverage=self.coverage()
        coverage["features"][0]["evidence"][0]["semantic_review"]="x"
        self.assertNotEqual(review_repository(self.plan,coverage,self.manual)["status"], "pass")

    def test_private_configuration_is_not_scanned(self):
        folder=self.root/"private"
        folder.mkdir()
        for n in (".env.dev","credentials.json","server.key","ok.py"):
            (folder/n).write_bytes(b"x")
        result=discover(folder, DEFAULT_EXTENSIONS)
        self.assertEqual(result["candidates"],["ok.py"])
        self.assertEqual(len(result["unknown_files"]),3)

    def test_evidence_contains_no_source(self):
        ev=read_json(self.evidence)
        self.assertEqual(ev["schema_version"],3)
        for key in ("full_records","selected_records"):
            self.assertTrue(all({"text","parts","line_kind"}.isdisjoint(row) for row in ev[key]))
        self.assertNotIn("split_days",json.dumps(ev))
        actual=verify(self.path,self.evidence,self.doc)
        self.assertEqual(actual["checks"]["source_and_continuity"],"pass")
        self.assertEqual(actual["status"],"unverified")

    def test_tampering_with_v3(self):
        for i, change in enumerate(({"part_lengths":[99999]},{"source_line":14},{"index":0},
                                     {"line_kind":"code"},{"text":"forged"},{"parts":[""]})):
            ev=read_json(self.evidence)
            ev["full_records"][0].update(change)
            altered=self.root/f"altered{i}.json"
            write_json(altered,ev)
            self.assertEqual(verify(self.path,altered,self.doc)["status"],"fail")

    def test_forged_page_totals(self):
        ev=read_json(self.evidence)
        ev["full_pages"][0]["program_lines"]+=3
        altered=self.root/"counts.json"
        write_json(altered,ev)
        self.assertEqual(verify(self.path,altered,self.doc)["status"],"fail")

    def test_real_rendered_pdf(self):
        rows=(EXAMPLE/"hours.py").read_text(encoding="utf8").splitlines()
        errors=[]
        check_pdf(ROOT/"examples/source.pdf",[rows],{"layout":{"margin_mm":18}},errors)
        self.assertEqual(errors,[])
        check_pdf(self.manual,[rows],{"layout":{"margin_mm":18}},errors)
        self.assertTrue(errors)

    def test_preserve_old_materials(self):
        before=digest(self.doc)
        with self.assertRaises(ValueError):
            generate(self.path,self.doc.parent,None,None)
        self.assertEqual(digest(self.doc),before)

    def test_repo_or_duplicate_paths_blocked(self):
        for outputs in ([ROOT/"private.json"],[self.root/"new",self.root/"new"],[self.path]):
            with self.assertRaises(ValueError):
                guard(outputs,[self.path])

    def test_external_work_directory(self):
        dest=create(self.root/"session", EXAMPLE)
        self.assertEqual(sorted(p.name for p in dest.iterdir()), FOLDERS)
        with self.assertRaises(ValueError):
            create(dest)
        with self.assertRaises(ValueError):
            create(EXAMPLE/"output",EXAMPLE)

    def test_midnight_rounding(self):
        a,b=map(local_time,["2026-04-01 23:59","2026-04-02 00:01"])
        rows=report(a,b)
        self.assertEqual(len(rows),3)
        self.assertEqual(report(a,b,True),["合计  2 分钟  0.03 小时"])
        self.assertEqual(len(report(a,local_time("2026-04-02 00:00"))),2)
        with self.assertRaises(ValueError):
            report(b,a)


if __name__ == "__main__":
    unittest.main()
