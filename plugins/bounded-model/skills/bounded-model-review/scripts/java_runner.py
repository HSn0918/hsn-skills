"""Run the JDK parser in batches, with optional private content-addressed caches."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile, gettempdir

HERE = Path(__file__).resolve().parent
SOURCES = ("JavaFacts.java", "LayerRules.java", "ModelHints.java", "DeepRules.java")
# Short-lived compiler and parser processes benefit from cheaper first-tier JIT compilation.
VM_OPTIONS = ["-XX:+IgnoreUnrecognizedVMOptions", "-XX:TieredStopAtLevel=1"]


def run_tool(command, options=""):
    result = subprocess.run(command, input=options, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"{command[0]} failed ({result.returncode})")
    return result.stdout


def toolchain():
    paths = [shutil.which(name) for name in ("java", "javac")]
    if not all(paths):
        raise ValueError("Java AST checks require java and javac from JDK 17+")
    # macOS system shims can redirect to another JDK without changing their own timestamp.
    if sys.platform == "darwin" and paths == ["/usr/bin/java", "/usr/bin/javac"]:
        home = os.environ.get("JAVA_HOME") or run_tool(["/usr/libexec/java_home"]).strip()
        paths = [Path(home) / "bin" / name for name in ("java", "javac")]
    return [Path(p).resolve(strict=True) for p in paths]


def private_cache(parent):
    """Never execute cached bytecode from a symlink or a directory shared with other users."""
    if not hasattr(os, "getuid"):
        return None
    root = Path(parent or gettempdir()) / f"bounded-model-{os.getuid()}-v1"
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = root.lstat()
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return None
    return root


def fingerprint(tools):
    h = hashlib.sha256()
    for path in tools:
        info = path.stat()
        h.update(str((path, info.st_size, info.st_mtime_ns)).encode())
    for path in [Path(__file__), HERE / "check_java_ddd.py", *(HERE / name for name in SOURCES)]:
        h.update(path.read_bytes())
    return h.hexdigest()


def build(javac, target, folder):
    from zipfile import ZipFile
    with TemporaryDirectory(prefix="bounded-model-build-", dir=folder) as tmp:
        run_tool([javac, *("-J" + flag for flag in VM_OPTIONS), "-proc:none", "-encoding", "UTF-8",
                  "--release", "17", "-d", tmp, "-classpath", tmp, *(HERE / name for name in SOURCES)])
        jar = Path(tmp) / "checker.jar"
        with ZipFile(jar, "w") as out:
            for path in Path(tmp).glob("*.class"):
                out.write(path, path.name)
        os.replace(jar, target)


def parse(java, jar, paths, options, analysis=None):
    output = run_tool([java, *VM_OPTIONS, "-Dfile.encoding=UTF-8", "-cp", jar, "JavaFacts",
                       *(p.absolute() for p in paths)], options)
    results = {p: [] for p in paths}
    parsed = set()
    for row in output.splitlines():
        index, data = row.split("\t", 1)
        if data.startswith("GAP\t"):
            _, line, code = data.split("\t")
            name = str(paths[int(index)]) if int(index) >= 0 else "<javac>"
            analysis["gaps"].append((name, int(line), code))
            continue
        path = paths[int(index)]
        if data.startswith("EDGE\t"):
            _, line, caller, callee = data.split("\t")
            analysis["edges"].append((str(path), int(line), caller, callee))
            continue
        if data == "OK":
            parsed.add(path)
            continue
        line, rule, symbol, detail = data.split("\t", 3)
        results[path].append((int(line), rule, detail, symbol))
    if parsed != set(paths):
        raise ValueError("incomplete Java AST scan")
    return results


def read_result(path):
    try:
        data = json.loads(path.read_bytes())
        if isinstance(data, list) and all(
            isinstance(row, list) and len(row) == 4 and isinstance(row[0], int)
            and isinstance(row[1], str) and isinstance(row[2], str) and isinstance(row[3], str) for row in data
        ):
            return [tuple(row) for row in data]
    except (OSError, ValueError):
        pass
    return None


def write_result(path, findings):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(findings).encode())
    os.replace(tmp.name, path)


def run_batch(paths, options, cache_dir=None, cache=True, result_cache=True, analysis=None):
    if not paths:
        return {}
    java, javac = toolchain()
    root = private_cache(cache_dir) if cache else None
    if root is None:
        with TemporaryDirectory(prefix="bounded-model-") as tmp:
            jar = Path(tmp) / "checker.jar"
            build(javac, jar, tmp)
            return parse(java, jar, paths, options, analysis)

    version = fingerprint((java, javac))
    jar = root / (version + ".jar")
    if not jar.is_file() or jar.is_symlink():
        build(javac, jar, root)
    if not result_cache or analysis is not None:
        return parse(java, jar, paths, options, analysis)

    # Single-unit syntax only. No classpath, symbols, other sources or project configuration
    # influence a parse. Include all policy inputs and source bytes, never rely on timestamps.
    seed = hashlib.sha256((version + options).encode())

    def key(path):
        h = seed.copy()
        h.update(os.fsencode(path.name) + b"\0")
        h.update(path.read_bytes())
        return root / (h.hexdigest() + ".json")

    keys = {p: key(p) for p in paths}
    results = {p: read_result(k) for p, k in keys.items()}
    changed = [p for p in paths if results[p] is None]
    if changed:
        updates = parse(java, jar, changed, options)
        for p, findings in updates.items():
            if key(p) != keys[p]:
                raise ValueError(f"source changed during AST scan: {p}")
            write_result(keys[p], findings)
        results.update(updates)
    return results
