#!/usr/bin/env python3
"""Time pre-cache and current AST CLIs, requiring byte-identical diagnostics."""

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

from benchmark import CHECKER, HERE, ROOT, prepare


def measure(args, tmp):
    raw = args.dataset.read_bytes()
    paths = {p: case for p, case in prepare(raw, tmp).items() if p.suffix == ".java"}
    files = list(map(str, paths))
    current = ROOT / CHECKER
    before = args.before.resolve() if args.before else current
    before_flags = [] if args.before else ["--no-cache"]
    samples = {}

    def run(name, script, *flags, expected=None):
        command = [sys.executable, "-B", str(script), *flags, *files]
        start = time.perf_counter_ns()
        result = subprocess.run(command, cwd=tmp, capture_output=True)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if result.stderr or result.returncode != int(b": ERROR " in result.stdout):
            raise RuntimeError(f"{name} exited {result.returncode}: {result.stderr!r} {result.stdout!r}")
        if expected is not None and result.stdout != expected:
            raise RuntimeError(f"{name} differs from baseline: {result.stdout!r} vs {expected!r}")
        samples.setdefault(name, []).append(elapsed)
        return result.stdout

    if not files:
        raise ValueError("no Java cases")
    reference = None
    for index in range(args.repeat):
        # The original CLI unconditionally compiles and scans every input.
        reference = run("before", before, *before_flags, expected=reference)
        cache = ("--cache-dir", str(tmp / f"cache-{index}"))
        run("cold", current, *cache, expected=reference)
        run("compiled", current, *cache, "--no-result-cache", expected=reference)
        run("repeat", current, *cache, expected=reference)

        probe = next((p for p, case in paths.items()
                      if not case["expected"] and p.name not in {"module-info.java", "package-info.java"}
                      and not any(row.startswith(f"{p}:".encode()) for row in reference.splitlines())), None)
        if probe is None:
            raise ValueError("need a clean Java case for the incremental check")
        original = paths[probe]["source"]
        modified = f"// edit {index}\n{original}\nrecord SpeedProbe{index}(int value) {{}}\n"
        (tmp / probe).write_text(modified, encoding="utf-8")
        changed = run("before_changed", before, *before_flags)
        if not any(row.startswith(f"{probe}:".encode()) and b": DDD001: ERROR " in row
                   for row in changed.splitlines()):
            raise RuntimeError(f"expected DDD001 for {probe} after edit")
        run("changed", current, *cache, expected=changed)
        (tmp / probe).write_text(original, encoding="utf-8")
        print(f"Round {index + 1}/{args.repeat} passed", flush=True)

    medians = {name: statistics.median(values) for name, values in samples.items()}
    runs = {}
    for name, values in samples.items():
        baseline = "before_changed" if name.endswith("changed") else "before"
        speedup = medians[baseline] / medians[name]
        runs[name] = {"samples_ms": values, "median_ms": medians[name], "speedup": speedup}
        print(f"{name:<16} {medians[name]:9.2f} ms  {speedup:6.2f}x")
    return {
        "java_files": len(files), "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "baseline": "pre-speed" if args.before else "no-cache",
        "repeat": args.repeat, "changed_case": paths[probe]["id"],
        "identical_output": True, "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="pre-cache AST checker CLI")
    parser.add_argument("--dataset", type=Path, default=HERE / "fresh.json")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--output", type=Path, default=Path("speed-results.json"))
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.output.resolve() in {p.resolve() for p in (args.dataset, args.before or ROOT / CHECKER, ROOT / CHECKER, Path(__file__))}:
        parser.error("output would overwrite an input")
    with tempfile.TemporaryDirectory(prefix="bounded-model-speed-") as folder:
        report = measure(args, Path(folder).resolve())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {args.output}")


if __name__ == "__main__":
    main()
