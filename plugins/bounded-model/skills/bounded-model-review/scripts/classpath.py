"""Resolve project dependencies only. Never run a project's Maven wrapper or lifecycle."""

import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import is_zipfile

TIMEOUT = 90
PLUGIN = "org.apache.maven.plugins:maven-dependency-plugin"
OUTPUT = "dependencies.txt"


def _entries(root, value, wildcard=False):
    for index, item in enumerate(value.split(os.pathsep), 1):
        if not item or not item.isprintable():
            raise ValueError(f"empty or invalid classpath entry {index}")
        path = root / Path(item).expanduser()
        if wildcard and path.name == "*" and path.parent.is_dir():
            files = sorted(p for p in path.parent.iterdir() if p.is_file() and p.suffix.lower() == ".jar")
            if not files:
                raise ValueError(f"classpath wildcard {index} matched no jars")
        else:
            files = [path]
        for entry in files:
            resolved = entry.resolve()
            if os.pathsep in str(resolved) or not str(resolved).isprintable():
                raise ValueError(f"unsupported classpath path at entry {index}")
            if resolved.is_dir() or (resolved.is_file() and resolved.suffix.lower() == ".jar"
                                     and is_zipfile(resolved)):
                yield resolved
            else:
                raise ValueError(f"classpath entry {index} requires an existing directory or valid jar")


def _stage(root, stage, repository):
    """Generate a dependency-only reactor. Keep each module's output in its own directory."""
    modules = []
    staged = {}

    def copy(source, *, reactor_module):
        folder = staged.get(source)
        if folder is None:
            if not source.is_file():
                raise ValueError("missing Maven module or parent POM in project or offline repository")
            folder = stage / str(len(staged))
            folder.mkdir()
            staged[source] = folder
        elif not reactor_module:
            return folder
        elif folder in modules:
            raise ValueError("duplicate or cyclic Maven module")
        if reactor_module:
            modules.append(folder)
        pom = ET.parse(source).getroot()
        for node in pom.iter():
            node.tag = node.tag.split("}")[-1]
        if pom.tag != "project":
            raise ValueError("invalid Maven project POM")
        for section in [pom, *pom.findall("profiles/profile")]:
            for node in list(section):
                if node.tag in {"build", "reporting", "repositories", "pluginRepositories"}:
                    section.remove(node)
            if section.find("activation/file") is not None and any(
                    section.find(k) is not None for k in ("properties", "dependencies", "dependencyManagement")):
                raise ValueError("file-activated Maven dependencies require --classpath")
            if section is not pom and section.find("modules") is not None:
                raise ValueError("profile-dependent Maven modules require --classpath")
            for prop in section.findall("properties/*"):
                if prop.tag.startswith(("mdep.", "include", "exclude")) or prop.tag in {
                    "markersDirectory", "classifier", "type", "outputEncoding"
                }:
                    raise ValueError("dependency plugin overrides require --classpath")
        parent = pom.find("parent")
        if parent is not None:
            relative = parent.find("relativePath")
            if relative is None:
                relative = ET.SubElement(parent, "relativePath")
                relative.text = "../pom.xml"
            local = (source.parent / (relative.text or "")).resolve()
            if local.is_dir():
                local = (local / "pom.xml").resolve()
            if not relative.text or not local.is_relative_to(root) or not local.is_file():
                group, artifact, version = (parent.findtext(k, "").strip()
                                            for k in ("groupId", "artifactId", "version"))
                if not all(re.fullmatch(r"[\w-][\w.-]*", x) for x in (group, artifact, version)):
                    raise ValueError("dynamic external parent requires --classpath")
                local = repository / group.replace(".", "/") / artifact / version / f"{artifact}-{version}.pom"
            relative.text = "../" + copy(local, reactor_module=False).name + "/pom.xml"
        for child in pom.findall("modules/module"):
            if not reactor_module:
                pom.find("modules").remove(child)
                continue
            target = (source.parent / (child.text or "").strip()).resolve()
            if target.is_dir():
                target = (target / "pom.xml").resolve()
            if not target.is_relative_to(root) or target.name != "pom.xml":
                raise ValueError("Maven modules must have a pom.xml inside the project")
            child.text = "../" + copy(target, reactor_module=True).name
        ET.ElementTree(pom).write(folder / "pom.xml", encoding="utf-8")
        return folder

    first = (root / "pom.xml").resolve()
    if not first.is_relative_to(root) or not first.is_file():
        raise ValueError("--maven-classpath requires pom.xml in the project root")
    copy(first, reactor_module=True)
    return modules


def _maven(root):
    binary = shutil.which("mvn")
    if not binary:
        raise ValueError("--maven-classpath requires mvn on PATH")
    binary = Path(binary).resolve()
    if binary.is_relative_to(root):
        raise ValueError("refusing to run project-local Maven executable")
    repository = Path.home() / ".m2/repository"
    plugins = repository / "org/apache/maven/plugins/maven-dependency-plugin"
    versions = [p.name for p in plugins.glob("3.*") if re.fullmatch(r"3\.\d+\.\d+", p.name)
                and (p / f"maven-dependency-plugin-{p.name}.jar").is_file()]
    version = max(versions, key=lambda v: tuple(map(int, v.split("."))), default="3.8.1")
    with TemporaryDirectory(prefix="bounded-model-maven-") as tmp:
        modules = _stage(root, Path(tmp), repository)
        env = {k: os.environ[k] for k in ("PATH", "HOME", "JAVA_HOME", "SystemRoot") if k in os.environ}
        env["MAVEN_SKIP_RC"] = "true"
        cmd = [str(binary), "-o", "-B", "-q", f"{PLUGIN}:{version}:build-classpath",
               f"-Dmdep.outputFile={OUTPUT}", "-DoutputEncoding=UTF-8"]
        try:
            run = subprocess.run(cmd, cwd=modules[0], env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise ValueError(f"offline Maven classpath timed out after {TIMEOUT}s") from None
        if run.returncode:
            reason = "project model or offline dependency resolution failed"
            if b"PluginResolutionException" in run.stdout:
                reason = f"dependency plugin {version} or its dependencies unavailable offline"
            elif b"DependencyResolutionException" in run.stdout:
                reason = "project dependencies unavailable offline, including possible reactor artifacts"
            raise ValueError(f"offline Maven failed ({run.returncode}): {reason}. Supply --classpath")
        for folder in modules:
            output = folder / OUTPUT
            if not output.is_file():
                raise ValueError("offline Maven did not emit classpath for every module")
            value = output.read_text(encoding="utf-8").rstrip("\r\n")
            if value:
                for path in _entries(folder, value):
                    if path.is_relative_to(Path(tmp).resolve()):
                        raise ValueError("unbuilt Maven reactor dependency requires --classpath")
                    yield path


def resolve_classpath(root: Path, explicit: str, maven: bool, *, explicit_root=None) -> list[Path]:
    """Return explicit entries first, then offline Maven dependencies in module order."""
    try:
        root = root.resolve()
        paths = list(_entries(explicit_root or root, explicit, wildcard=True)) if explicit else []
        if maven:
            paths.extend(_maven(root))
        return list(dict.fromkeys(paths))
    except (OSError, RuntimeError, UnicodeError, LookupError, ET.ParseError) as exc:
        raise ValueError(f"cannot read classpath or Maven project ({type(exc).__name__})") from None
