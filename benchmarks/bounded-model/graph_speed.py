"""Pair fast scans with and without HTML and require identical JSON output."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns

CHECKER = Path(__file__).resolve().parents[2] / "plugins/bounded-model/skills/bounded-model-review/scripts/check_java_ddd.py"


def measure(args, folder):
    graph = folder / "report.html"
    cmd = [sys.executable, "-B", str(CHECKER), "check", "--full", "--root", str(args.root),
           "--format", "json", "--no-baseline", "--cache-dir", str(folder)]
    if args.config:
        cmd.extend(["--config", str(args.config)])
    timings = {"plain": [], "graph": []}
    reference = None
    for i in range(args.repeat + 1):
        for name in (("plain", "graph") if i % 2 else ("graph", "plain")):
            before = perf_counter_ns()
            result = subprocess.run(cmd + (["--graph", str(graph)] if name == "graph" else []),
                                    capture_output=True)
            elapsed = (perf_counter_ns() - before) / 1e6
            if result.returncode not in (0, 1) or result.stderr:
                raise RuntimeError(f"checker exited {result.returncode}: {result.stderr.decode()}")
            if reference is None:
                reference = result.stdout
            if reference != result.stdout:
                raise ValueError("diagnostics changed across runs")
            if name == "graph":
                data = graph.read_text(encoding="utf-8").split('id="report" type="application/json">', 1)[1]
                if json.loads(data.split("</script>", 1)[0]) != json.loads(reference):
                    raise ValueError("HTML includes different data")
            if i:
                timings[name].append(elapsed)
    payload = json.loads(reference)
    if payload["scanned"] < 1:
        raise ValueError("need a non-empty project")
    return {"project": payload["project"], "scanned": payload["scanned"], "bytes": graph.stat().st_size,
            "sameOutput": True, "medianMs": {k: median(v) for k, v in timings.items()}, "samplesMs": timings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    with tempfile.TemporaryDirectory(prefix="bounded-graph-bench-") as path:
        print(json.dumps(measure(args, Path(path)), indent=2))
