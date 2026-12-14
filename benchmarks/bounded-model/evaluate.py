#!/usr/bin/env python3
"""Compare saved full-project checker reports against reviewed file-rule labels."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess


VARIANTS = {
    "fast": ("fast", []),
    "strict": ("fast", ["policy"]),
    "deep": ("deep", []),
    "no-call": ("deep", ["call-graph"]),
    "no-types": ("deep", ["type-resolution"]),
}


def read(path):
    try:
        return json.loads(path.read_bytes())
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def key(service, file, rule):
    path = Path(file)
    if path.is_absolute() or ".." in path.parts or str(path) != file or not path.name:
        raise ValueError(f"expected a project-relative file: {file}")
    if not re.fullmatch(r"DDD[0-9]{3}", rule):
        raise ValueError(f"invalid rule: {rule}")
    return service, file, rule


def load_labels(args, before, warnings):
    if not isinstance(before, dict) or not before:
        raise ValueError("expected baseline projects")
    for service, baseline in before.items():
        if Path(service).name != service or service in ("", ".."):
            raise ValueError(f"invalid project name: {service}")
        root = args.projects / service
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        if head != baseline["commit"]:
            raise ValueError(f"{service}: checkout {head} differs from baseline {baseline['commit']}")
        if subprocess.check_output(["git", "--no-optional-locks", "status", "--porcelain",
                                    "--", "*.java", "pom.xml", "*/pom.xml"], cwd=root):
            warnings.append(f"{service}: local Java or POM changes. Verify scan inputs.")
    labels = {}
    for row in read(args.labels):
        service = row["service"]
        item = key(service, row["file"], row["rule"])
        if item in labels or service not in before:
            raise ValueError(f"duplicate label or unknown project: {item}")
        if not row["commit"] or not before[service]["commit"].startswith(row["commit"]):
            raise ValueError(f"label commit mismatch: {item}")
        if not (args.projects / service / row["file"]).is_file():
            raise ValueError(f"missing labeled file: {item}")
        if type(row["expected"]) is not bool or not isinstance(row["why"], str) or not row["why"].strip():
            raise ValueError(f"expected a boolean verdict and rationale: {item}")
        labels[item] = dict(row, outcomes={})
    if {s for s, _, _ in labels} != set(before):
        raise ValueError("each baseline project needs labels")
    return labels


def load_run(args, name, service, baseline, warnings):
    if name == "old":
        rows = []
        for location, rule in baseline["locations"]:
            file, line = location.rsplit(":", 1)
            rows.append((key(service, file, rule), int(line), "UNKNOWN"))
        if Counter(k[2] for k, _, _ in rows) != baseline["counts"]:
            raise ValueError(f"{service}: baseline rule counts differ from locations")
        return rows, dict(scanned=baseline["files"], partial=None, unresolved=None)

    report = read(args.reports / service / (name + ".json"))
    mode, disabled = VARIANTS[name]
    expected = dict(project=service, scope="full", mode=mode, disabled=disabled, baselineMatched=0)
    for field, value in expected.items():
        if report[field] != value:
            raise ValueError(f"{service}/{name}: expected {field}={value}, got {report[field]}")
    if report["scanned"] <= 0 or report["partial"] is not bool(report["unresolved"]):
        raise ValueError(f"{service}/{name}: empty scan or inconsistent partial flag")
    if report["scanned"] != baseline["files"]:
        warnings.append(f"{service}/{name}: scanned {report['scanned']} files vs {baseline['files']} old")
    if report["partial"]:
        warnings.append(f"{service}/{name}: {report['unresolved']} javac errors. Outcomes are provisional.")
    rows = [(key(service, r["path"], r["rule"]), r["line"], r["severity"]) for r in report["findings"]]
    if Counter(level for _, _, level in rows) != report["counts"]:
        raise ValueError(f"{service}/{name}: severity counts differ from findings")
    meta = {field: report[field] for field in ("scanned", "partial", "unresolved", "version", "classpathEntries")}
    return rows, dict(meta, calls=len(report["calls"]))


def counts(rows):
    return dict(findings=len(rows), severity=Counter(level for _, _, level in rows),
                rules=Counter(k[2] for k, _, _ in rows))


def evaluate(args, name, before, labels, warnings):
    services = {}
    rows = []
    for service, baseline in before.items():
        findings, meta = load_run(args, name, service, baseline, warnings)
        services[service] = {**meta, **counts(findings)}
        rows.extend(findings)

    hits = defaultdict(list)
    for item, line, _ in rows:
        hits[item].append(line)
    outcomes = dict(tp=0, tn=0, fp=0, fn=0)
    errors = []
    for item, label in labels.items():
        lines = hits.get(item, [])
        outcome = ("t" if bool(lines) == label["expected"] else "f") + ("p" if lines else "n")
        outcomes[outcome] += 1
        label["outcomes"][name] = outcome
        if outcome in ("fp", "fn"):
            service, file, rule = item
            errors.append(dict(service=service, file=file, rule=rule, outcome=outcome,
                               labelLine=label["line"], hitLines=sorted(lines), why=label["why"]))
    unclassified = sorted(hits.keys() - labels.keys())
    partial = None if name == "old" else any(m["partial"] for m in services.values())
    return dict(**counts(rows), **outcomes, errors=errors, services=services, partial=partial,
                unclassified=dict(pairs=len(unclassified), findings=sum(len(hits[k]) for k in unclassified),
                                  rules=Counter(k[2] for k in unclassified)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("projects", "labels", "before", "config", "reports", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    try:
        warnings = []
        before = read(args.before)
        labels = load_labels(args, before, warnings)
        variants = {name: evaluate(args, name, before, labels, warnings) for name in ("old", *VARIANTS)}
        result = dict(configSha256=hashlib.sha256(args.config.read_bytes()).hexdigest(),
                      commits={s: b["commit"] for s, b in before.items()},
                      labelCount=len(labels), labels=list(labels.values()), variants=variants,
                      warnings=warnings, unit="service, file, rule", scope="Only reviewed labels are scored.")
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, subprocess.CalledProcessError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
