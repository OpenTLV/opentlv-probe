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

CORPUS_RELEASE = "v0.3.0"
CORPUS_REVISION = "563737252b6b2753160b0e2ddfb1acd3bb0eef62"
"""The commit of the release tag."""
PINNED = Path(os.environ.get("OPENTLV_CORPUS", Path(__file__).resolve().parents[2] / "opentlv-corpus")).resolve()
"""The external Corpus checkout used by the tests, see data/README.md."""
# Unit tests exercise isolated lifecycle transitions on a deliberately small collection
# with Fixed TLV as its only format.
# The workflow tests load PINNED in full and compare all request totals.
_fixture = tempfile.TemporaryDirectory(prefix="probe-unit-corpus-")
SNAPSHOT = Path(_fixture.name)
shutil.copytree(PINNED / "schemas", SNAPSHOT / "schemas", ignore=shutil.ignore_patterns("ber.schema.json"))
for collection, count in (("fixed", 18), ("examples", 3)):
    directory = Path(collection, "cases")
    (SNAPSHOT / directory).mkdir(parents=True)
    for case in sorted((PINNED / directory).glob("*.json"))[:count]:
        shutil.copyfile(case, SNAPSHOT / directory / case.name)


def _fixture_document(name: str, value: Any) -> None:
    (SNAPSHOT / name).write_bytes((json.dumps(value, indent=2) + "\n").encode())


_registry = json.loads((PINNED / "registry.json").read_bytes())
_registry["standards"] = [item for item in _registry["standards"] if item["ref"] == "urn:opentlv:corpus:standard:fixed"]
_registry["namespaces"] = [item for item in _registry["namespaces"] if item["id"] != "ber.framing"]
for _namespace in _registry["namespaces"]:
    _namespace["highest_serial"] = 3 if _namespace["collection"] == "example" else 18
_fixture_document("registry.json", _registry)
_log = json.loads((PINNED / "examples/lifecycle.json").read_bytes())
_log["events"] = _log["events"][:2]
_fixture_document("lifecycle.json", {"schema": _log["schema"], "collection": "conformance", "events": []})
_example = json.loads((SNAPSHOT / "examples/cases/example.case.000001.json").read_bytes())
_log["events"][0]["revised_digest"] = file_digest(json.dumps(_example).encode())
_example["normative"]["assertions"][0]["clauses"].remove("representation.tag")
_log["events"][0]["digest"] = file_digest(json.dumps(_example).encode())
_log["events"][1]["digest"] = file_digest((SNAPSHOT / "examples/cases/example.case.000003.json").read_bytes())
_fixture_document("examples/lifecycle.json", _log)

INSTALLED_CLI = Path(sysconfig.get_path("scripts")) / ("opentlv-probe.exe" if os.name == "nt" else "opentlv-probe")
"""The console script that the installation of Probe provides."""

# Definition digests published in the digest vectors of the universal test
# case contract. They are expected values, never computed by Probe.
DIGEST_COMPLETE = "sha256:b409eb4522ccd9bf53000b27fbec8bac1802c963555dba9f3a3b7ca830be0163"
DIGEST_CLAUSE_REMOVED = "sha256:608d7806040c07a4a9a94a3f1b9670b3fc49514e36f3e87e3212c75edb18bc45"
DIGEST_SUBJECT_CHANGED = "sha256:e0536763368586c89e4a0a245b0f5e9d949607ab3ddfb3f80e1da33471d23aee"
DIGEST_EXAMPLE_2 = "sha256:a91ec2827b83c82722269503debb5dbe3afe7e9d10e69cb9682a8da15ea6a6b5"
DIGEST_EXAMPLE_3 = "sha256:38156e78f38fbfdc541acca650ca680ad3e242878f2de1977cccce5e9c5921d1"

EXAMPLE_1 = "examples/cases/example.case.000001.json"
EXAMPLE_2 = "examples/cases/example.case.000002.json"
EXAMPLE_3 = "examples/cases/example.case.000003.json"
EXAMPLE_LOG = "examples/lifecycle.json"
CONFORMANCE_LOG = "lifecycle.json"
REGISTRY = "registry.json"

DEMO_REF = "urn:opentlv:corpus:standard:demo"
DEMO_SCHEMA = "urn:opentlv:corpus:schema:demo"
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
                "rules": [{"id": "flat", "requests": [
                    {**request, "clauses": ["demo.layout", "demo.first"], "reasons": ["truncated", "truncated.value"],
                     "capabilities": ["view-first"]} for request in (SEQUENCE, FIRST)
                ]}],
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
            "schemas/demo.schema.json",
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
        "schema": "urn:opentlv:corpus:schema:case",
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
