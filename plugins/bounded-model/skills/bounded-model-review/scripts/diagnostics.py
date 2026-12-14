"""Diagnostic identity, acknowledged occurrences and human-readable grouping."""

from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from policy import LEVELS


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    symbol: str
    detail: str
    severity: str

    @property
    def fingerprint(self):
        return digest([self.path, self.rule, self.severity, self.symbol, self.detail])

    def group_key(self):
        if self.rule in {"DDD002", "DDD015"} and any(prefix in self.detail for prefix in
                ("jakarta.persistence.", "javax.persistence.", "org.hibernate.")):
            return self.path, "persistence"
        return self.path, self.rule

    def export(self):
        item = {**asdict(self), "fingerprint": self.fingerprint}
        if self.rule in {"DDD020", "DDD025"}:
            item["chain"] = self.detail.partition(": ")[2].split(" -> ")
        return item


def groups(rows):
    grouped = {}
    for index, row in enumerate(rows):
        key = row.group_key()
        if key not in grouped:
            grouped[key] = dict(path=row.path, kind=key[1], items=[], severity=row.severity)
        group = grouped[key]
        group["items"].append(index)
        group["severity"] = min(group["severity"], row.severity, key=LEVELS.index)
    return list(grouped.values())


def write_artifact(path, text):
    if path.is_symlink():
        raise ValueError(f"refusing symbolic output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _load(path):
    if path.is_symlink():
        raise ValueError(f"refusing symbolic baseline: {path}")
    if not path.exists():
        return {}
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("entries"), dict):
        raise ValueError(f"invalid baseline: {path}")
    for key, count in data["entries"].items():
        if (not isinstance(key, str) or len(key) != 64 or any(c not in "0123456789abcdef" for c in key)
                or type(count) is not int or count < 1):
            raise ValueError(f"invalid baseline entry: {path}")
    return data


def save_baseline(path, rows, mode, policy_id):
    _load(path)
    data = {"schema": 1, "mode": mode, "policy": policy_id,
            "entries": Counter(r.fingerprint for r in rows)}
    write_artifact(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def unsuppressed(path, rows, mode, policy_id):
    data = _load(path)
    if not data:
        return rows
    if data.get("mode") != mode or data.get("policy") != policy_id:
        raise ValueError("baseline mode or policy differs. Use --no-baseline to inspect all findings")
    counts = Counter(data["entries"])
    remaining = []
    for row in rows:
        key = row.fingerprint
        if counts[key]:
            counts[key] -= 1
        else:
            remaining.append(row)
    return remaining
