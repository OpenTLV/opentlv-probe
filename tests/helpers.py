# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Shared fixtures: the pinned Corpus snapshot and editable copies of it."""

from __future__ import annotations

import copy
import json
import os
import shutil
import sysconfig
import tempfile
import unittest
from pathlib import Path
from typing import Any

from opentlv_probe import file_digest

CORPUS_REVISION = "07e8541618ca216a83d4c7d995eadf5e58291cbb"
SNAPSHOT = Path(os.environ.get("OPENTLV_CORPUS", Path(__file__).resolve().parents[2] / "opentlv-corpus")).resolve()
"""The external Corpus checkout used by the tests, see data/README.md."""
INSTALLED_CLI = Path(sysconfig.get_path("scripts")) / ("opentlv-probe.exe" if os.name == "nt" else "opentlv-probe")
"""The console script that the installation of Probe provides."""

# Definition digests published in the digest vectors of the universal test
# case contract. They are expected values, never computed by Probe.
DIGEST_COMPLETE = "sha256:d9b1d4f77ae609c1ceea8e298c9ebc2818bb70b788bd15b83cfb82269d33febe"
DIGEST_CLAUSE_REMOVED = "sha256:3709db8a51e8ef7ebcc3a14be0bfb4845fe77ce71efcfb54b3dd63c2ed177f2d"
DIGEST_SUBJECT_CHANGED = "sha256:e2b7955c2fc270d74d2657d4541657ad37228cfb0b76532d39ad35a355d8d4e9"
DIGEST_EXAMPLE_2 = "sha256:0ee7d06e6e6200492a9756e47f6d579c07c595036a3d5eb3f55a48f68960138b"
DIGEST_EXAMPLE_3 = "sha256:18cb32c903251a2020432e4adecd12b8d856b8f7502fe78514b1ec678ef906fe"

EXAMPLE_1 = "examples/cases/example.case.000001.json"
EXAMPLE_2 = "examples/cases/example.case.000002.json"
EXAMPLE_3 = "examples/cases/example.case.000003.json"
EXAMPLE_LOG = "examples/lifecycle.json"
CONFORMANCE_LOG = "lifecycle.json"
REGISTRY = "registry.json"

DEMO_REF = "urn:opentlv:corpus:standard:demo:1"
DEMO_SCHEMA = "urn:opentlv:corpus:schema:demo:1"
SEQUENCE = {"operation": "decode", "strictness": "strict", "view": "sequence"}
FIRST = {"operation": "decode", "strictness": "strict", "view": "first"}


class SnapshotCopy:
    """A temporary snapshot with the pinned schemas, registry, logs, and examples.

    `owner` is a test, which removes the copy after the test, or a test
    class, which removes it after all tests of the class.
    """

    def __init__(self, owner: unittest.TestCase | type[unittest.TestCase]) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-snapshot-")
        if isinstance(owner, unittest.TestCase):
            owner.addCleanup(directory.cleanup)
        else:
            owner.addClassCleanup(directory.cleanup)
        self.root = Path(directory.name) / "corpus"
        # Copy only the inputs a synthetic snapshot needs from the checkout.
        self.root.mkdir()
        for name in (REGISTRY, CONFORMANCE_LOG, EXAMPLE_LOG):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SNAPSHOT / name, target)
        for directory_name in ("schemas", "examples/cases"):
            shutil.copytree(SNAPSHOT / directory_name, self.root / directory_name)

    def path(self, relative: str) -> Path:
        return self.root / relative

    def read(self, relative: str) -> Any:
        return json.loads(self.path(relative).read_text(encoding="utf-8"))

    def write(self, relative: str, value: Any, *, compact: bool = False) -> None:
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        if compact:
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        path.write_bytes(text.encode("utf-8"))

    def write_bytes(self, relative: str, data: bytes) -> None:
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def append_event(self, relative: str, **members: Any) -> None:
        log = self.read(relative)
        event = {"seq": len(log["events"]) + 1}
        event.update(members)
        event.setdefault("detail", "Test event.")
        event.setdefault("actor", "example-author")
        event.setdefault(
            "review", {"status": "self-reviewed", "reviewers": ["example-author"], "date": "2026-12-15"}
        )
        log["events"].append(event)
        self.write(relative, log)

    def add_demo_domain(self) -> None:
        """Register a second, synthetic domain `demo` with a permissive payload schema.

        Edition 1 registers two requests, the capability `view-first`, and
        the reasons `truncated` and `truncated.value`, so `truncated` is not
        a leaf of this edition. Its namespace `demo.flat` is a conformance
        namespace with serials up to 9.
        """
        registry = self.read(REGISTRY)
        registry["standards"].append(
            {
                "ref": DEMO_REF,
                "title": "Demo, edition 1",
                "contract": "demo/README.md",
                "payload_schema": DEMO_SCHEMA,
                "rules": ["flat"],
                "requests": [SEQUENCE, FIRST],
                "clauses": ["demo.layout", "demo.first"],
                "reasons": ["truncated", "truncated.value"],
                "capabilities": ["view-first"],
            }
        )
        registry["namespaces"].append(
            {
                "id": "demo.flat",
                "collection": "conformance",
                "purpose": "Synthetic test cases",
                "standards": [{"ref": DEMO_REF, "rules": "flat"}],
                "highest_serial": 9,
                "status": "open",
            }
        )
        registry["capabilities"].append({"id": "view-first", "description": "Decodes only the first element"})
        self.write(REGISTRY, registry)
        self.write(
            "schemas/demo-1.schema.json",
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": DEMO_SCHEMA,
                "type": "object",
            },
        )

    def write_demo_case(self, serial: int, assertions: list[dict[str, Any]] | None = None) -> str:
        """Write a demo conformance case and return its ID."""
        case_id = f"demo.flat.{serial:06d}"
        document = demo_case(case_id, assertions)
        self.write(f"demo/cases/{case_id}.json", document)
        return case_id

    def digest(self, relative: str) -> str:
        """Return the digest of a synthetic case file.

        Only tests of lifecycle mechanics use this. Tests of the digest itself
        compare with the published vectors above.
        """
        return file_digest(self.path(relative).read_bytes())


def demo_case(case_id: str, assertions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return a demo case that is valid against the case schema."""
    if assertions is None:
        assertions = [demo_assertion("decode")]
    return {
        "schema": "urn:opentlv:corpus:schema:case:1",
        "id": case_id,
        "normative": {
            "standard": {"ref": DEMO_REF, "rules": "flat"},
            "configuration": {"mode": "plain"},
            "input": {"octets": "0102"},
            "assertions": copy.deepcopy(assertions),
        },
        "informative": {
            "title": "Synthetic demo case",
            "tags": [],
            "oracle": {
                "kind": "specification",
                "rationale": "Synthetic case for Probe tests.",
                "review": {"status": "self-reviewed", "reviewers": ["example-author"], "date": "2026-12-15"},
            },
            "provenance": {"origin": "authored", "authors": ["example-author"], "license": "MIT"},
        },
    }


def demo_assertion(
    key: str,
    request: dict[str, str] | None = None,
    *,
    requires: list[str] | None = None,
    clauses: list[str] | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return one demo assertion."""
    assertion: dict[str, Any] = {
        "key": key,
        "request": dict(request or SEQUENCE),
        "clauses": clauses or ["demo.layout"],
    }
    if requires is not None:
        assertion["requires"] = requires
    assertion["expect"] = {"result": result or {"outcome": "accept", "elements": []}}
    return assertion


def codes(snapshot: Any) -> list[str]:
    """Return the defect codes of a loaded snapshot."""
    return [defect.code for defect in snapshot.defects]
