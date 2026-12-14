#!/usr/bin/env python3
"""Run Bounded Model Java AST, symbol and Maven dependency checks."""

import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
import json
import os
from pathlib import Path
import sys

from check_dependencies import ALLOWED, MODULE, _read_pom, pom_violations
from diagnostics import Finding, digest, groups, save_baseline, unsuppressed, write_artifact
from java_runner import run_batch
from policy import BASELINE, CONFIG, LEVELS, SEVERITY, java_flags, load_policy
from project_sources import SKIP, Snapshot, snapshot, _production

VERSION = "0.5.0"
COMPONENTS = {
    "local-flow": {"local-flow"}, "cross-context": {"DDD004"}, "rpc-java": {"rpc-java"},
    "entrypoints": {"entrypoints", "DDD009", "DDD010"}, "annotations": {"DDD015"},
    "style": {"style", "DDD007", "DDD008", "DDD011", "DDD012", "DDD013", "DDD014"},
    "maven": {"maven"}, "policy": {"policy"}, "call-graph": {"call-graph"},
    "type-resolution": {"type-resolution"},
}


def scan_java(paths, prefixes=None, protocols=(), disabled=(), shared=(), *,
              policy=None, classpath=(), analysis=None, lombok=None, symbols=False, **cache_options):
    options = [f"allow\t{layer}\t{target}" for layer, targets in ALLOWED.items()
               for target in sorted(targets | {layer})]
    options.extend(f"disable\t{name}" for name in sorted(disabled))
    options.extend(f"shared\t{name}" for name in shared)
    options.extend(f"protocol\t{name}" for name in protocols)
    options.extend(f"{layer}\t{prefix}" for prefix, layer in (prefixes or {}).items())
    options.extend(f"option\t{key}" for key in java_flags(policy or {}))
    if analysis is not None:
        options.append("option\tdeep")
        if lombok:
            options.append(f"lombok\t{lombok}")
        options.extend(f"classpath\t{path}" for path in classpath)
    rows = run_batch(paths, "\n".join(options), analysis=analysis, **cache_options)
    if symbols:
        return rows
    return {path: [row[:3] for row in items] for path, items in rows.items()}


def validate_graph(path):
    if path.suffix.lower() != ".html" or path.is_symlink():
        raise ValueError("--graph expects an HTML file")
    for parent in path.parents:
        if parent.exists() and not parent.is_dir():
            raise ValueError(f"invalid report directory: {parent}")
    if path.exists():
        if not path.is_file():
            raise ValueError("--graph expects an HTML file")
        with path.open("rb") as existing:
            if not existing.read(64).startswith(b"<!-- bounded-model-report -->"):
                raise ValueError("refusing to replace an unrelated HTML file")


def arguments():
    argv = sys.argv[1:]
    action = argv.pop(0) if argv and argv[0] in ("check", "baseline", "overview") else "legacy"
    description = "Summarize one full project, including baseline findings." if action == "overview" else __doc__
    parser = argparse.ArgumentParser(description=description,
                                     usage="%(prog)s [check|baseline|overview] [options] [FILE ...]")
    parser.add_argument("--version", action="version", version=VERSION)
    scopes = parser.add_mutually_exclusive_group()
    for scope in ("full", "changed", "staged"):
        scopes.add_argument("--" + scope, dest="scope", action="store_const", const=scope)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="service root")
    parser.add_argument("--config", type=Path, help="explicit project YAML policy")
    parser.add_argument("--no-baseline", action="store_true", help="also report acknowledged findings")
    parser.add_argument("--deep", action="store_true", help="resolve project symbols and trace calls")
    parser.add_argument("--classpath", help="explicit jar/class directories for deep mode")
    parser.add_argument("--maven-classpath", action="store_true", help="resolve offline from Maven POMs")
    parser.add_argument("--lombok-jar", type=Path, help="run only this explicitly trusted Lombok processor during --deep")
    parser.add_argument("--allow-partial", action="store_true", help="do not exit 2 solely for attribution gaps")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--details", action="store_true", help="one line per occurrence")
    parser.add_argument("--graph", nargs="?", const=Path("bounded-model.html"), type=Path,
                        help="also write an offline interactive HTML graph")
    parser.add_argument("--domain-package", action="append", default=[], metavar="PREFIX")
    parser.add_argument("--layer-package", action="append", default=[], metavar="LAYER=PREFIX")
    parser.add_argument("--protocol-package", action="append", default=[], metavar="PREFIX")
    parser.add_argument("--shared-package", action="append", default=[], metavar="PREFIX")
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--no-result-cache", action="store_true")
    parser.add_argument("--strict", action="store_true", help="fail on warnings as well as errors")
    parser.add_argument("--disable-component", action="append", default=[], choices=sorted(COMPONENTS))
    parser.add_argument("--disable-rule", action="append", default=[], choices=sorted(SEVERITY))
    parser.add_argument("files", type=Path, nargs="*", metavar="FILE")
    args = parser.parse_args(argv)
    if action == "overview":
        if args.files or args.scope in ("changed", "staged"):
            parser.error("overview requires a full project. Use check for selected files")
        args.scope = "full"
    if args.scope and args.files:
        parser.error("choose files or a project scope")
    if action == "baseline" and (args.files or args.scope in ("changed", "staged") or
                                 args.disable_component or args.disable_rule or args.allow_partial):
        parser.error("baseline requires a complete project scan without ablations")
    if args.lombok_jar:
        from zipfile import BadZipFile, ZipFile
        if not args.deep:
            parser.error("--lombok-jar requires --deep")
        jar = args.lombok_jar.resolve(strict=True)
        if jar.suffix != ".jar" or not str(jar).isprintable() or os.pathsep in str(jar):
            parser.error("expected a single Lombok jar")
        try:
            with ZipFile(jar) as archive:
                archive.getinfo("lombok/launch/AnnotationProcessorHider$AnnotationProcessor.class")
        except (BadZipFile, KeyError):
            parser.error("missing Lombok processor")
        args.lombok_jar = jar
    if args.classpath == "" or not args.deep and (args.classpath or args.maven_classpath or args.allow_partial):
        parser.error("classpath and partial results require --deep and non-empty inputs")
    if not args.deep and {"type-resolution", "call-graph"}.intersection(args.disable_component):
        parser.error("deep ablation requires --deep")
    if action == "legacy" and not args.files:
        if not (args.scope or args.deep or args.graph):
            parser.error("expected check, baseline, overview or explicit inputs")
        action = "check"
    args.action = action
    args.disabled = set(args.disable_rule)
    for key in args.disable_component:
        args.disabled.update(COMPONENTS[key])
    args.prefixes = {}
    for spec in args.layer_package + ["domain=" + p for p in args.domain_package]:
        layer, _, prefix = spec.partition("=")
        if layer not in ALLOWED or args.prefixes.get(prefix, layer) != layer:
            parser.error(f"invalid or conflicting layer mapping: {spec}")
        args.prefixes[prefix] = layer
    for name in [*args.prefixes, *args.protocol_package, *args.shared_package]:
        if not all(part.replace("$", "_").isidentifier() for part in name.split(".")):
            parser.error(f"invalid package prefix: {name}")
    args.root = args.root.resolve(strict=True)
    if args.scope == "staged" and args.config:
        # Keep external policies absolute. Project policies follow the index, even
        # if their worktree copy is missing or has been replaced with a symlink.
        config = Path(os.path.abspath(args.config))
        if not config.is_relative_to(args.root):
            config = config.parent.resolve() / config.name
        args.config = config.relative_to(args.root) if config.is_relative_to(args.root) else config
    if args.graph:
        validate_graph(args.graph)
    return args


def project_policy(args, source_root):
    if "policy" in args.disabled:
        return {}
    config = source_root / CONFIG
    if args.config:
        config = source_root / args.config if args.scope == "staged" else args.config
    elif not config.exists() and not config.is_symlink():
        platform = args.root.parent
        if (platform / ".agents/skills/bounded-model/SKILL.md").is_file() and (platform / CONFIG).exists():
            config = platform / CONFIG
        else:
            return {}
    if config.is_symlink():
        raise ValueError("symbolic policy files are not supported")
    return load_policy(config)


def select(args):
    if args.action == "overview" and any(
        (child / ".git").exists() for child in args.root.iterdir()
        if child.name not in SKIP and not child.is_symlink() and child.is_dir()
    ):
        raise ValueError("检测到独立子仓库，请用 --root 选择单个项目")
    if args.action == "legacy":
        files = list(dict.fromkeys(args.files))
        if any(p.suffix != ".java" and p.name != "pom.xml" for p in files):
            raise ValueError("expected a Java source file or pom.xml")
        return "files", nullcontext(Snapshot(args.root, files, [p for p in files if p.suffix == ".java"]))
    scope = "files" if args.files else args.scope
    if scope is None:
        config = project_policy(args, args.root)
        incremental = config.get("checks.mode") == "incremental" and (args.root / ".git").exists()
        scope = "changed" if incremental and args.action == "check" and not args.deep and not args.graph else "full"
    return scope, snapshot(args.root, scope, args.deep, args.files, config=args.config)


def collect(args, snap, policy, report):
    names = {snap.root / p: str(p) for p in snap.sources}
    targets = set(snap.targets)
    modules = set()
    poms = {p for p in targets if p.name == "pom.xml"}
    if args.graph and args.action != "legacy" and report["scope"] != "full":
        poms.update(p for p in _production(snap.root) if p.name == "pom.xml")
    if args.graph and args.action == "legacy":
        for path in targets:
            current = (snap.root / path).absolute().parent
            while current.is_relative_to(snap.root):
                pom = current / "pom.xml"
                if pom.is_file() and not pom.is_symlink():
                    poms.add(pom if path.is_absolute() else pom.relative_to(snap.root))
                if current == snap.root:
                    break
                current = current.parent
    rows = []

    def add(path, line, rule, detail, symbol):
        if path in targets:
            severity = policy.get("rules." + rule, SEVERITY[rule])
            rows.append(Finding(str(path), line, rule, symbol, detail, severity))

    for pom in sorted(poms):
        if "maven" in args.disabled:
            break
        source = (snap.root / pom).read_text(encoding="utf-8-sig")
        artifact, direct = _read_pom(source)
        match = MODULE.fullmatch(artifact)
        if match and match[2] != "rpc":
            modules.add(artifact)
            report["modulePaths"][artifact] = str(pom.parent)
        edges = []
        violations = set()
        for offset, rule, detail in pom_violations(source, args.disabled, policy.get("architecture.bootstrapModule"), edges, (artifact, direct)):
            line = source.count("\n", 0, offset) + 1
            violations.add((line, detail.split(" -> ")[-1]))
            add(pom, line, rule, detail, artifact)
        for edge in edges:
            report["dependencies"].append(dict(edge, path=str(pom), violation=(edge["line"], edge["to"]) in violations))
    report["modules"] = sorted(modules)
    if not targets and not (args.graph and args.deep and names):
        return rows

    analysis = {"edges": [], "gaps": []} if args.deep else None
    classpath = []
    if args.deep and (args.maven_classpath or args.classpath):
        from classpath import resolve_classpath
        classpath = resolve_classpath(snap.root, args.classpath, args.maven_classpath, explicit_root=args.root)
    if args.lombok_jar and args.lombok_jar not in classpath:
        classpath.append(args.lombok_jar)
    report["classpathEntries"] = len(classpath)
    findings = scan_java(list(names), args.prefixes, args.protocol_package, args.disabled, args.shared_package,
                         cache_dir=args.cache_dir, cache=not args.no_cache, result_cache=not args.no_result_cache,
                         policy=policy, classpath=classpath, analysis=analysis, lombok=args.lombok_jar, symbols=True)
    for path, items in findings.items():
        for line, rule, detail, symbol in items:
            add(Path(names[path]), line, rule, detail, symbol)
    if analysis is not None:
        report["calls"] = [{"path": names[Path(p)], "line": line, "from": caller, "to": target}
                           for p, line, caller, target in analysis["edges"]]
        report["unresolved"] = len(analysis["gaps"])
        report["partial"] = bool(analysis["gaps"])
        report["gaps"] = [{"path": names.get(Path(p), "<javac>"), "line": line, "code": code}
                          for p, line, code in analysis["gaps"]]
    return sorted(rows, key=lambda r: (r.path, r.line, r.rule, r.detail))


def overview(report):
    return {
        "javaFiles": report["sources"],
        "pomFiles": report["scanned"] - report["sources"],
        "entryModules": [m for m in report["modules"] if m.endswith(("-interfaces", "-rpc-server"))],
        "violatingDependencies": sum(e["violation"] for e in report["dependencies"]),
        "callSites": len(report["calls"]),
        "ruleCounts": dict(sorted(Counter(f["rule"] for f in report["findings"]).items())),
    }


def print_overview(report):
    summary = report["overview"]
    mode = "深度" if report["mode"] == "deep" else "快速"
    print(f'{report["project"]} · 全量{mode}总览 · Java {summary["javaFiles"]} · POM {summary["pomFiles"]}')
    print(f'已识别分层模块 {len(report["modules"])} · 模块间直接依赖 {len(report["dependencies"])}'
          f' · 违规依赖 {summary["violatingDependencies"]}')
    targets = defaultdict(list)
    for edge in report["dependencies"]:
        flag = ", 违规" if edge["violation"] else ""
        targets[edge["from"]].append(f'{edge["to"]} [{edge["scope"]}{flag}]')
    for name in sorted(set(report["modules"]).union(targets)):
        dependencies = "、".join(targets[name]) or "未识别到直接分层依赖"
        print(f"  {name} → {dependencies}")
    if summary["entryModules"]:
        print("入口候选模块 · " + "、".join(summary["entryModules"]))
    if report["mode"] == "deep":
        if not summary["javaFiles"] or "type-resolution" in report["disabled"]:
            print("未运行 Java 类型解析")
        elif "call-graph" in report["disabled"]:
            print("已关闭调用图")
        else:
            print(f'已解析调用位置 {summary["callSites"]}')
        if report["partial"]:
            print(f'解析不完整，{report["unresolved"]} 项错误')
    print("诊断（含基线） · " + " · ".join(f'{level} {report["counts"].get(level, 0)}' for level in LEVELS))
    if summary["ruleCounts"]:
        print("规则分布 · " + " · ".join(f"{rule} × {count}" for rule, count in summary["ruleCounts"].items()))


def present(args, report):
    if args.graph:
        from graph import render_graph
        write_artifact(args.graph, "<!-- bounded-model-report -->\n" + render_graph(report))
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False))
        return
    if report["partial"]:
        print(f'INCOMPLETE: {report["unresolved"]} javac errors. Check --classpath, generated types or --format json.',
              file=sys.stderr)
    rows = report["findings"]
    if args.action == "overview":
        print_overview(report)
    if args.action == "legacy" or args.details:
        for row in rows:
            print("{path}:{line}: {rule}: {severity} {detail}".format(**row))
    elif args.action != "overview":
        for group in report["groups"]:
            first = rows[group["items"][0]]
            print(f'{first["path"]}:{first["line"]}: {group["kind"]}: {group["severity"]} '
                  f'{first["detail"]} ({len(group["items"])})')
    if args.action in ("check", "baseline"):
        print(f'{report["project"]} {report["scope"]} {report["mode"]} | files {report["scanned"]} | '
              f'findings {len(rows)} | groups {len(report["groups"])} | baseline {report["baselineMatched"]}')
        if args.action == "baseline":
            print(f'Baseline saved: {args.root / BASELINE}')
    if args.graph:
        print(f"Graph: {args.graph.absolute()}")


def main():
    args = arguments()
    if args.disabled:
        print("Disabled: " + ", ".join(sorted(args.disabled)), file=sys.stderr)
    scope, context = select(args)
    with context as snap:
        if args.action == "overview" and not snap.targets:
            raise ValueError("没有找到生产 Java 源文件或 pom.xml，请核对 --root")
        policy = project_policy(args, snap.root)
        mode = "deep" if args.deep else "fast"
        report = dict(project=args.root.name, version=VERSION, mode=mode, scope=scope, scanned=len(snap.targets),
                      sources=len(snap.sources), partial=False, unresolved=0, gaps=[], baselineMatched=0,
                      modules=[], modulePaths={}, dependencies=[], calls=[], lombok=bool(args.lombok_jar), disabled=sorted(args.disabled), classpathEntries=0)
        rows = collect(args, snap, policy, report)
        policy_id = digest([policy, args.prefixes, args.protocol_package, args.shared_package])
        if args.action == "baseline":
            if report["partial"] or not snap.targets:
                raise ValueError("refusing to record an empty or incomplete project scan")
            save_baseline(args.root / BASELINE, rows, mode, policy_id)
        if args.action == "check" and not args.no_baseline:
            remaining = unsuppressed(snap.root / BASELINE, rows, mode, policy_id)
            report["baselineMatched"] = len(rows) - len(remaining)
            rows = remaining
        report.update(findings=[r.export() for r in rows], groups=groups(rows),
                      counts=dict(Counter(r.severity for r in rows)))
        if args.action == "overview":
            report["overview"] = overview(report)
        present(args, report)
        if report["partial"] and not args.allow_partial:
            return 2
        strict = args.strict or policy.get("checks.severity") == "warning"
        return int(args.action != "baseline" and any(
            r.severity == "ERROR" or strict and r.severity == "WARNING" for r in rows))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f"Bounded Model: {error}", file=sys.stderr)
        sys.exit(2)
