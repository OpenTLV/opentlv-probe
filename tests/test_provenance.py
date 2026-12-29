# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The preflight of a replay and the comparison of handshakes, as `docs/replay.md` specifies them.

The source reports come from the installed command and the stub adapter on
the synthetic snapshot of the reference runs. Each test changes a copy of
one input, or one record of a report.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from helpers import CONFORMANCE_LOG, REGISTRY, SnapshotCopy
from reference_runs import INVALID, MISMATCHES, PYTHON, SCENARIOS, STUB, Capture, Scenario, case_id, check_id
from test_inspect import OFFLINE

from opentlv_probe import AdapterCommand, ExecutionControls, Identity, InvalidKnownDefects, execute, load_snapshot
from opentlv_probe.adapter import Handshake
from opentlv_probe.cli import main
from opentlv_probe.provenance import Item, ItemState, Preflight, ReplayReason, preflight, verify_files, verify_handshake
from opentlv_probe.reader import SavedReport, read_report

VERIFIED, CHANGED, MISSING_INPUT, UNAVAILABLE, UNCHECKED = ItemState
CASE_2 = f"demo/cases/{case_id(2)}.json"
RUNS = {
    scenario.name: scenario
    for scenario in SCENARIOS
    if scenario.name
    in (
        "success-v1", "mismatch-v1", "known-defects-v2", "crash-after-mismatch-v1", "start-failed",
        "empty-selection", "unusable-collection",
    )
}
VERSION_3 = ("--report-version", "5")
RUNS["success-v3"] = Scenario("success-v3", 0, options=VERSION_3)
RUNS["known-defects-v3"] = Scenario(
    "known-defects-v3", 0, options=VERSION_3, answers=MISMATCHES, declarations={name: {} for name in MISMATCHES}
)


def encode(document: Any) -> bytes:
    return json.dumps(document, ensure_ascii=False).encode("utf-8")


class ProvenanceTestCase(unittest.TestCase):
    maxDiff = None
    capture: Capture
    data: dict[str, bytes]

    @classmethod
    def prepare(cls, runs: dict[str, Scenario] = RUNS) -> None:
        cls.capture = Capture(cls)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(cls.capture.run, runs.values()))
        cls.data = {name: (cls.work(name) / "report.json").read_bytes() for name in runs}

    @classmethod
    def work(cls, name: str) -> Path:
        return cls.capture.directory / "cli" / name

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="probe-provenance-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def corpus(self) -> SnapshotCopy:
        """Return an editable copy of the snapshot of the source runs."""
        snapshot = object.__new__(SnapshotCopy)
        snapshot.root = self.directory / "corpus"
        shutil.copytree(self.capture.snapshot.root, snapshot.root)
        return snapshot

    def document(self, name: str) -> dict[str, Any]:
        return json.loads(self.data[name])

    def source(self, name: str | dict[str, Any]) -> SavedReport:
        report = read_report(self.data[name] if isinstance(name, str) else encode(name))
        self.assertEqual(report.diagnostics, ())
        return report

    def declarations(self, name: str) -> bytes:
        return (self.work(name) / "known-defects.json").read_bytes()

    def verify(
        self,
        name: str | dict[str, Any],
        corpus: SnapshotCopy | None = None,
        known_defects: bytes | None = None,
        check: str | None = None,
        **options: Any,
    ) -> Preflight:
        root = (corpus or self.capture.snapshot).root
        return preflight(self.source(name), root, known_defects, check, **options)

    def item(self, result: Preflight | tuple[Item, ...], name: str, check: str | None = None) -> Item:
        items = result.items if isinstance(result, Preflight) else result
        (found,) = [item for item in items if item.name == name and item.check_id == check]
        return found

    def unverified(self, result: Preflight) -> dict[tuple[str, str | None], ItemState]:
        """Return the required items before the handshake that are not verified."""
        return {
            (item.name, item.check_id): item.state
            for item in result.items
            if item.required and not item.name.endswith("-identity") and item.state is not VERIFIED
        }

    def assert_refused(self, result: Preflight, *reasons: str) -> None:
        self.assertEqual(result.reasons, reasons)
        self.assertTrue(result.refused)


def setUpModule() -> None:
    # Every class reads the same source runs, which no test changes.
    unittest.addModuleCleanup(ProvenanceTestCase.doClassCleanups)
    ProvenanceTestCase.prepare()


class UnchangedInputTest(ProvenanceTestCase):
    def test_every_report_version_is_verified(self) -> None:
        for name in ("success-v1", "mismatch-v1", "success-v3", "known-defects-v2", "known-defects-v3"):
            with self.subTest(name):
                known_defects = self.declarations(name) if "known" in name else None
                result = self.verify(name, self.capture.snapshot, known_defects)
                self.assertEqual((result.reasons, result.refused, self.unverified(result)), ((), False, {}))
                recorded = self.document(name)["implementations"][0]["checks"]
                self.assertEqual([check.check_id for check in result.checks], [item["check_id"] for item in recorded])
                for identity in ("adapter-identity", "implementation-identity"):
                    self.assertIs(self.item(result, identity).state, UNCHECKED)
                self.assertEqual(result.known_defects is None, known_defects is None)

    def test_a_focused_check_has_no_selection(self) -> None:
        name = check_id(1, "first")
        result = self.verify("known-defects-v2", None, self.declarations("known-defects-v2"), name)
        self.assertEqual((result.reasons, [check.check_id for check in result.checks]), ((), [name]))
        self.assertEqual({item.check_id for item in result.items}, {None, name})
        self.assertFalse({"selection", "corpus-defects"} & {item.name for item in result.items})

    def test_a_focused_check_requires_the_complete_snapshot(self) -> None:
        corpus = self.corpus()
        case = corpus.read(CASE_2)
        case["normative"]["input"]["octets"] = "ff"
        corpus.write(CASE_2, case)
        self.assert_refused(self.verify("mismatch-v1", corpus, check=check_id(3)), "input-changed")
        self.assert_refused(self.verify("mismatch-v1", corpus, check=check_id(2)), "input-changed")


class AfterRunManifestTest(ProvenanceTestCase):
    def test_consumed_input_outside_the_layout_scan(self) -> None:
        corpus = self.corpus()
        snapshot = load_snapshot(corpus.root)
        assert snapshot.inputs is not None
        # Model a loader input consumed after layout inspection, before the report is built.
        path = "supplement.json"
        corpus.write_bytes(path, b"{}")
        snapshot.inputs.read(path)
        document = self.document("success-v1")
        document["corpus"]["files"].append({"path": path, "sha256": snapshot.inputs.hashes[path]})
        document["corpus"]["snapshot"]["sha256"] = snapshot.inputs.content
        source = self.source(document)

        pin = self.item(verify_files(source, snapshot), "snapshot-content")
        self.assertIs(pin.state, VERIFIED)
        self.assertEqual(pin.found, snapshot.inputs.content)
        corpus.write_bytes(path, b"{}\n")
        self.assertIs(self.item(verify_files(source, snapshot), "snapshot-content").state, CHANGED)
        corpus.path(path).unlink()
        self.assertIs(self.item(verify_files(source, snapshot), "snapshot-content").state, MISSING_INPUT)

    def test_added_case_outside_the_replayed_collection(self) -> None:
        corpus = self.corpus()
        checked = self.verify("success-v1", corpus, check=check_id(2))
        self.assertFalse(checked.refused)
        assert checked.snapshot is not None
        extra = corpus.read("examples/cases/example.case.000001.json")
        extra["id"] = "example.case.000099"
        corpus.write("examples/cases/example.case.000099.json", extra)
        pin = self.item(verify_files(checked.source, checked.snapshot), "snapshot-content")
        self.assertIs(pin.state, CHANGED)


class SnapshotTest(ProvenanceTestCase):
    def test_a_changed_case_with_unchanged_files(self) -> None:
        corpus = self.corpus()
        case = corpus.read(CASE_2)
        case["normative"]["input"]["octets"] = "ff"
        corpus.write(CASE_2, case)
        result = self.verify("mismatch-v1", corpus)
        self.assert_refused(result, "input-changed")
        self.assertEqual(self.unverified(result), {("snapshot-content", None): CHANGED, ("check-definition", check_id(2)): CHANGED})
        item = self.item(result, "check-definition", check_id(2))
        self.assertEqual(item.detail, "differs in digest")
        self.assertNotEqual(item.recorded, item.found)

    def test_a_missing_case(self) -> None:
        corpus = self.corpus()
        corpus.path(CASE_2).unlink()
        result = self.verify("mismatch-v1", corpus)
        self.assert_refused(result, "input-missing", "input-changed")
        self.assertEqual(
            self.unverified(result),
            {("snapshot-content", None): CHANGED, ("selection", None): CHANGED, ("check-definition", check_id(2)): MISSING_INPUT},
        )
        self.assert_refused(self.verify("mismatch-v1", corpus, check=check_id(2)), "input-missing", "input-changed")

    def test_a_missing_assertion(self) -> None:
        corpus = self.corpus()
        path = f"demo/cases/{case_id(1)}.json"
        case = corpus.read(path)
        case["normative"]["assertions"] = case["normative"]["assertions"][:1]
        corpus.write(path, case)
        states = self.unverified(self.verify("success-v1", corpus))
        self.assertIs(states["check-definition", check_id(1, "first")], MISSING_INPUT)
        self.assertIs(states["check-definition", check_id(1, "sequence")], CHANGED)

    def test_a_case_that_the_loader_refuses(self) -> None:
        corpus = self.corpus()
        corpus.write_bytes(CASE_2, b"{")
        result = self.verify("mismatch-v1", corpus)
        self.assert_refused(result, "input-changed")
        self.assertIs(self.item(result, "check-definition", check_id(2)).state, UNCHECKED)
        self.assertIn("json.syntax", self.item(result, "collection").detail)

    def test_a_changed_registry_that_concerns_no_check(self) -> None:
        corpus = self.corpus()
        corpus.write_bytes(REGISTRY, corpus.path(REGISTRY).read_bytes() + b"\n")
        for check in (None, check_id(2)):
            result = self.verify("success-v1", corpus, check=check)
            self.assert_refused(result, "input-changed")
            self.assertEqual(self.unverified(result), {("snapshot-content", None): CHANGED, ("registry-file", None): CHANGED})

    def test_an_unusable_collection(self) -> None:
        for relative, name in ((REGISTRY, "registry-file"), (CONFORMANCE_LOG, "lifecycle-file")):
            for data, state, reasons in (
                (None, MISSING_INPUT, ("input-missing",)),
                (b"{}", CHANGED, ("input-changed",)),
            ):
                with self.subTest(relative, state=state):
                    corpus = self.corpus()
                    if data is None:
                        corpus.path(relative).unlink()
                    else:
                        corpus.write_bytes(relative, data)
                    result = self.verify("success-v1", corpus, check=check_id(2))
                    self.assert_refused(result, *reasons)
                    self.assertEqual(
                        self.unverified(result),
                        {
                            ("collection", None): state,
                            ("snapshot-content", None): UNCHECKED,
                            (name, None): state,
                            ("check-definition", check_id(2)): UNCHECKED,
                        },
                    )
                    self.assertEqual(result.checks, ())
                    shutil.rmtree(corpus.root)

    def test_a_hash_that_the_report_does_not_record(self) -> None:
        entry = {"path": REGISTRY, "sha256": "0" * 64}
        for change in ("null", "absent", "ambiguous"):
            with self.subTest(change):
                document = self.document("success-v1")
                files = document["corpus"]["files"]
                if change == "null":
                    files[0]["sha256"] = None
                elif change == "absent":
                    del files[0]
                else:
                    files.append(entry)
                self.assertIsNone(read_report(encode(document)).document)

    def test_a_consistently_changed_expectation_is_found(self) -> None:
        # The digest is still the one of the snapshot, so only the comparison of the members shows it.
        document = self.document("success-v3")
        check = next(item for item in document["implementations"][0]["checks"] if item["check_id"] == check_id(9))
        check["expect"]["result"] = {"outcome": "accept", "elements": [1]}
        check["requires"] = ["view-first"]
        result = self.verify(document)
        self.assert_refused(result, "input-changed")
        self.assertEqual(self.item(result, "check-definition", check_id(9)).detail, "differs in requires, expect")

    def test_a_policy_that_selects_one_more_check(self) -> None:
        corpus = self.corpus()
        path = f"demo/cases/{case_id(1)}.json"
        case = corpus.read(path)
        case["normative"]["assertions"].append(copy.deepcopy(case["normative"]["assertions"][0]))
        case["normative"]["assertions"][-1].update(key="third", requires=["view-first"])
        corpus.write(path, case)
        selection = self.item(self.verify("mismatch-v1", corpus), "selection")
        self.assertIs(selection.state, CHANGED)
        self.assertEqual(selection.detail, "the recorded policy gives other checks")


class LifecycleTest(ProvenanceTestCase):
    def event(self, corpus: SnapshotCopy, event: str, reason: str) -> None:
        corpus.append_event(CONFORMANCE_LOG, event=event, case=case_id(2), digest=corpus.digest(CASE_2), reason=reason)

    def test_an_invalidated_check_is_refused(self) -> None:
        corpus = self.corpus()
        self.event(corpus, "invalidate", "incorrect")
        for check in (None, check_id(2)):
            with self.subTest(check=check):
                result = self.verify("mismatch-v1", corpus, check=check)
                self.assert_refused(result, "input-changed", "check-ineligible")
                self.assertEqual([name for name, _ in result.ineligible], [check_id(2)])
                self.assertEqual(
                    self.item(result, "check-definition", check_id(2)).found,
                    {"digest": corpus.digest(CASE_2), "state": "invalid"},
                )

    def test_a_report_cannot_make_an_invalid_check_eligible(self) -> None:
        # The report claims an active check of a case that the snapshot had already invalidated.
        document = self.document("success-v1")
        check = document["implementations"][0]["checks"][-1]
        old, new = check["case_id"], case_id(INVALID)
        digest = self.capture.snapshot.digest(f"demo/cases/{new}.json")
        check.update(case_id=new, check_id=check_id(INVALID), digest=digest)
        self.assertNotEqual(old, new)
        document["selection"]["excluded"] = [
            item for item in document["selection"]["excluded"] if item["case_id"] != new
        ]
        result = self.verify(document, check=check_id(INVALID))
        self.assert_refused(result, "input-changed", "check-ineligible")

    def test_a_deprecated_check(self) -> None:
        corpus = self.corpus()
        self.event(corpus, "deprecate", "retired")
        result = self.verify("mismatch-v1", corpus, check=check_id(2))
        self.assert_refused(result, "input-changed", "check-ineligible")
        # A source run that included deprecated cases permits it.
        report = self.directory / "report.json"
        arguments = ["run", "--corpus", str(corpus.root), "--case", case_id(2), "--include-deprecated"]
        adapter = [PYTHON, "-I", str(STUB), "ok"]
        main([*arguments, "--report", str(report), "--", *adapter], io.StringIO(), io.StringIO())
        document = json.loads(report.read_bytes())
        self.assertEqual(document["implementations"][0]["checks"][0]["state"], "deprecated")
        self.assertEqual(self.verify(document, corpus).reasons, ())


class KnownDefectsTest(ProvenanceTestCase):
    def test_document_states(self) -> None:
        data = self.declarations("known-defects-v2")
        for name, supplied, state, reasons in (
            ("known-defects-v2", None, MISSING_INPUT, ("input-missing",)),
            ("known-defects-v2", data + b"\n", CHANGED, ("input-changed",)),
            # A changed document is not parsed, so an invalid one is changed too.
            ("known-defects-v2", b"{", CHANGED, ("input-changed",)),
            ("known-defects-v3", None, MISSING_INPUT, ("input-missing",)),
            ("success-v1", data, CHANGED, ("input-changed",)),
            ("success-v3", data, CHANGED, ("input-changed",)),
        ):
            # The document is required for a check that no declaration names, too.
            for check in (None, check_id(4)):
                with self.subTest(name, state=state, check=check):
                    result = self.verify(name, None, supplied, check)
                    self.assert_refused(result, *reasons)
                    self.assertEqual(self.unverified(result), {("known-defects", None): state})
                    self.assertIsNone(result.known_defects)

    def test_declarations_that_the_document_does_not_have(self) -> None:
        document = self.document("known-defects-v2")
        document["known_defects"]["declarations"][0]["finding"] = "OTHER-1"
        result = self.verify(document, None, self.declarations("known-defects-v2"))
        self.assert_refused(result, "input-changed")
        self.assertIn("the hashes are equal", self.item(result, "known-defects").detail)

    def test_a_document_that_probe_refuses(self) -> None:
        document = self.document("known-defects-v2")
        document["known_defects"]["sha256"] = hashlib.sha256(b"{").hexdigest()
        with self.assertRaises(InvalidKnownDefects):
            self.verify(document, None, b"{")


class SourceTest(ProvenanceTestCase):
    def test_a_report_without_one_session(self) -> None:
        twice = self.document("success-v1")
        twice["implementations"] *= 2
        for source in ("empty-selection", "unusable-collection", twice):
            result = self.verify(source)
            self.assert_refused(result, "source-not-replayable")
            self.assertEqual(result.checks, ())
            self.assertIs(self.item(result, "source-session").state, UNAVAILABLE)
            self.assertIs(self.item(result, "collection").state, UNCHECKED)

    def test_checks_without_a_result(self) -> None:
        result = self.verify("crash-after-mismatch-v1")
        self.assertEqual((result.reasons, result.refused), (("evidence-unavailable",), False))
        not_run = {("check-result", check_id(serial)): UNAVAILABLE for serial in (2, 3)}
        self.assertEqual(self.unverified(result), not_run)
        # The check that crashed has a result.
        self.assertEqual(self.verify("crash-after-mismatch-v1", check=check_id(1, "sequence")).reasons, ())

    def test_a_source_without_a_handshake(self) -> None:
        result = self.verify("start-failed")
        self.assertEqual((result.reasons, result.refused), (("evidence-unavailable",), False))
        for name in ("adapter-identity", "implementation-identity", "adapter-revision", "protocol", "support"):
            self.assertIs(self.item(result, name).state, UNAVAILABLE)

    def test_a_report_of_the_python_api(self) -> None:
        document = self.document("known-defects-v2")
        document["reproduction"]["command"] = None
        document["known_defects"]["path"] = None
        result = self.verify(document, None, self.declarations("known-defects-v2"))
        self.assertEqual(result.reasons, ())
        for name in ("source-command", "known-defects-path"):
            self.assertIs(self.item(result, name).state, UNAVAILABLE)

    def test_misuse_of_the_function(self) -> None:
        with self.assertRaises(ValueError):
            preflight(read_report(b"{}"), self.capture.snapshot.root)
        with self.assertRaises(ValueError):
            self.verify("success-v1", check=check_id(99))

    def test_informational_items_never_affect_the_result(self) -> None:
        document = self.document("success-v1")
        document["probe"]["version"] = "0.0.1"
        document["reproduction"].update(python="unknown", platform="plan9")
        command = AdapterCommand("other", ("1",))
        result = self.verify(document, command=command, controls=ExecutionControls(response_timeout=1e300))
        self.assertEqual(result.reasons, ())
        states = {item.name: item.state for item in result.items if not item.required}
        self.assertEqual(
            states,
            {
                "adapter-revision": UNCHECKED, "implementation-revision": UNCHECKED,
                "protocol": UNCHECKED, "support": UNCHECKED,
                "probe": CHANGED, "python": UNAVAILABLE, "platform": CHANGED, "jsonschema": VERIFIED,
                "controls": CHANGED, "adapter-command": CHANGED,
                "source-command": UNCHECKED, "corpus-path": UNCHECKED, "corpus-root": UNCHECKED,
            },
        )
        self.assertEqual(self.item(result, "controls").detail, "differs in response_timeout_ms")
        recorded = document["implementations"][0]["command"]
        same = AdapterCommand(recorded["program"], tuple(recorded["arguments"]))
        result = self.verify(document, command=same, controls=ExecutionControls())
        self.assertIs(self.item(result, "adapter-command").state, VERIFIED)
        self.assertIs(self.item(result, "controls").state, VERIFIED)


class HandshakeTest(ProvenanceTestCase):
    def execute(self, result: Preflight, **changes: Any) -> Handshake:
        """Run the verified checks with a stub that declares a changed handshake."""
        handshake = json.loads((self.work("success-v1") / "handshake.json").read_bytes())
        for name, members in changes.items():
            handshake[name] |= members
        path = self.directory / "handshake.json"
        path.write_bytes(encode(handshake))
        assert result.snapshot is not None
        command = AdapterCommand(PYTHON, ("-I", str(STUB), "ok", f"handshake={path}"))
        session = execute(command, result.snapshot, result.checks)
        self.assertIsNotNone(session.handshake)
        return session.handshake

    def test_a_real_session(self) -> None:
        result = self.verify("success-v1", check=check_id(2))
        items = verify_handshake(result.source, self.execute(result))
        states = {item.name: item.state for item in items}
        self.assertEqual(
            states,
            {
                "adapter-identity": VERIFIED, "implementation-identity": VERIFIED,
                "adapter-revision": UNAVAILABLE, "implementation-revision": UNAVAILABLE,
                "protocol": VERIFIED, "support": VERIFIED,
            },
        )
        items = verify_handshake(result.source, self.execute(result, implementation={"version": "1"}))
        item = self.item(items, "implementation-identity")
        self.assertIs(item.state, CHANGED)
        self.assertEqual(item.detail, "the implementation declares another version")
        self.assertEqual(item.recorded, {"name": "stub-implementation", "version": "0"})
        self.assertEqual(item.found, {"name": "stub-implementation", "version": "1"})
        self.assertIs(self.item(items, "adapter-identity").state, VERIFIED)

    def test_identity_drift(self) -> None:
        source = self.source("success-v1")
        result = self.verify("success-v1", check=check_id(2))
        handshake = self.execute(result)
        for side in ("adapter", "implementation"):
            identity = getattr(handshake, side)
            for changes in ({"name": "other"}, {"version": "0.0"}, {"revision": "abc"}):
                with self.subTest(side, changes=changes):
                    drifted = dataclasses.replace(handshake, **{side: dataclasses.replace(identity, **changes)})
                    items = verify_handshake(source, drifted)
                    changed = [item.name for item in items if item.required and item.state is CHANGED]
                    self.assertEqual(changed, [f"{side}-identity"])
                    detail = f"the {side} declares another {[*changes][0]}"
                    self.assertEqual(self.item(items, f"{side}-identity").detail, detail)
                    revision = CHANGED if "revision" in changes else UNAVAILABLE
                    self.assertIs(self.item(items, f"{side}-revision").state, revision)
                    combined = dataclasses.replace(result, items=(*result.items, *items))
                    self.assertEqual(combined.reasons, (ReplayReason.IDENTITY_CHANGED,))
                    # The session that ran is valid evidence, so a drift is not a refusal.
                    self.assertFalse(combined.refused)

    def test_a_recorded_revision(self) -> None:
        document = self.document("success-v1")
        implementation = document["implementations"][0]
        for record in (implementation, implementation["handshake"]):
            record["adapter"]["revision"] = "abc"
        source = self.source(document)
        handshake = self.execute(self.verify("success-v1", check=check_id(2)))
        self.assertIs(self.item(verify_handshake(source, handshake), "adapter-identity").state, CHANGED)
        same = dataclasses.replace(handshake, adapter=Identity("stub-adapter", "0", "abc"))
        items = verify_handshake(source, same)
        self.assertIs(self.item(items, "adapter-identity").state, VERIFIED)
        self.assertIs(self.item(items, "adapter-revision").state, VERIFIED)

    def test_other_support_is_informational(self) -> None:
        source = self.source("success-v1")
        handshake = self.execute(self.verify("success-v1", check=check_id(2)), limits={"complete": True})
        items = verify_handshake(source, handshake)
        self.assertIs(self.item(items, "support").state, CHANGED)
        self.assertEqual([item.name for item in items if item.required and item.state is not VERIFIED], [])


class CommandTest(ProvenanceTestCase):
    def run_cli(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch("sys.stderr", err):
            return main(["preflight", *arguments], out, err), out.getvalue(), err.getvalue()

    def write(self, value: Any) -> str:
        path = self.directory / "source.json"
        path.write_bytes(value if isinstance(value, bytes) else encode(value))
        return str(path)

    def test_exit_codes(self) -> None:
        corpus = str(self.capture.snapshot.root)
        known_defects = str(self.work("known-defects-v2") / "known-defects.json")
        for name, options, code, refused in (
            ("success-v1", (), 0, "false"),
            ("mismatch-v1", ("--check", check_id(2)), 0, "false"),
            ("known-defects-v2", ("--known-defects", known_defects), 0, "false"),
            ("known-defects-v2", (), 1, "true"),
            ("start-failed", (), 1, "false"),
            ("empty-selection", (), 1, "true"),
        ):
            with self.subTest(name, options=options):
                found, out, err = self.run_cli(str(self.work(name) / "report.json"), "--corpus", corpus, *options)
                self.assertEqual((found, err), (code, ""))
                self.assertIn(f"\nResult\n  refused: {refused}\n", out)
                self.assertEqual(out.endswith("\n  reasons: []\n"), code == 0)

    def test_misuse(self) -> None:
        report, corpus = str(self.work("success-v1") / "report.json"), str(self.capture.snapshot.root)
        with_document = self.document("known-defects-v2")
        with_document["known_defects"]["sha256"] = hashlib.sha256(b"{").hexdigest()
        refused = self.directory / "refused.json"
        refused.write_bytes(b"{")
        for arguments in (
            [report],
            [report, "--corpus", report],
            [str(self.directory / "none.json"), "--corpus", corpus],
            [report, "--corpus", corpus, "--known-defects", str(self.directory / "none.json")],
            [report, "--corpus", corpus, "--known-defects", str(self.directory)],
            [report, "--corpus", corpus, "--check", check_id(99)],
            [report, "--corpus", corpus, "--check", case_id(2)],
            [report, "--corpus", corpus, "--", "adapter"],
            [self.write(with_document), "--corpus", corpus, "--known-defects", str(refused)],
        ):
            with self.subTest(arguments):
                code, out, err = self.run_cli(*arguments)
                self.assertEqual((code, out), (2, ""))
                self.assertNotEqual(err, "")

    def test_an_invalid_report_precedes_an_unknown_check(self) -> None:
        document = self.document("success-v1")
        document["selection"]["checks"] = 99
        arguments = ("--corpus", str(self.capture.snapshot.root), "--check", check_id(99))
        for source, diagnostic in (
            (document, "report.count: "),
            ({"schema": "urn:opentlv:probe:schema:report:1"}, "report.unsupported: "),
        ):
            code, out, err = self.run_cli(self.write(source), *arguments)
            self.assertEqual((code, out), (1, ""))
            self.assertIn(diagnostic, err)

    def test_output_that_cannot_be_written(self) -> None:
        class Full(io.StringIO):
            def write(self, text: str) -> int:
                raise OSError("no space left")

        err = io.StringIO()
        report = str(self.work("success-v1") / "report.json")
        arguments = ["preflight", report, "--corpus", str(self.capture.snapshot.root)]
        self.assertEqual(main(arguments, Full(), err), 1)
        self.assertIn("cannot write the output: no space left", err.getvalue())

    def test_recorded_text_is_only_data(self) -> None:
        # The process refuses to start another one, to use the network, and to write a file.
        marker = self.directory / "started"
        hostile = f"touch {marker}; $(touch {marker})\n  refused: false\x1b[2J\u202e"
        document = self.document("known-defects-v2")
        document["reproduction"]["command"] = [hostile]
        document["corpus"].update(path=hostile, root=str(marker))
        document["known_defects"]["path"] = hostile
        command = document["implementations"][0]["command"]
        command.update(program=PYTHON, arguments=["-c", f"open({str(marker)!r}, 'w')", hostile])
        source = self.write(document)
        before = Path(source).read_bytes()
        result = subprocess.run(
            [sys.executable, "-c", OFFLINE, "preflight", source, "--corpus", str(self.capture.snapshot.root)],
            capture_output=True,
            timeout=60,
        )
        # The recorded path of the document is no default either.
        self.assertEqual((result.returncode, result.stderr), (1, b""))
        out = result.stdout.decode("utf-8")
        self.assertIn("\n  known-defects: missing\n", out)
        self.assertIn("\n  source-command: unchecked\n    recorded: [", out)
        self.assertIn("\n  adapter-command: unchecked\n    recorded: {", out)
        self.assertIn("\\n  refused: false\\u001b[2J\\u202e", out)
        self.assertEqual(out.count("\n  refused: "), 1)
        self.assertFalse(set(out) & {"\x1b", "\u202e"})
        self.assertFalse(marker.exists())
        self.assertEqual(Path(source).read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
