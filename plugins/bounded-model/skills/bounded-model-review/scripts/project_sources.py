"""Select project files and materialize staged inputs without touching the worktree."""

from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

SKIP = {".git", ".gradle", ".idea", "node_modules", "target", "build", "out",
        "generated", "generated-sources", "generated-test-sources",
        "test", "tests", "testFixtures", "integrationTest"}
SETTINGS = {Path(".bounded-model.yaml"), Path(".bounded-model-baseline.json")}


@dataclass(frozen=True)
class Snapshot:
    root: Path
    targets: list[Path]
    sources: list[Path]


def _supported(path):
    return path.suffix == ".java" or path.name == "pom.xml"


def _relative(path):
    if (path.anchor or ".." in path.parts or ".git" in path.parts
            or not str(path).isprintable()):
        raise ValueError("unsafe project path")
    return path


def _regular(root, path):
    current = root
    for part in path.parts:
        current /= part
        if current.is_symlink():
            raise ValueError(f"symbolic link in project path: {path}")
    return current.is_file()


def _included(parts):
    # A Java package segment such as "test" or "build" is not a test or build tree.
    for i, part in enumerate(parts):
        if parts[i:i + 3] == ("src", "main", "java"):
            return all(p not in SKIP or p.isidentifier() for p in parts[i + 3:])
        if part in SKIP:
            return False
    return True


def _production(root):
    def fail(error):
        raise ValueError("cannot enumerate project sources") from error

    for folder, dirs, names in os.walk(root, onerror=fail):
        if not SKIP.isdisjoint(dirs):
            parts = Path(folder).relative_to(root).parts
            dirs[:] = [name for name in dirs if name not in SKIP or _included((*parts, name))]
        for name in names:
            if name != "pom.xml" and not name.endswith(".java"):
                continue
            file = Path(folder) / name
            if file.is_symlink():
                raise ValueError(f"symbolic link in project path: {file.relative_to(root)}")
            if file.is_file():
                yield _relative(file.relative_to(root))


def _git(root, *args, allow_missing=False, data=None):
    try:
        result = subprocess.run(["git", "--no-optional-locks", *args], cwd=root,
                                input=data, capture_output=True)
    except OSError as error:
        raise ValueError("cannot run git") from error
    if allow_missing and result.returncode == 1:
        return None
    if result.returncode:
        raise ValueError(f"git {args[0]} failed ({result.returncode})")
    return result.stdout


def _changes(root, staged):
    if _git(root, "rev-parse", "--show-prefix") != b"\n":
        raise ValueError("run from the Git worktree root")
    if _git(root, "ls-files", "-u", "-z"):
        raise ValueError("unmerged Git index")
    diff = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames",
            "--name-only", "-z", "--diff-filter=ACMT")
    if staged:
        names = _git(root, *diff, "--cached", "--")
    else:
        if _git(root, "rev-parse", "--verify", "--quiet", "HEAD", allow_missing=True):
            names = _git(root, *diff, "HEAD", "--")
        else:
            # An unborn branch has no base tree. Verify HEAD is a symbolic ref.
            _git(root, "symbolic-ref", "HEAD")
            names = _git(root, "ls-files", "-z", "--cached")
        names += _git(root, "ls-files", "-z", "--others", "--exclude-standard")
    paths = {Path(os.fsdecode(name)) for name in names.split(b"\0") if name}
    return {_relative(path) for path in paths
            if _supported(path) and _included(path.parts)}


def _materialize(root, dest, targets, deep, config):
    blobs = {}
    for entry in _git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        path = Path(os.fsdecode(name))
        context = _included(path.parts) and (
            path.name == "pom.xml" or (deep and path.suffix == ".java")
        )
        if path not in targets and path not in SETTINGS and path != config and not context:
            continue
        mode, oid, stage = meta.split()
        if mode not in (b"100644", b"100755") or stage != b"0":
            raise ValueError("expected a regular file in the Git index")
        blobs[_relative(path)] = oid
    if not targets.issubset(blobs):
        raise ValueError("Git index changed during scan")

    # Object IDs avoid path quoting and checkout filters, even for partial staging.
    if blobs:
        request = b"\n".join(blobs.values()) + b"\n"
        data = BytesIO(_git(root, "cat-file", "--batch", data=request))
        for path, oid in blobs.items():
            header = data.readline().split()
            if len(header) != 3 or header[:2] != [oid, b"blob"]:
                raise ValueError("missing Git blob")
            content = data.read(int(header[2]))
            if data.read(1) != b"\n":
                raise ValueError("truncated Git blob")
            file = dest / path
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as output:
                output.write(content)
    return sorted(path for path in blobs if path.suffix == ".java")


@contextmanager
def snapshot(root: Path, scope: str, deep: bool, files=(), *, config=None):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("expected a project directory")
    root = root.resolve()
    if scope == "staged":
        targets = _changes(root, staged=True)
        with TemporaryDirectory(prefix="bounded-model-index-") as temp:
            dest = Path(temp)
            try:
                sources = _materialize(root, dest, targets, deep, config)
            except OSError as error:
                raise ValueError("cannot materialize Git index") from error
            yield Snapshot(dest, sorted(targets), sources)
        return

    if scope == "full":
        targets = set(_production(root))
    elif scope == "changed":
        targets = {path for path in _changes(root, staged=False) if _regular(root, path)}
    elif scope == "files":
        targets = {_relative(Path(name)) for name in files}
        for path in targets:
            if not _supported(path) or not _regular(root, path):
                raise ValueError(f"expected an existing Java file or pom.xml: {path}")
    else:
        raise ValueError("unknown project scope")
    context = targets
    if deep and scope != "full":
        context = targets.union(_production(root))
    yield Snapshot(root, sorted(targets), sorted(p for p in context if p.suffix == ".java"))
