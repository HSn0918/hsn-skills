import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/check_java_ddd.py"

class ProjectPolicyTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = self.root / ".bounded-model.yaml"

    def write(self, name, source):
        (self.root / name).write_text(source, encoding="utf-8")

    def run_check(self, *args, status=0, action="check"):
        result = subprocess.run([sys.executable, "-B", str(CLI), action, "--format", "json", *args],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr + result.stdout[:500])
        return json.loads(result.stdout) if result.stdout else {}

    def test_policy_does_not_exempt_database_or_injection(self):
        self.write("A.java", """package pay.domain;
import jakarta.persistence.Entity;
import jakarta.persistence.EntityManager;
import org.springframework.beans.factory.annotation.Autowired;
@Entity class A { @Autowired EntityManager db; }
""")
        self.write(".bounded-model.yaml", "version: 1\narchitecture:\n  persistence: jpa-mapped\n")
        rows = self.run_check("--full", status=1)["findings"]
        self.assertEqual([r["rule"] for r in rows].count("DDD002"), 2)
        self.assertEqual([r["rule"] for r in rows].count("DDD015"), 1)
        raw = self.run_check("--full", "--disable-component", "policy", status=1)
        self.assertEqual(len(raw["findings"]), 5)

    def test_bad_settings(self):
        for content in ("version: 3", "domain:\n  allowJpaMappin: true", "domain:\n  allowJpaMapping: yes",
                        "version: 1\nversion: 1", "rules:\n  DDD001: fail", "rules:\n  DDD777: info"):
            self.write(".bounded-model.yaml", content)
            self.run_check("--full", status=2)

    def test_bootstrap_scope(self):
        self.write(".bounded-model.yaml", "version: 1\narchitecture:\n  bootstrapModule: interfaces\n")
        self.write("pom.xml", """<project><artifactId>a-interfaces</artifactId><dependencies>
         <dependency><artifactId>a-rpc-server</artifactId><scope>runtime</scope></dependency>
         <dependency><artifactId>other-infrastructure</artifactId><scope>runtime</scope></dependency>
         <dependency><artifactId>a-infrastructure</artifactId></dependency>
        </dependencies></project>""")
        rows = self.run_check("--full", status=1)["findings"]
        self.assertEqual([r["line"] for r in rows], [3, 4])

    def test_baseline_tracks_multiplicity_and_owner(self):
        self.write("A.java", "package demo.domain;\nclass A { public void setName(int x){} }")
        self.run_check(action="baseline")
        self.write("A.java", "\npackage demo.domain;\nclass A { public void setName(int x){} }")
        self.assertEqual(self.run_check("--full")["findings"], [])
        self.write("A.java", "package demo.domain;\nclass B { public void setName(int x){} }")
        self.assertEqual(len(self.run_check("--full")["findings"]), 1)
        self.write("A.java", """package demo.domain;
class A { public void setName(int x){} public void setName(String x){} }""")
        self.assertEqual(len(self.run_check("--full")["findings"]), 1)

    def test_grouping_and_severity(self):
        self.write("A.java", """package pay.domain;
import jakarta.persistence.Column;
class A { @Column int first; @Column int second; }""")
        self.write(".bounded-model.yaml", "version: 1\nrules:\n  DDD002: info\n  DDD015: review\n")
        report = self.run_check("--full")
        self.assertEqual(len(report["findings"]), 3)
        self.assertEqual(len(report["groups"]), 1)
        self.assertEqual({row["severity"] for row in report["findings"]}, {"INFO","REVIEW"})

    def test_technical_input(self):
        self.write(".bounded-model.yaml", """version: 1
application:
  commandQuery: business-use-case
  allowSingleTechnicalParameter: true
naming:
  repositoryVariable: descriptive
""")
        self.write("Auth.java", """package pay.application;
class AuthApplicationService {
    void ignore(String s) {}
    public void authenticate(String token) {}
    public void debit(String token) {}
    private CardJpaRepository jpaRepository;
}""")
        actual = self.run_check("--full")["findings"]
        self.assertEqual([(r["rule"],r["line"]) for r in actual], [("DDD011", 5)])
