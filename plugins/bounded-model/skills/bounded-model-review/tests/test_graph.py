"""The offline report must preserve user text without executing it."""

from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from graph import render_graph


class Document(HTMLParser):
    def __init__(self, report):
        super().__init__()
        self.resources = []
        self.payloads = []
        self.in_json = False
        self.scripts = 0
        self.feed(render_graph(report))
        self.close()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "src" in attributes or "href" in attributes:
            self.resources.append(attributes)
        if tag == "script":
            self.scripts += 1
            self.in_json = attributes.get("type") == "application/json"

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_json = False

    def handle_data(self, data):
        if self.in_json:
            self.payloads.append(json.loads(data))


class GraphTest(unittest.TestCase):
    def test_untrusted_text_is_only_data(self):
        attack = '</ScRiPt><script>alert(1)</script><img src="https://example.org"><!--'
        report = {
            "project": attack, "mode": "deep", "scope": "files", "scanned": 1,
            "partial": True, "unresolved": 2, "baselineMatched": 1,
            "findings": [{"path": attack, "line": 3, "rule": "DDD001", "severity": "error",
                          "symbol": "支付<T>", "detail": "{{REPORT}} & \u2028" + attack}],
            "modules": ["pay-domain", "pay-application"],
            "dependencies": [{"from": "pay-application", "to": "pay-domain",
                              "path": "pay-application/pom.xml", "line": 27,
                              "scope": "compile", "violation": False}],
            "calls": [{"from": "a.A#run()", "to": "a.B#pay()", "path": attack, "line": 7}],
        }
        document = Document(report)
        self.assertEqual(document.scripts, Document({}).scripts)
        self.assertEqual(document.resources, [])
        self.assertEqual(document.payloads, [report])

    def test_empty_project_is_self_contained(self):
        report = {"project": "空项目", "mode": "fast", "scope": "full", "scanned": 0,
                  "findings": [], "modules": [], "dependencies": [], "calls": []}
        document = Document(report)
        self.assertEqual(document.resources, [])
        self.assertEqual(document.payloads, [report])
