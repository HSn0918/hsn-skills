#!/usr/bin/env python3
"""Batch-check a labeled corpus. Count each (case id, rule) at most once."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHECKER = Path("plugins/bounded-model/skills/bounded-model-review/scripts/check_java_ddd.py")
BASE = "ea2eb839cadd90e9a227fc2d111099e391349f15"
RULES = tuple(f"DDD{i:03}" for i in range(1, 16))
COMPONENTS = ("cross-context", "rpc-java", "entrypoints", "annotations", "style", "maven", "local-flow")
DIAGNOSTIC = re.compile(r"(.+?):([1-9]\d*): (DDD\d{3}): (.+)")


def prepare(raw, tmp):
    cases = json.loads(raw)
    if not isinstance(cases, list) or not cases:
        raise ValueError("expected a nonempty JSON array")
    ids = set()
    paths = {}
    for index, case in enumerate(cases):
        if not isinstance(case, dict) or not all(
            isinstance(case.get(k), str) and case[k].strip() for k in ("id", "file", "source", "why")
        ):
            raise ValueError(f"invalid case at index {index}")
        name = case["file"]
        if Path(name).name != name or not (name == "pom.xml" or name.endswith(".java")):
            raise ValueError(f"expected Java filename or pom.xml at index {index}")
        labels = case.get("expected")
        if not isinstance(labels, list) or any(r not in RULES for r in labels):
            raise ValueError(f"invalid rules for {case['id']}")
        if case["id"] in ids:
            raise ValueError(f"duplicate id: {case['id']}")
        ids.add(case["id"])
        relative = Path(str(index)) / name
        (tmp / relative.parent).mkdir()
        (tmp / relative).write_text(case["source"], encoding="utf-8")
        paths[relative] = case
    return paths


def run_batch(script, paths, tmp, flags, repeat):
    """Include interpreter startup and checker subprocesses, exclude fixture setup."""
    if not paths:
        return set(), []
    command = [sys.executable, "-B", str(script.resolve()), *flags, *map(str, paths)]
    samples = []
    previous = None
    for _ in range(repeat):
        start = time.perf_counter_ns()
        result = subprocess.run(command, cwd=tmp, capture_output=True, text=True, encoding="utf-8")
        samples.append((time.perf_counter_ns() - start) / 1e6)
        unexpected = [line for line in result.stderr.splitlines()
                      if not ("--disable-component" in flags and line.startswith("Disabled: "))]
        if result.returncode not in (0, 1) or unexpected or (
            result.returncode == 1 and not result.stdout.strip()
        ):
            raise RuntimeError(
                f"{script.name} {flags} exited {result.returncode}\n{result.stderr}{result.stdout}"
            )
        detected = set()
        for line in result.stdout.splitlines():
            match = DIAGNOSTIC.fullmatch(line)
            if not match or match[3] not in RULES:
                raise ValueError(f"unexpected checker output: {line}")
            path = Path(match[1])
            if path.is_absolute():
                path = path.relative_to(tmp)
            if path not in paths:
                raise ValueError(f"unknown file in checker output: {line}")
            detected.add((paths[path]["id"], match[3]))
        if previous is not None and previous != detected:
            raise ValueError(f"unstable findings for {script.name}: {sorted(previous ^ detected)}")
        previous = detected
    return previous, samples


def metrics(expected, detected, total):
    tp = len(expected & detected)
    fp = len(detected - expected)
    fn = len(expected - detected)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": total - tp - fp - fn,
        "precision": tp / (tp + fp) if detected else None,
        "recall": tp / (tp + fn) if expected else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if detected or expected else None,
    }


def summarize(paths, findings, rules):
    cases = {case["id"]: case for case in paths.values()}
    expected = {(key, r) for key, case in cases.items() for r in case["expected"] if r in rules}
    detected = {(key, r) for key, r in findings if key in cases and r in rules}
    result = metrics(expected, detected, len(cases) * len(rules))
    result["rules"] = {
        rule: metrics({k for k, r in expected if r == rule},
                      {k for k, r in detected if r == rule}, len(cases))
        for rule in rules
    }
    errors = []
    extra, missing = detected - expected, expected - detected
    for key in sorted({k for k, _ in extra | missing}):
        case = cases[key]
        errors.append({
            "id": key, "file": case["file"], "why": case["why"],
            "fp": [r for r in rules if (key, r) in extra],
            "fn": [r for r in rules if (key, r) in missing],
        })
    result.update(files=len(cases), exact_files=len(cases) - len(errors), errors=errors)
    return result


def benchmark(args, tmp):
    raw = args.dataset.read_bytes()
    paths = prepare(raw, tmp)
    java = {p: case for p, case in paths.items() if p.suffix == ".java"}
    baseline = args.baseline
    if baseline is None:
        baseline = tmp / "baseline.py"
        original = subprocess.run(
            ["git", "show", f"{BASE}:{CHECKER.as_posix()}"], cwd=ROOT,
            stdout=subprocess.PIPE, check=True,
        )
        baseline.write_bytes(original.stdout)
    current = ROOT / CHECKER
    runs = {}
    sources = sorted(p for p in current.parent.iterdir() if p.suffix in {".java", ".py"})
    source_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    jobs = [("baseline", baseline, java, [], args.repeat)]
    if args.comparison:
        jobs.append(("comparison", args.comparison, paths, [], args.repeat))
    # Always run the parser for quality measurements. The speed suite measures cache hits.
    flags = ["--no-result-cache", "--cache-dir", str(tmp / "benchmark-cache")]
    jobs.append(("current", current, paths, flags, args.repeat))
    if not args.no_ablation:
        for name in COMPONENTS:
            jobs.append((f"without-{name}", current, paths, flags + ["--disable-component", name], 1))
    print(f"{'Run':<23} {'Median ms':>10} {'Exact':>9}  TP  FP  FN       P       R      F1   Old F1")
    for name, script, files, flags, repeat in jobs:
        findings, samples = run_batch(script, files, tmp, flags, repeat)
        elapsed = statistics.median(samples) if samples else None
        # Keep the baseline's unscanned POMs in the full corpus as empty predictions.
        score = summarize(paths, findings, RULES)
        legacy = summarize(java, findings, RULES[:3])
        runs[name] = {
            "checker_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
            "samples_ms": samples, "median_ms": elapsed, "all": score, "legacy": legacy,
        }
        exact = f"{score['exact_files']}/{score['files']}"
        stats = [score["precision"], score["recall"], score["f1"], legacy["f1"]]
        rates = " ".join(f"{n:7.3f}" if n is not None else "      -" for n in stats)
        duration = f"{elapsed:10.2f}" if elapsed is not None else "         -"
        print(f"{name:<23} {duration} {exact:>9} {score['tp']:3} {score['fp']:3} {score['fn']:3} {rates}",
              flush=True)
    return {
        "current_sources": source_hashes,
        "java": subprocess.run(["java", "-version"], capture_output=True, text=True, check=True).stderr.splitlines()[0],
        "python": platform.python_version(), "baseline_commit": None if args.baseline else BASE,
        "dataset_sha256": hashlib.sha256(raw).hexdigest(), "java_files": len(java),
        "pom_files": len(paths) - len(java), "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=HERE / "holdout.json")
    parser.add_argument("--baseline", type=Path, help="use a local original checker instead of git show")
    parser.add_argument("--comparison", type=Path, help="also run an intermediate checker")
    parser.add_argument("--repeat", type=int, default=3, help="timing samples per non-ablated checker")
    parser.add_argument("--no-ablation", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("benchmark-results.json"))
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    inputs = (args.dataset, args.baseline, args.comparison, ROOT / CHECKER, Path(__file__))
    if any(p and p.resolve() == args.output.resolve() for p in inputs):
        parser.error("output would overwrite an input")
    with tempfile.TemporaryDirectory(prefix="bounded-model-benchmark-") as folder:
        report = benchmark(args, Path(folder).resolve())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {args.output}")


if __name__ == "__main__":
    main()
