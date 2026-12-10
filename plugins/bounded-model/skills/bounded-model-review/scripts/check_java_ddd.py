#!/usr/bin/env python3
"""Check selected Java sources for record declarations and layer dependencies."""

import argparse
from pathlib import Path
import re
import sys

IDENTIFIER = r"(?:[^\W\d]|[$])[\w$]*"
QUALIFIED_NAME = rf"{IDENTIFIER}(?:\s*\.\s*{IDENTIFIER})+"
PACKAGE = re.compile(rf"\bpackage\s+({IDENTIFIER}(?:\s*\.\s*{IDENTIFIER})*)\s*;")
RECORD = re.compile(rf"(?<![\w$])record\s+({IDENTIFIER})\s*[(<]")
REFERENCE = re.compile(rf"(?<![\w$.]){QUALIFIED_NAME}")
NON_CODE = re.compile(
    r'//[^\n]*|/\*.*?\*/|"""(?:\\.|(?!""").)*"""'
    r"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""",
    re.DOTALL,
)

RPC_PROTOCOLS = ("io.grpc", "com.google.protobuf")
DOMAIN_FRAMEWORKS = (
    "org.springframework",
    "jakarta.persistence",
    "javax.persistence",
    "jakarta.validation",
    "javax.validation",
    "io.swagger",
    "org.hibernate",
    "org.mybatis",
    "org.apache.ibatis",
    "org.apache.kafka",
    "redis.clients",
    "io.lettuce",
    "org.redisson",
    "java.net.http",
    "jakarta.servlet",
    "javax.servlet",
    "jakarta.ws.rs",
    "javax.ws.rs",
    *RPC_PROTOCOLS,
)
ADAPTER_LAYERS = ("infrastructure", "interfaces", "rpc")


def has_prefix(name, prefix):
    return name == prefix or name.startswith(prefix + ".")


def layer_boundary(package, layer):
    segments = package.split(".")
    if layer not in segments:
        return None
    return ".".join(segments[:segments.index(layer) + 1])


def domain_boundary(package, configured):
    if not configured:
        return layer_boundary(package, "domain")
    matches = [prefix for prefix in configured if has_prefix(package, prefix)]
    return max(matches, key=len) if matches else None


def violations(source, configured):
    # Preserve source offsets and line numbers while removing comments and literals.
    code = NON_CODE.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), source)
    for match in RECORD.finditer(code):
        yield match.start(), "DDD001", f"Java record declaration: {match[1]}"

    package_match = PACKAGE.search(code)
    if package_match is None:
        return
    package = re.sub(r"\s+", "", package_match[1])
    domain = domain_boundary(package, configured)
    application = layer_boundary(package, "application")
    if domain:
        boundary = domain
        blocked_layers = ("application", *ADAPTER_LAYERS)
        blocked_frameworks = DOMAIN_FRAMEWORKS
        rule, layer = "DDD002", "domain"
    elif application:
        boundary = application
        blocked_layers = ADAPTER_LAYERS
        blocked_frameworks = RPC_PROTOCOLS
        rule, layer = "DDD003", "application"
    else:
        return

    context, _, _ = boundary.rpartition(".")
    outer_packages = tuple(
        f"{context}.{blocked}" if context else blocked for blocked in blocked_layers
    )
    blocked_prefixes = (*blocked_frameworks, *outer_packages)
    for match in REFERENCE.finditer(code, package_match.end()):
        name = re.sub(r"\s+", "", match[0])
        if any(has_prefix(name, prefix) for prefix in blocked_prefixes):
            yield match.start(), rule, f"{layer} dependency: {name}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--domain-package", action="append", default=[], metavar="PREFIX",
        help="use this domain package prefix instead of default domain-segment detection",
    )
    parser.add_argument("files", type=Path, nargs="+", metavar="FILE.java")
    args = parser.parse_args()
    package_name = re.compile(rf"{IDENTIFIER}(?:\.{IDENTIFIER})*")
    for prefix in args.domain_package:
        if not package_name.fullmatch(prefix):
            parser.error(f"invalid Java package prefix: {prefix}")

    failed = False
    found = False
    for path in dict.fromkeys(args.files):
        try:
            if path.suffix != ".java":
                raise ValueError("expected a Java source file")
            source = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError, ValueError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed = True
            continue

        for offset, rule, detail in sorted(violations(source, args.domain_package)):
            line = source.count("\n", 0, offset) + 1
            print(f"{path}:{line}: {rule}: {detail}")
            found = True

    if failed:
        return 2
    return int(found)


if __name__ == "__main__":
    sys.exit(main())
