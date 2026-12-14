"""Validate a small, dependency-free YAML mapping at the project boundary."""

from pathlib import Path

ERROR, WARNING, REVIEW, INFO = "ERROR", "WARNING", "REVIEW", "INFO"
SEVERITY = {
    **{f"DDD{n:03}": ERROR for n in (1, 2, 3, 4, 5, 6, 15, 16, 17, 18, 19, 25)},
    **{f"DDD{n:03}": WARNING for n in (*range(7, 13), 14, 21, 22, 23, 26)},
    **{f"DDD{n:03}": REVIEW for n in (20, 24, 27, 28)},
    "DDD013": INFO,
}
LEVELS = (ERROR, WARNING, REVIEW, INFO)
CHOICES = {
    "architecture.bootstrapModule": ("none", "interfaces"),
    "architecture.persistence": ("separate", "jpa-mapped"),
    "architecture.rpc": ("independent",),
    "application.commandQuery": ("all", "business-use-case"),
    "naming.businessVariable": ("full-type-name", "descriptive"),
    "naming.repositoryVariable": ("full-type-name", "descriptive"),
    "checks.mode": ("full", "incremental"),
    "checks.severity": ("error", "warning"),
}
FLAGS = {
    "domain.allowJpaMapping", "domain.allowSpringService", "domain.allowRepositoryImplementation",
    "rpc.allowDomainEnum", "rpc.allowDomainErrorCode", "rpc.allowValueObject",
    "rpc.allowAggregateMutation", "rpc.allowRepositoryAccess", "application.allowSingleTechnicalParameter",
}
CONFIG = ".bounded-model.yaml"
BASELINE = ".bounded-model-baseline.json"


def load_policy(path):
    if path is None:
        return {}
    raw = {}
    section = None
    sections = {key.split(".")[0] for key in (*CHOICES, *FLAGS)} | {"rules"}
    seen = set()
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.split("#", 1)[0].rstrip()
        if not line:
            continue
        message = f"{path}:{number}: invalid or duplicate setting"
        if line.startswith("  ") and section:
            key, sep, value = line[2:].partition(":")
            key = f"{section}.{key}"
        else:
            key, sep, value = line.partition(":")
            section = None
        if not sep or key in seen:
            raise ValueError(message)
        seen.add(key)
        value = value.strip()
        if key in sections and not value:
            section = key
            continue
        if value[:1] in ("'", '"') and len(value) > 1 and value[0] == value[-1]:
            value = value[1:-1]
        if key == "version" and value == "1":
            continue
        if key in FLAGS and value in ("false", "true"):
            raw[key] = value == "true"
        elif key in CHOICES and value in CHOICES[key]:
            raw[key] = value
        elif key.startswith("rules.") and key[6:] in SEVERITY and value.upper() in LEVELS:
            raw[key] = value.upper()
        else:
            raise ValueError(message)
    if "version" not in seen:
        raise ValueError(f"{path}: expected version: 1")
    if "architecture.persistence" in raw:
        mapped = raw["architecture.persistence"] == "jpa-mapped"
        if raw.get("domain.allowJpaMapping", mapped) != mapped:
            raise ValueError("conflicting JPA settings")
        raw["domain.allowJpaMapping"] = mapped
    return raw


def java_flags(policy):
    flags = {k for k in FLAGS if policy.get(k)}
    for key in ("naming.repositoryVariable", "naming.businessVariable"):
        if policy.get(key) == "descriptive":
            flags.add(key)
    if policy.get("application.commandQuery") == "all":
        flags.discard("application.allowSingleTechnicalParameter")
    return sorted(flags)
