"""Project-only classpaths and isolated, fail-closed offline resolution."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from classpath import resolve_classpath


class ClasspathTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.lib = self.root / "lib"
        self.lib.mkdir()
        for filename in ["b.jar", "a.jar"]:
            with ZipFile(self.lib / filename, "w") as handle:
                handle.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        (self.lib / "note.txt").touch()

    def test_explicit_order_and_wildcard(self):
        with patch("classpath.subprocess.run", side_effect=AssertionError):
            self.assertEqual([], resolve_classpath(self.root, "", False))
            entries = os.pathsep.join(["lib", "lib/b.jar", "lib/*", str(self.lib)])
            self.assertEqual([self.lib, self.lib / "b.jar", self.lib / "a.jar"],
                             resolve_classpath(self.root, entries, False))

    def test_invalid_input(self):
        (self.root / "broken.jar").touch()
        for item in ("broken.jar", "lib/note.txt", "lib" + os.pathsep, "missing", "*missing", "x/*"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                resolve_classpath(self.root, item, False)

    def test_reactor(self):
        (self.root / "pom.xml").write_text("""<project xmlns="http://maven.apache.org/POM/4.0.0">
        <build><extensions><extension/></extensions></build>
        <modules><module>a</module><module>b</module></modules></project>""")
        for module in ("a", "b"):
            (self.root / module).mkdir()
            (self.root / module / "pom.xml").write_text("<project/>")
        (self.root / ".mvn").mkdir()

        def offline(cmd, cwd, **kwargs):
            self.assertIn("-o", cmd)
            self.assertFalse((cwd / ".mvn").exists())
            self.assertNotIn("extensions", (cwd / "pom.xml").read_text())
            self.assertFalse(cwd.is_relative_to(self.root))
            import xml.etree.ElementTree as ET
            folders = [cwd / m.text for m in ET.parse(cwd / "pom.xml").findall("modules/module")]
            filename = next(x.split("=", 1)[1] for x in cmd if x.startswith("-Dmdep.outputFile="))
            (cwd / filename).touch()
            (folders[0] / filename).write_text(str(self.lib / "a.jar"))
            if complete:
                (folders[1] / filename).write_text(str(self.lib / "b.jar"))
            return subprocess.CompletedProcess(cmd, 0)

        with patch("classpath.shutil.which", return_value="/usr/bin/mvn"), \
                patch("classpath.subprocess.run", side_effect=offline):
            complete = True
            self.assertEqual([self.lib / "a.jar", self.lib / "b.jar"],
                             resolve_classpath(self.root, "lib/a.jar", True))
            complete = False
            with self.assertRaises(ValueError):
                resolve_classpath(self.root, "", True)

    def test_error_does_not_echo_maven(self):
        (self.root / "pom.xml").write_text("<project/>")
        with patch("classpath.shutil.which", return_value="/usr/bin/mvn"), \
                patch("classpath.subprocess.run", return_value=subprocess.CompletedProcess(
                    ["mvn"], 1, stdout=b"DependencyResolutionException PRIVATE")):
            with self.assertRaises(ValueError) as caught:
                resolve_classpath(self.root, "", True)
            self.assertNotIn("PRIVATE", str(caught.exception))

    def test_reject_escape_and_timeout(self):
        pom = self.root / "pom.xml"
        with patch("classpath.shutil.which", return_value="/usr/bin/mvn"), \
                patch("classpath.subprocess.run", side_effect=subprocess.TimeoutExpired("mvn", 1)):
            pom.write_text("<project><modules><module>../x</module></modules></project>")
            with self.assertRaisesRegex(ValueError, "inside the project"):
                resolve_classpath(self.root, "", True)
            pom.write_text("<project/>")
            with self.assertRaisesRegex(ValueError, "timed out"):
                resolve_classpath(self.root, "", True)
