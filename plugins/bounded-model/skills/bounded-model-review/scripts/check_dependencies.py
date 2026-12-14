"""Check declared Maven modules and share layer directions with the Java scanner."""

import re
from xml.parsers import expat


# Wiring modules and third-party artifacts outside this naming convention are unknown.
ALLOWED = {
    "domain": set(),
    "application": {"domain"},
    "infrastructure": {"domain", "application", "rpc-api", "rpc-client", "rpc"},
    "interfaces": {"application"},
    "rpc-api": set(),
    "rpc-server": {"rpc-api", "application"},
    "rpc-client": {"rpc-api"},
    "rpc": {"application", "rpc-api", "rpc-server", "rpc-client"},
}
MODULE = re.compile(r"([\w.][\w.-]*)-(" + "|".join(ALLOWED) + r")")


def forbidden_dependency(layer, target_layer):
    """Check directions between known, distinct layers; skip unknown roles."""
    if layer not in ALLOWED or target_layer not in ALLOWED or layer == target_layer:
        return False
    return target_layer not in ALLOWED[layer]


def _read_pom(source):
    """Read only direct declarations, preserving artifactId source locations."""
    parser = expat.ParserCreate(namespace_separator="}")
    line_starts = [0] + [m.end() for m in re.finditer(r"\r\n?|\n", source)]
    dependency_path = ["project", "dependencies", "dependency"]
    project_id = ""
    dependencies = []
    path = []
    text = []

    def start(name, _attrs):
        path.append(name.rsplit("}", 1)[-1])
        text.clear()
        if path[0] != "project":
            raise ValueError("expected Maven <project> root")
        if path == dependency_path:
            dependencies.append({})
        elif path == dependency_path + ["artifactId"]:
            start_line = line_starts[parser.CurrentLineNumber - 1]
            dependencies[-1]["offset"] = start_line + parser.CurrentColumnNumber

    def end(_name):
        nonlocal project_id
        if path == ["project", "artifactId"]:
            project_id = "".join(text).strip()
        elif path[:-1] == dependency_path and path[-1] in {"artifactId", "scope"}:
            dependencies[-1][path[-1]] = "".join(text).strip()
        path.pop()

    def reject_doctype(*_args):
        raise ValueError("DOCTYPE is not supported in pom.xml")

    parser.StartDoctypeDeclHandler = reject_doctype
    parser.StartElementHandler = start
    parser.CharacterDataHandler = text.append
    parser.EndElementHandler = end
    try:
        parser.Parse(source, True)
    except expat.ExpatError as error:
        raise ValueError(f"invalid pom.xml: {error}") from error
    return project_id, dependencies


def pom_violations(source, disabled=(), bootstrap=None, edges=None, parsed=None):
    """Yield (character offset, rule, detail) for explicit production dependencies."""
    artifact, dependencies = parsed or _read_pom(source)
    module = MODULE.fullmatch(artifact)
    if not module:
        return
    service, layer = module.groups()
    for dependency in dependencies:
        if dependency.get("scope", "compile") not in {"compile", "provided", "runtime", "system"}:
            continue
        target = dependency.get("artifactId", "")
        match = MODULE.fullmatch(target)
        if not match:
            continue
        target_service, target_layer = match.groups()
        scope = dependency.get("scope", "compile")
        if edges is not None:
            edges.append({"from": artifact, "to": target, "scope": scope,
                          "line": source.count("\n", 0, dependency["offset"]) + 1})
        if (bootstrap == layer == "interfaces" and scope == "runtime"
                and service == target_service and target_layer in {"infrastructure", "rpc-server"}):
            continue
        # A server implements its own contract. Clients may use a remote contract.
        foreign_server_contract = (
            layer == "rpc-server" and target_layer in {"rpc-api", "application"}
            and target_service != service
        )
        if forbidden_dependency(layer, target_layer) or foreign_server_contract:
            rule = "DDD006" if layer.startswith("rpc") else "DDD005"
            if rule in disabled:
                continue
            yield dependency["offset"], rule, f"Maven dependency: {artifact} -> {target}"
