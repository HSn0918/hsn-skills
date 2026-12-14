"""Verify the overview command against small Java and Maven projects."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/bounded-model"


class OverviewTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="bounded-overview-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def put(self, path, contents):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(contents, encoding="utf-8")

    def run_cli(self, *options, code=0, action="overview"):
        result = subprocess.run([sys.executable, "-B", str(CLI), action, "--root", str(self.root),
                                 *options], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout[:400])
        return result.stdout

    def test_report_and_project_policy(self):
        self.put("pom.xml", "<project><artifactId>shop</artifactId></project>")
        self.put("core/pom.xml", "<project><artifactId>shop-domain</artifactId></project>")
        self.put("store/pom.xml", "<project><artifactId>shop-infrastructure</artifactId></project>")
        self.put("api/pom.xml", """<project><artifactId>shop-interfaces</artifactId>
<dependencies><dependency><artifactId>shop-infrastructure</artifactId><scope>runtime</scope></dependency>
<dependency><artifactId>shop-domain</artifactId></dependency></dependencies></project>""")
        self.put(".bounded-model.yaml", """version: 1
architecture:
  bootstrapModule: interfaces
checks:
  mode: incremental
""")
        self.put(".bounded-model-baseline.json", "bad data")
        self.put("src/test/java/Ignore.java", "class Bad {")
        (self.root / ".git").mkdir()
        before = set(self.root.rglob("*"))
        text = self.run_cli(code=1)
        self.assertIn("shop-infrastructure [runtime]", text)
        self.assertIn("shop-domain [compile, 违规]", text)
        self.assertIn("DDD005", text)
        self.assertIn("WARNING 0", text)
        self.assertIn("未运行 Java 类型解析", self.run_cli("--deep", code=1))
        self.assertEqual(set(self.root.rglob("*")), before)
        result = json.loads(self.run_cli("--format", "json", "--graph", "review.html", code=1))
        self.assertEqual(result["scope"], "full")
        self.assertEqual(result["baselineMatched"], 0)
        self.assertEqual(result["overview"]["pomFiles"], 4)
        self.assertEqual(result["overview"]["javaFiles"], 0)
        self.assertEqual(result["overview"]["entryModules"], ["shop-interfaces"])
        self.assertEqual(result["overview"]["ruleCounts"], {"DDD005": 1})
        self.assertEqual(result["overview"]["violatingDependencies"], 1)
        graph = (self.root / "review.html").read_text(encoding="utf-8")
        payload = graph.split('id="report" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(result, json.loads(payload))
        self.run_cli("--full", code=2, action="check")

    def test_deep_calls_and_gaps(self):
        self.put("A.java", "class A { void main(){ run(); } void run() {} }")
        report = json.loads(self.run_cli("--deep", "--format", "json"))
        self.assertEqual(report["overview"]["javaFiles"], 1)
        self.assertEqual(report["overview"]["callSites"], 1)
        self.assertFalse(report["partial"])
        self.put("A.java", "class A { Missing missing; }")
        report = json.loads(self.run_cli("--deep", "--format", "json", code=2))
        self.assertTrue(report["partial"])
        self.assertGreater(report["unresolved"], 0)
        self.assertIn("解析不完整", self.run_cli("--deep", "--allow-partial"))

    def test_empty_or_partial_scope(self):
        self.run_cli(code=2)
        self.put("A.java", "class A {}")
        for option in ("--changed", "--staged", "A.java"):
            with self.subTest(option=option):
                self.run_cli(option, code=2)
        self.put("another/.git", "gitdir: ../.git")
        self.put("another/pom.xml", "<project/>")
        self.run_cli(code=2)

    def test_baseline_independence(self):
        self.put("A.java", "package shop.domain; record A(int n) {}")
        self.run_cli(action="baseline")
        baseline = self.root / ".bounded-model-baseline.json"
        original = baseline.read_bytes()
        check = json.loads(self.run_cli("--full", "--format", "json", action="check"))
        self.assertEqual(check["baselineMatched"], 1)
        self.assertNotIn("overview", check)
        overview = json.loads(self.run_cli("--format", "json", code=1))
        self.assertEqual(overview["overview"]["ruleCounts"], {"DDD001": 1})
        self.assertEqual(overview["baselineMatched"], 0)
        self.assertEqual(baseline.read_bytes(), original)
