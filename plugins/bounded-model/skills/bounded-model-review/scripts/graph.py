"""Render a portable, offline report. Treat every project string as untrusted."""

import json
from pathlib import Path


def render_graph(report: dict) -> str:
    template = Path(__file__).with_name("graph.html").read_text(encoding="utf-8")
    data = json.dumps(report, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # HTML tokenizes the script element before JSON.parse sees the data.
    return template.replace("{{REPORT}}", data.replace("<", r"\u003c"))
