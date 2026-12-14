"""Exercise CLI output, graph consistency, and the index through the public commands."""

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts/check_java_ddd.py"


class Payload(HTMLParser):
    payload = False

    def handle_starttag(self, tag, attrs):
        self.payload = tag == "script" and dict(attrs).get("id") == "report"

    def handle_data(self, data):
        if self.payload:
            self.report = json.loads(data)
            self.payload = False


class ReportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def put(self, path, text):
        target = self.root / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(text, encoding="utf-8")
        return target

    def git(self, *args):
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=self.root,
                       env=self.env, check=True, capture_output=True)

    def check(self, *args, status=0, action="check"):
        cmd = [sys.executable, "-B", str(CLI)]
        if action:
            cmd.append(action)
        run = subprocess.run([*cmd, "--format", "json", *args], env=self.env, cwd=self.root,
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, status, run.stderr + run.stdout[:400])
        return json.loads(run.stdout) if run.stdout else {}

    def payload(self):
        parser = Payload()
        parser.feed((self.root / "bounded-model.html").read_text(encoding="utf-8"))
        return parser.report

    def test_actual_index_and_graph_scope(self):
        self.git("init", "-q")
        self.put(".bounded-model.yaml", "version: 1\nchecks:\n  mode: incremental\n")
        self.put("core/pom.xml", "<project><artifactId>a-domain</artifactId></project>")
        self.put("core/A.java", "package a.domain; record A(int x) {}")
        self.git("add", "--", ".bounded-model.yaml", "core")
        self.put("core/A.java", "package a.domain; class A {}")
        self.put("core/B.java", "package a.domain; class B {}")
        self.put("core/pom.xml", "<project><artifactId>a-application</artifactId></project>")
        staged = self.check("--staged", "--graph", status=1)
        self.assertEqual(staged, self.payload())
        self.assertEqual(staged["modulePaths"], {"a-domain": "core"})
        self.assertEqual(staged["findings"][0]["rule"], "DDD001")
        self.assertEqual(staged["scanned"], 2)
        self.assertEqual(self.check()["scope"], "changed")
        current = self.check("--graph")
        self.assertEqual(current, self.payload())
        self.assertEqual((current["scope"], current["scanned"]), ("full", 3))
        self.assertEqual(current["modulePaths"], {"a-application": "core"})

    def test_staged_explicit_policy(self):
        self.git("init", "-q")
        self.put("A.java", "package a.domain; record A(int x) {}")
        policy = "version: 1\nrules:\n  DDD001: warning\n"
        default = self.put(".bounded-model.yaml", policy)
        custom = self.put("config/review.yaml", policy)
        self.git("add", ".")
        for path in (default, custom):
            self.put(path, "version: 1\n")
        for config in (default.name, custom.resolve()):
            with self.subTest(config=config):
                report = self.check("--staged", "--config", config)
                self.assertEqual(report["findings"][0]["severity"], "WARNING")
        self.check("--staged", "--config", self.put("untracked.yaml", policy), status=2)
        with tempfile.TemporaryDirectory() as outside:
            external = self.put(Path(outside) / "policy.yaml", "version: 1\n")
            report = self.check("--staged", "--config", external, status=1)
            self.assertEqual(report["findings"][0]["severity"], "ERROR")

    def test_staged_relative_classpath(self):
        self.git("init", "-q")
        self.put("A.java", "class A { lib.Client client; }")
        self.git("add", "A.java")
        source = self.put("Client.java", "package lib; public class Client {}")
        subprocess.run(["javac", "-proc:none", "-d", "classes", str(source)],
                       cwd=self.root, env=self.env, check=True)
        report = self.check("--staged", "--deep", "--classpath", "classes")
        self.assertEqual(report["classpathEntries"], 1)
        self.assertFalse(report["partial"])

    def test_deep_graph_without_changed_targets(self):
        self.git("init", "-q")
        self.put("A.java", """package a.domain;
record A(int x) {
    int value() { return read(); }
    int read() { return x; }
}""")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        full = self.check("--full", "--deep", status=1)
        self.assertIn("DDD001", {row["rule"] for row in full["findings"]})
        self.assertIn("a.domain.A.read()", [edge["to"] for edge in full["calls"]])
        for scope in ("--staged", "--changed"):
            with self.subTest(scope=scope):
                report = self.check(scope, "--deep", "--graph")
                self.assertEqual(report["scanned"], 0)
                self.assertEqual(report["findings"], [])
                self.assertEqual(report["calls"], full["calls"])
                self.assertEqual(report, self.payload())

    def test_graph_in_legacy_mode_and_unrelated_output(self):
        self.put("a-domain/pom.xml", """<project><artifactId>a-domain</artifactId><dependencies>
              <dependency><artifactId>a-application</artifactId></dependency></dependencies></project>""")
        self.put("a-domain/A.java", "package a.domain; class A {}")
        report = self.check("a-domain/A.java", "--graph", action="")
        self.assertEqual(report, self.payload())
        self.assertTrue(report["dependencies"][0]["violation"])
        self.assertEqual(report["findings"], [])
        keep = self.put("other.html", "<h1>unrelated</h1>")
        self.check("--graph", "other.html", status=2)
        self.assertEqual(keep.read_text(), "<h1>unrelated</h1>")

    def test_gaps_cannot_be_baselined(self):
        self.put("Bad.java", "class Bad { MissingDependency db; }")
        report = self.check("--deep", "--graph", status=2)
        self.assertTrue(report["partial"])
        self.assertEqual(report, self.payload())
        self.assertTrue(self.check("--deep", "--allow-partial")["partial"])
        self.check("--deep", status=2, action="baseline")
        self.assertFalse((self.root / ".bounded-model-baseline.json").exists())
        self.put("empty.jar", "not a jar")
        self.check("--lombok-jar", "empty.jar", "--deep", status=2)

    def test_remote_operation_and_stub_setup(self):
        self.put("AbstractStub.java", """package io.grpc.stub;
public class AbstractStub { public void withDeadlineAfter() {} }""")
        self.put("UseCase.java", """package demo.application;
@interface Transactional {}
class Client extends io.grpc.stub.AbstractStub { void send() {} }
class UseCase {
    @Transactional public void handle(Client c) {
        c.withDeadlineAfter();
        c.send();
    }
}""")
        report = self.check("--deep", "--graph", status=1)
        self.assertIn("DDD003", {f["rule"] for f in report["findings"]})
        issues = [f for f in report["findings"] if f["rule"] == "DDD020"]
        self.assertEqual([f["line"] for f in issues], [7])
        self.assertEqual(issues[0]["chain"], ["demo.application.UseCase.handle(demo.application.Client)",
                                              "demo.application.Client.send()"])
        self.assertEqual(self.payload(), report)

    def test_signature_identity(self):
        self.put("A.java", "package demo.domain; class A { public void setKey(int x) {} }")
        self.check(action="baseline")
        for typ in ("long", "int[]"):
            self.put("A.java", "package demo.domain; class A { public void setKey(" + typ + " x) {} }")
            self.assertEqual(self.check()["baselineMatched"], 0)
