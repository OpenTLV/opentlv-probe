# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Inspect the release-scoped layout before selecting either collection."""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from .canonical import canonicalize
from .model import Defect
from .paths import OutsideSnapshot, snapshot_path
from .strictjson import JsonValue, StrictJsonError, parse

SCHEMA = "urn:opentlv:corpus:schema:"
FORMAT = re.compile(r"urn:opentlv:corpus:standard:([a-z]+)")
_GUIDANCE = "Use a complete release-scoped snapshot or the toolchain pinned for this input."


@dataclass
class SnapshotInputs:
    root: Path
    data: dict[str, bytes] = field(default_factory=dict)

    def read(self, relative: str) -> bytes:
        if relative not in self.data:
            self.data[relative] = snapshot_path(self.root, relative).read_bytes()
        return self.data[relative]

    @cached_property
    def hashes(self) -> dict[str, str]:
        return {name: hashlib.sha256(data).hexdigest() for name, data in sorted(self.data.items())}

    @cached_property
    def content(self) -> str:
        manifest = canonicalize(dict(self.hashes))
        return hashlib.sha256(manifest.encode("utf-8")).hexdigest()

    @cached_property
    def source(self) -> dict[str, JsonValue]:
        """Annotate captured bytes only when they match the commit's input blobs."""
        record: dict[str, JsonValue] = {"sha256": self.content, "commit": None, "release": None}
        if not (self.root / ".git").exists():
            return record

        def git(*args: str) -> bytes:
            return subprocess.check_output(
                ["git", "--no-replace-objects", "-C", str(self.root), *args],
                stderr=subprocess.DEVNULL, timeout=5,
            )

        try:
            commit = git("rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
            tree = git("ls-tree", "-r", "-z", commit)
            blobs = {}
            for entry in tree.split(b"\0"):
                if not entry:
                    continue
                metadata, path = entry.split(b"\t", 1)
                name = path.decode("utf-8", "surrogateescape")
                if name in self.data or name.startswith("schemas/") or re.fullmatch(r"[^/]+/cases/[^/]+", name):
                    blobs[name] = metadata.split()[-1].decode("ascii")
            algorithm = "sha1" if len(commit) == 40 else "sha256"
            captured = {
                name: hashlib.new(algorithm, f"blob {len(data)}\0".encode() + data).hexdigest()
                for name, data in self.data.items()
            }
            if blobs == captured:
                record["commit"] = commit
                tags = git("tag", "--points-at", commit).decode("utf-8").splitlines()
                record["release"] = next((tag for tag in sorted(tags) if re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag)), None)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return record


def inspect_layout(inputs: SnapshotInputs) -> list[Defect]:
    defects: list[Defect] = []

    def finding(path: str, code: str, detail: str) -> None:
        defects.append(Defect(path, code, f"{detail}. {_GUIDANCE}"))

    def document(path: str) -> dict:
        try:
            value = parse(inputs.read(path))
        except (OSError, OutsideSnapshot, StrictJsonError) as error:
            finding(path, getattr(error, "code", "snapshot.missing"), str(error))
            return {}
        return value if isinstance(value, dict) else {}

    def identity(path: str, value: object, expected: str) -> None:
        if value != expected:
            numbered = isinstance(value, str) and re.search(r":[0-9]+$", value)
            code = "snapshot.numbered-identity" if numbered else "snapshot.identity-mismatch"
            finding(path, code, f"found {value!r}, expected {expected!r}")

    def entries(directory: str, optional: bool = False) -> list[str]:
        try:
            return sorted(item.name for item in snapshot_path(inputs.root, directory, directory=True).iterdir())
        except FileNotFoundError:
            if not optional:
                finding(directory, "snapshot.missing", "directory is missing")
        except (OSError, OutsideSnapshot) as error:
            finding(directory, getattr(error, "code", "snapshot.unreadable"), str(error))
        return []

    registry = document("registry.json")
    if defects:
        return defects
    identity("registry.json", registry.get("schema"), SCHEMA + "registry")
    formats = set()
    for entry in registry.get("standards", []) if isinstance(registry.get("standards"), list) else []:
        if not isinstance(entry, dict):
            continue
        ref = entry.get("ref")
        match = FORMAT.fullmatch(ref) if isinstance(ref, str) else None
        if not match:
            identity("registry.json", ref, FORMAT.pattern)
            continue
        formats.add(match[1])
        identity("registry.json", entry.get("payload_schema"), SCHEMA + match[1])

    namespaces = registry.get("namespaces")
    for namespace in namespaces if isinstance(namespaces, list) else []:
        standards = namespace.get("standards") if isinstance(namespace, dict) else None
        for standard in standards if isinstance(standards, list) else []:
            ref = standard.get("ref") if isinstance(standard, dict) else None
            if isinstance(ref, str) and not FORMAT.fullmatch(ref):
                identity("registry.json", ref, FORMAT.pattern)

    schemas = {f"{kind}.schema.json": SCHEMA + kind for kind in {"registry", "lifecycle", "case"} | formats}
    actual = set(entries("schemas"))
    for name in sorted(actual.symmetric_difference(schemas)):
        finding(f"schemas/{name}", "snapshot.schema-files", "unexpected file" if name in actual else "required file is missing")
    for name in sorted(actual.intersection(schemas)):
        path = f"schemas/{name}"
        identity(path, document(path).get("$id"), schemas[name])
    for path in ("lifecycle.json", "examples/lifecycle.json"):
        identity(path, document(path).get("schema"), SCHEMA + "lifecycle")
    # A removed format may still have a case directory in a mixed checkout.
    directories = {"examples/cases"} | {f"{name}/cases" for name in formats}
    try:
        children = sorted(inputs.root.iterdir())
    except OSError as error:
        finding(".", "snapshot.unreadable", str(error))
        return defects
    for child in children:
        directory = f"{child.name}/cases"
        if directory in directories or not child.name.isalpha():
            continue
        try:
            snapshot_path(inputs.root, directory, directory=True)
        except (FileNotFoundError, OutsideSnapshot):
            continue
        except OSError as error:
            finding(directory, "snapshot.unreadable", str(error))
            continue
        finding(directory, "snapshot.unregistered-format", f"no registry entry for {child.name!r}")
    for directory in sorted(directories):
        for name in entries(directory, optional=True):
            path = f"{directory}/{name}"
            if not name.endswith(".json"):
                finding(path, "case.path", "unexpected entry in cases directory")
                continue
            case = document(path)
            identity(path, case.get("schema"), SCHEMA + "case")
            normative = case.get("normative")
            standard = normative.get("standard") if isinstance(normative, dict) else None
            if isinstance(standard, dict):
                ref = standard.get("ref")
                if isinstance(ref, str) and not FORMAT.fullmatch(ref):
                    identity(path, ref, FORMAT.pattern)
    return defects
