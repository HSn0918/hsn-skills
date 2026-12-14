"""Exercise selection and isolation against real worktrees and Git indexes."""

from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from project_sources import snapshot


class ProjectSourcesTest(unittest.TestCase):
    def setUp(self):
        # Hooks may export paths to the caller's repository.
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        environment = patch.dict(os.environ, clean, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def put(self, name, data="class Example {}"):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data, encoding="utf-8")
        return Path(name)

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                               "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                              cwd=self.root, capture_output=True, check=True).stdout

    def test_plain_directory_and_explicit_files(self):
        java = self.put("module/src/main/java/中文 示例.java")
        pom = self.put("module/pom.xml")
        test = self.put("module/src/test/java/Test.java")
        self.put("module/target/Generated.java")
        self.put("generated-sources/Another.java")
        self.put("README.md")
        with snapshot(self.root, "full", False) as view:
            self.assertEqual(view.targets, [pom, java])
            self.assertEqual(view.sources, [java])
        with snapshot(self.root, "files", True, [test, str(test)]) as view:
            self.assertEqual(view.targets, [test])
            self.assertEqual(view.sources, [java, test])
        for scope in ("changed", "staged", "unknown"):
            with self.assertRaises(ValueError), snapshot(self.root, scope, False):
                pass

    def test_production_package_names_are_not_build_directories(self):
        self.git("init")
        package = self.put("test-domain/src/main/java/org/build/test/domain/Order.java")
        self.put("test-domain/target/src/main/java/org/build/test/Generated.java")
        self.put("test-domain/src/test/java/org/build/test/OrderTest.java")
        self.git("add", ".")
        for scope in ("full", "changed", "staged"):
            with self.subTest(scope=scope), snapshot(self.root, scope, True) as view:
                self.assertEqual(view.targets, [package])
                self.assertEqual(view.sources, [package])

    def test_unsafe_and_missing_files(self):
        java = self.put("src/A.java")
        (self.root / "link").symlink_to(self.root / "src")
        (self.root / "B.java").symlink_to(java)
        for name in ("link/A.java", "B.java", "../A.java", "src/../src/A.java", self.root / java,
                     "missing.java", ".git/A.java", "x\n.java", "README"):
            with self.subTest(name=name), self.assertRaises(ValueError), snapshot(
                    self.root, "files", False, [name]):
                pass
        with self.assertRaises(ValueError), snapshot(self.root, "full", False):
            pass

    def test_unborn_and_partially_staged(self):
        self.git("init")
        for scope in ("staged", "changed"):
            with snapshot(self.root, scope, False) as view:
                self.assertEqual(view.targets, [])
        java = self.put("-中文 空格.java", "staged")
        pom = self.put("pom.xml", "<project/>")
        config = self.put(".bounded-model.yaml", "staged settings")
        baseline = self.put(".bounded-model-baseline.json", "[]")
        self.put("other.txt")
        self.put("src/test/java/T.java")
        self.git("add", ".")
        self.put(java, "unstaged")
        self.put(config, "unstaged settings")
        (self.root / baseline).unlink()
        untracked = self.put("new.java")
        self.put(".gitignore", "ignored.java\n")
        self.put("ignored.java")
        index = self.root / ".git/index"
        before = index.read_bytes()
        with snapshot(self.root, "staged", False) as view:
            self.assertEqual(view.targets, [java, pom])
            self.assertEqual(view.sources, [java])
            self.assertEqual((view.root / java).read_bytes(), b"staged")
            self.assertEqual((view.root / pom).read_bytes(), b"<project/>")
            self.assertEqual((view.root / config).read_bytes(), b"staged settings")
            self.assertEqual((view.root / baseline).read_bytes(), b"[]")
            self.assertFalse((view.root / "other.txt").exists())
            self.assertFalse((view.root / untracked).exists())
        self.assertFalse(view.root.exists())
        with snapshot(self.root, "changed", False) as view:
            self.assertEqual(view.targets, sorted([java, pom, untracked]))
            self.assertEqual((view.root / java).read_bytes(), b"unstaged")

        self.assertEqual(index.read_bytes(), before)

    def test_control_characters_and_damaged_index(self):
        self.git("init")
        self.put("unsafe\nname.java")
        self.git("add", ".")
        for scope in ("changed", "staged"):
            with self.assertRaises(ValueError), snapshot(self.root, scope, False):
                pass
        (self.root / ".git/index").write_bytes(b"invalid")
        for scope in ("changed", "staged"):
            with self.assertRaises(ValueError), snapshot(self.root, scope, False):
                pass

    def test_rename_deletion_deep_context_and_reverted_worktree(self):
        self.git("init")
        pom = self.put("module/pom.xml", "<project/>")
        original = self.put("Old.java")
        context = self.put("Base.java", "base")
        deleted = self.put("Deleted.java")
        self.git("add", ".")
        self.git("commit", "-m", "init")
        self.put(pom, "worktree")
        renamed = Path("新 文件.java")
        self.git("mv", original, renamed)
        self.git("rm", deleted)
        self.put(context, "staged")
        self.git("add", context)
        self.put(context, "base")
        with snapshot(self.root, "changed", True) as view:
            self.assertEqual(view.targets, sorted([renamed, pom]))
            self.assertEqual(view.sources, [context, renamed])
        self.git("add", context)
        with snapshot(self.root, "staged", True) as view:
            self.assertEqual(view.targets, [renamed])
            self.assertEqual(view.sources, [context, renamed])
            self.assertEqual((view.root / context).read_bytes(), b"base")
        with snapshot(self.root, "staged", False) as view:
            self.assertFalse((view.root / context).exists())
            self.assertEqual(view.targets, [renamed])
            self.assertEqual((view.root / pom).read_bytes(), b"<project/>")

    def test_index_links_and_conflicts_fail_closed(self):
        self.git("init")
        self.put("A.java")
        (self.root / "B.java").symlink_to("A.java")
        self.git("add", ".")
        for scope in ("changed", "staged"):
            with self.assertRaises(ValueError), snapshot(self.root, scope, False):
                pass
        self.git("rm", "-f", "B.java")
        self.git("commit", "-m", "init")
        self.git("checkout", "-b", "other")
        self.put("A.java", "other")
        self.git("commit", "-am", "other")
        self.git("checkout", "-")
        self.put("A.java", "local")
        self.git("commit", "-am", "local")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "other")
        for scope in ("changed", "staged"):
            with self.assertRaises(ValueError), snapshot(self.root, scope, False):
                pass
