"""Generate a Java DDD reactor from the bundled Layerforge template."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from check_java_ddd import validate_graph
from policy import CONFIG


HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets/java-ddd"
DEFAULT_GROUP = "com.semanta.cloud"
DEFAULT_VERSION = "1.0.0"
MODULES = ("domain", "application", "infrastructure", "interfaces", "rpc")
RESERVED = frozenset("""
abstract assert boolean break byte case catch char class const continue default do double
else enum extends false final finally float for goto if implements import instanceof int
interface long native new null package private protected public return short static strictfp
super switch synchronized this throw throws transient true try void volatile while _
""".split())


def arguments(argv):
    parser = argparse.ArgumentParser(prog="bounded-model init", description=__doc__)
    parser.add_argument("name", help="Java 项目名，如 catalog")
    parser.add_argument("parent", nargs="?", type=Path, default=Path.cwd(), help="目标父目录，默认当前目录")
    parser.add_argument("--group-id", help=f"Java 包前缀与 Maven groupId，默认 {DEFAULT_GROUP}")
    parser.add_argument("--project-version", help=f"Maven 项目版本，默认 {DEFAULT_VERSION}")
    parser.add_argument("--dry-run", action="store_true", help="预览将要补齐的文件，不写入或构建")
    parser.add_argument("--verify", action="store_true", help="生成后检查架构并在项目目录执行 mvn verify")
    parser.add_argument("--offline", action="store_true", help="使用本地 Maven 缓存验证，需配合 --verify")
    parser.add_argument("--graph", nargs="?", const=True, type=Path, metavar="FILE",
                        help="输出离线总览，默认写入项目内的 target/architecture.html")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-z][a-z0-9]*", args.name) or args.name in RESERVED:
        parser.error("项目名须以小写字母开头，仅含小写字母和数字，不能是 Java 保留字")
    if args.offline and not args.verify:
        parser.error("--offline 需配合 --verify")
    return args


def check_path(path, directory):
    if path.is_symlink() or path.exists() and not (path.is_dir() if directory else path.is_file()):
        raise ValueError(f"路径冲突，不能写入 {path}")


def coordinates(project, args):
    pom = project / "pom.xml"
    check_path(pom, False)
    existing = {}
    if pom.is_file():
        try:
            root = ElementTree.parse(pom).getroot()
        except ElementTree.ParseError as exc:
            raise ValueError(f"根 POM 无法解析，未修改项目 {pom}") from exc
        for key in ("groupId", "artifactId", "version"):
            value = root.findtext("{*}" + key, "").strip()
            if value:
                existing[key] = value
        modules = {child.text.strip() for child in root.findall("{*}modules/{*}module") if child.text}
        expected = {f"{args.name}-{layer}" for layer in MODULES}
        if (root.tag.split("}")[-1] != "project" or existing.get("artifactId") != args.name
                or root.findtext("{*}packaging", "").strip() != "pom"
                or not expected.issubset(modules) or len(existing) != 3):
            raise ValueError(f"已有根 POM 与脚手架不兼容，未修改项目 {pom}")
    group = existing.get("groupId", DEFAULT_GROUP) if args.group_id is None else args.group_id
    version = existing.get("version", DEFAULT_VERSION) if args.project_version is None else args.project_version
    if any(not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", part) or part in RESERVED for part in group.split(".")):
        raise ValueError("groupId 必须由可用作 Java 包名的标识符组成")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", version):
        raise ValueError("需提供具体的 Maven 项目版本")
    if existing.get("groupId", group) != group or existing.get("version", version) != version:
        raise ValueError("已有根 POM 的 groupId 或版本不同，无法混合生成")
    return group, version


def render(project, group, version):
    values = {"@name@": project.name, "@groupId@": group, "@version@": version,
              "@packagePath@": group.replace(".", "/") + "/" + project.name}

    def fill(text):
        for key, value in values.items():
            text = text.replace(key, value)
        return text

    files = {}
    for template in sorted(ASSETS.rglob("*.tpl")):
        name = fill(template.relative_to(ASSETS).with_suffix("").as_posix())
        files[Path(name)] = fill(template.read_text(encoding="utf-8"))
    for directory in (ASSETS / "directories.txt").read_text(encoding="utf-8").splitlines():
        files[Path(fill(directory)) / ".gitkeep"] = ""
    platform = project.parent
    if not ((platform / ".agents/skills/bounded-model/SKILL.md").is_file() and (platform / CONFIG).is_file()):
        files[Path(CONFIG)] = (ASSETS / "policy.yaml").read_text(encoding="utf-8")
    if sum(p.name == "pom.xml" for p in files) != 9:
        raise ValueError("Java DDD 模板缺少 Maven 模块")
    return files


def plan(project, files):
    missing = {}
    for relative, body in files.items():
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"非法模板路径 {relative}")
        target = project / relative
        for parent in reversed(relative.parents):
            check_path(project / parent, True)
        check_path(target, False)
        if target.exists():
            continue
        if target.name == ".gitkeep" and target.parent.is_dir() and any(target.parent.iterdir()):
            continue
        missing[relative] = body
    return missing


def merge(project, missing):
    if not missing:
        return 0
    project.parent.mkdir(parents=True, exist_ok=True)
    created = 0
    with TemporaryDirectory(prefix=".bounded-model-", dir=project.parent) as tmp:
        for rel, body in missing.items():
            target = project / rel
            staged = Path(tmp) / rel
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(body, encoding="utf-8")
            target.parent.mkdir(parents=True, exist_ok=True)
            for parent in reversed(rel.parents):
                check_path(project / parent, True)
            if target.name == ".gitkeep" and any(target.parent.iterdir()):
                continue
            try:
                os.link(staged, target)
                created += 1
            except FileExistsError:
                check_path(target, False)
    return created


def main(argv, cli):
    args = arguments(argv)
    parent = args.parent.expanduser().resolve()
    check_path(parent, True)
    project = parent / args.name
    check_path(project, True)
    graph = args.graph
    if graph is True:
        check_path(project / "target", True)
        graph = project / "target/architecture.html"
    if graph:
        validate_graph(graph)
    group, version = coordinates(project, args)
    files = render(project, group, version)
    missing = plan(project, files)
    print(f"Java DDD · {group}:{args.name}:{version} · {project}", flush=True)
    if args.dry_run:
        print(f"预览 · 待新增 {len(missing)} 个文件")
        for relative in sorted(missing):
            print(f"+ {relative}")
        return 0
    if args.verify and not shutil.which("mvn"):
        raise ValueError("--verify 需要可用的 Maven 和 JDK 21")
    created = merge(project, missing)
    print(f"生成完成 · 新增 {created} · 保留或跳过 {len(files) - created} · 9 个 POM", flush=True)
    if not (args.graph or args.verify):
        return 0
    command = [sys.executable, "-B", str(cli), "overview", "--root", str(project)]
    if graph:
        command.extend(["--graph", str(graph)])
    status = subprocess.run(command).returncode
    if status or not args.verify:
        return status
    print("验证 · mvn verify", flush=True)
    mvn = ["mvn", "-B", "-ntp"]
    if args.offline:
        mvn.append("-o")
    return subprocess.run([*mvn, "verify"], cwd=project).returncode
