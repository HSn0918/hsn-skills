"""Exercise project generation and its handoff to the checker via the CLI."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET


CLI = Path(__file__).resolve().parents[1] / "scripts/bounded-model"


class ScaffoldTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="bounded-scaffold-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = self.root / "catalog"

    def cli(self, *args, success=True):
        run = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                             capture_output=True, text=True, timeout=30)
        if success:
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout[:400])
        else:
            self.assertNotEqual(run.returncode, 0, run.stdout[:400])
            self.assertNotIn("Traceback", run.stderr)
        return run.stdout

    def test_default_project_and_handoff(self):
        graph = self.root / "report.html"
        self.cli("init", "catalog", "--graph", str(graph))
        self.assertEqual(len(list(self.project.rglob("pom.xml"))), 9)
        self.assertEqual(len(list(self.project.rglob(".gitkeep"))), 32)
        self.assertTrue((self.project / "README.md").is_file())
        self.assertTrue((self.project / ".bounded-model.yaml").is_file())
        self.assertTrue((self.project / "catalog-domain/src/main/java/com/semanta/cloud/catalog/domain/entity/.gitkeep").is_file())
        self.assertTrue((self.project / "catalog-rpc/catalog-rpc-api/src/main/proto/.gitkeep").is_file())
        pom = ET.parse(self.project / "pom.xml")
        self.assertEqual(pom.findtext("{*}groupId"), "com.semanta.cloud")
        self.assertEqual(pom.findtext("{*}version"), "1.0.0")
        self.assertEqual(pom.findtext("{*}properties/{*}maven.compiler.release"), "21")
        entry = ET.parse(self.project / "catalog-interfaces/pom.xml")
        dependencies = {d.findtext("{*}artifactId"): d.findtext("{*}scope", "compile")
                        for d in entry.findall("{*}dependencies/{*}dependency")}
        self.assertEqual(dependencies, {"catalog-application": "compile",
                                        "catalog-infrastructure": "runtime",
                                        "catalog-rpc-server": "runtime"})
        self.assertIn("catalog-rpc-api", graph.read_text(encoding="utf-8"))
        full = json.loads(self.cli("check", "--root", "catalog", "--full", "--format", "json"))
        overview = json.loads(self.cli("overview", "--root", "catalog", "--format", "json"))
        self.assertEqual((full["scanned"], full["findings"]), (9, []))
        self.assertEqual((len(full["modules"]), len(full["dependencies"])), (7, 8))
        self.assertEqual(overview["dependencies"], full["dependencies"])
        self.assertEqual(overview["modules"], full["modules"])

    def test_custom_coordinates_and_parent(self):
        parent = "space 目录"
        self.cli("init", "order2", parent, "--group-id", "org.example.sales",
                 "--project-version", "2.1.0-SNAPSHOT")
        project = self.root / parent / "order2"
        self.assertTrue((project / "order2-domain/src/test/java/org/example/sales/order2/domain/.gitkeep").is_file())
        for file in project.rglob("pom.xml"):
            pom = ET.parse(file)
            coordinates = pom.getroot() if file.parent == project else pom.find("{*}parent")
            self.assertEqual(coordinates.findtext("{*}groupId"), "org.example.sales", file)
            self.assertEqual(coordinates.findtext("{*}version"), "2.1.0-SNAPSHOT", file)
        api = project / "order2-rpc/order2-rpc-api/pom.xml"
        self.assertIn("${os.detected.classifier}", api.read_text(encoding="utf-8"))

    def test_rerun_preserves_custom_files_and_fills_gaps(self):
        self.cli("ddd", "build", "catalog", ".")
        readme = self.project / "README.md"
        readme.write_text("custom", encoding="utf-8")
        pom = self.project / "pom.xml"
        pom.write_bytes(pom.read_bytes() + b"\n<!-- custom -->\n")
        original = pom.read_bytes()
        missing = self.project / "catalog-application/pom.xml"
        missing.unlink()
        marker = self.project / "catalog-domain/src/main/java/com/semanta/cloud/catalog/domain/entity/.gitkeep"
        marker.unlink()
        source = marker.with_name("Order.java")
        source.write_text("class Order {}", encoding="utf-8")
        self.cli("init", "catalog")
        self.assertTrue(missing.is_file())
        self.assertFalse(marker.exists())
        self.assertEqual(source.read_text(encoding="utf-8"), "class Order {}")
        self.assertEqual(readme.read_text(encoding="utf-8"), "custom")
        self.assertEqual(pom.read_bytes(), original)

    def test_dry_run_and_invalid_inputs_do_not_write(self):
        self.cli("init", "catalog", "future", "--dry-run")
        for name in ("9store", "BadName", "foo-bar", "class", "true", "null", "../escape"):
            with self.subTest(name=name):
                self.cli("init", name, "future", success=False)
        self.cli("init", "catalog", "future", "--group-id", "../escape", success=False)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_conflicts_fail_before_any_project_files_are_added(self):
        rpc = self.project / "catalog-rpc"
        rpc.mkdir(parents=True)
        conflict = rpc / "catalog-rpc-server"
        conflict.write_text("keep", encoding="utf-8")
        self.cli("init", "catalog", success=False)
        self.assertEqual(set(self.project.rglob("*")), {rpc, conflict})
        self.assertEqual(conflict.read_text(encoding="utf-8"), "keep")

    def test_workflow_and_mistyped_actions_do_not_generate_projects(self):
        guide = self.cli("workflow")
        for command in ("init", "overview", "check --changed"):
            self.assertIn(f"bounded-model {command}", guide)
        self.cli("ddd", "verify", "catalog", success=False)
        self.cli("init", "catalog", "--offline", success=False)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_foreign_project_and_report_are_not_touched(self):
        graph = self.root / "report.html"
        graph.write_text("unrelated", encoding="utf-8")
        self.cli("init", "catalog", "--graph", str(graph), success=False)
        self.assertFalse(self.project.exists())
        self.assertEqual(graph.read_text(), "unrelated")
        self.project.mkdir()
        pom = self.project / "pom.xml"
        for data in ("<project/>", "<project><artifactId>catalog</artifactId></project>", "bad"):
            pom.write_text(data, encoding="utf-8")
            self.cli("init", "catalog", success=False)
            self.assertEqual(list(self.project.iterdir()), [pom])
            self.assertEqual(pom.read_text(), data)

    def test_platform_policy_and_coordinates_survive_rerun(self):
        skill = self.root / ".agents/skills/bounded-model/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.touch()
        (self.root / ".bounded-model.yaml").write_text(
            "version: 1\narchitecture:\n  bootstrapModule: interfaces\n", encoding="utf-8")
        self.cli("init", "catalog", "--group-id", "org.acme", "--project-version", "2.0.0")
        self.assertFalse((self.project / ".bounded-model.yaml").exists())
        missing = self.project / "catalog-domain/pom.xml"
        missing.unlink()
        self.cli("init", "catalog", "--group-id", "org.other", success=False)
        self.assertFalse(missing.exists())
        self.cli("init", "catalog", "--graph")
        self.assertIn("<groupId>org.acme</groupId>", missing.read_text())
        self.assertIn("<version>2.0.0</version>", missing.read_text())
        self.assertTrue((self.project / "target/architecture.html").is_file())

    def test_linked_report_directory_is_not_followed(self):
        self.project.mkdir()
        other = self.root / "other"
        other.mkdir()
        link = self.project / "target"
        link.symlink_to(other, target_is_directory=True)
        self.cli("init", "catalog", "--graph", success=False)
        self.assertEqual(list(self.project.iterdir()), [link])
        self.assertEqual(list(other.iterdir()), [])

    def test_nested_symlink_is_not_followed(self):
        self.project.mkdir()
        other = self.root / "other"
        other.mkdir()
        link = self.project / "catalog-interfaces"
        link.symlink_to(other, target_is_directory=True)
        self.cli("init", "catalog", success=False)
        self.assertEqual(list(self.project.iterdir()), [link])
        self.assertEqual(list(other.iterdir()), [])
