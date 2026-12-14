"""Regression tests for actual AST parsing, diagnostics, package mapping and exit codes."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_java_ddd import scan_java


class CheckerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="bounded-model-cli-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def source(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "check_java_ddd.py"), *args],
                              cwd=self.root, capture_output=True, text=True)

    def test_batch(self):
        cases = [
            ("domain", r"r\u0065cord Key(int value) {}", ["DDD001"]),
            ("domain", 'class A { String v = "record Fake("; }', []),
            ("domain", "import static org.springframework.util.Assert.*; class A {}", ["DDD002"]),
            ("domain", "class A { shop.application.Pay service; }", ["DDD002"]),
            ("application", "import shop.rpc.api.Result; class A {}", ["DDD003"]),
            ("application", "import org.springframework.data.domain.Page; class A {}", []),
            ("domain", "import org.example.infrastructure.Db; class A {}", ["DDD004"]),
            ("application", "import user.rpc.api.Result; class A {}", ["DDD004"]),
            ("application", "class A { void handle(){ cart.rpc.client().send(); } }", []),
            ("rpc.server", "import shop.infrastructure.Db; class A {}", ["DDD006"]),
            ("rpc.server", "import shop.rpc.api.Result; class A {}", []),
            ("rpc.client", "import user.rpc.api.Result; class A {}", []),
            ("interfaces", "class AController { PageRepository pageRepository; }", ["DDD009"]),
            ("interfaces", "class AListener { EntityManager database; }", ["DDD010"]),
            ("interfaces", "class AListener { JsonMapper jsonMapper; }", []),
            ("domain", "import jakarta.persistence.Id; class A { @Id String id; }", ["DDD002","DDD015"]),
            ("domain", "import example.Id; class A { @Id String id; }", []),
        ]
        expected = {}
        for index, (pkg, text, rules) in enumerate(cases):
            path = self.source(f"Sample{index}.java", f"\ufeffpackage shop.{pkg};\n{text}")
            expected[path] = rules
        for path, findings in scan_java(list(expected)).items():
            with self.subTest(path=path.name):
                self.assertCountEqual([(line, key) for line, key, _ in findings],
                                      [(2, rule) for rule in expected[path]])

    def test_package_configuration_and_deduplication(self):
        path = self.source("Rule.java", """package app.core;
import company.shared.domain.Base;
import vendor.v1.Response;
import app.storage.Dao;
class Rule {}""")
        result = self.cli("--domain-package", "app.core", "--layer-package", "infrastructure=app.storage",
                          "--protocol-package", "vendor.v1", "--shared-package", "company.shared", path, path)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout.count("DDD002: ERROR"), 2, result.stdout)
        self.assertNotIn("DDD004", result.stdout)

    def test_warning_and_strict(self):
        path = self.source("Service.java", "package a.domain; class A { public void setA(int a) {} }")
        result = self.cli(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DDD007: WARNING", result.stdout)
        self.assertEqual(self.cli("--strict", path).returncode, 1)
        result = self.cli("--disable-rule", "DDD007", "--strict", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_invalid_input(self):
        self.assertEqual(self.cli("--domain-package", "abc.", "Not.java").returncode, 2)
        self.assertEqual(self.cli("file.txt").returncode, 2)
        self.assertEqual(self.cli(self.source("pom.xml", "<project>")).returncode, 2)
        result = self.cli(self.source("Broken.java", "class Broken {"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Broken.java", result.stderr)
