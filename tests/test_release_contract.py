# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""End-to-end verification against the complete release-scoped Corpus pin."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from importlib.resources import files
from pathlib import Path

from helpers import PINNED, SnapshotCopy

from opentlv_probe import Collection, ProtocolViolation, SelectionPolicy, canonicalize, load_snapshot, select
from opentlv_probe.adapter import parse_handshake
from opentlv_probe.cli import main
from opentlv_probe.reader import ReadStatus, read_report

FIXED = "urn:opentlv:corpus:standard:fixed"
EXPECTED = {
    ("decode", "strict", "sequence"): 410,
    ("decode", "valid-input", "sequence"): 122,
    ("encode", "strict", "sequence"): 82,
    ("encode", "valid-input", "sequence"): 127,
    ("decode-encode", "strict", "sequence"): 62,
    ("encode-decode", "strict", "sequence"): 62,
    **{("lookup", "strict", view): 96 for view in ("first", "last", "any")},
    **{("lookup", "valid-input", view): 68 for view in ("first", "last", "any")},
    ("lookup", "strict", "all"): 144,
    ("lookup", "valid-input", "all"): 95,
}
ADAPTER = [getattr(sys, "_base_executable", sys.executable), "-I", str(Path(__file__).with_name("stub_adapter.py"))]
ASYMMETRIC = files("opentlv_probe") / "protocol" / "examples" / "asymmetric-widths.json"


class ReleaseContractTest(unittest.TestCase):
    def command(self, *args: str, expected: int = 0) -> str:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(args, out, err), expected, err.getvalue())
        return out.getvalue()

    def test_published_counts_and_ids(self) -> None:
        snapshot = load_snapshot(PINNED)
        self.assertEqual(snapshot.defects, ())
        self.assertEqual(len(snapshot.cases), 1173)
        checks = select(snapshot).checks
        self.assertEqual(Counter(check.descriptor[2:] for check in checks), EXPECTED)
        self.assertEqual(len({check.check_id for check in checks}), 1596)
        self.assertEqual(snapshot.cases["fixed.flat.000001"].digest,
                         "sha256:0b06fa00c1f212d6ec2820c1effae827732470f43ad7f6130cc76fec75153e2b")

    def test_selection_rejects_numbered_format(self) -> None:
        descriptor = (FIXED + ":1", "flat", "decode", "strict", "sequence")
        with self.assertRaisesRegex(ValueError, "invalid release-scoped request descriptor"):
            SelectionPolicy.of(requests=[descriptor])
        self.command("select", "--corpus", str(PINNED), "--request", *descriptor, expected=2)

    def test_all_requests_run_check_replay_and_compare(self) -> None:
        # Scripted observations exercise the harness and make no claim about a TLV implementation.
        snapshot = load_snapshot(PINNED, Collection.EXAMPLE)
        handshake = json.loads(ASYMMETRIC.read_bytes())
        template = handshake["standards"][0]
        handshake["standards"] = [
            dict(template, configurations=True, request=dict(zip(("operation", "strictness", "view"), descriptor)))
            for descriptor in EXPECTED
        ]
        responses = []
        for case in snapshot.cases.values():
            normative = case.document["normative"]
            for assertion in normative["assertions"]:
                expectation = assertion["expect"]
                responses.append({
                    "subject": {key: normative[key] for key in ("standard", "input", "configuration")} | {"request": assertion["request"]},
                    "response": {"status": "completed", "observation": expectation["result"] if "result" in expectation else expectation["one_of"][0]},
                })
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, value in (("adapter", handshake), ("responses", responses)):
                (root / name).write_text(json.dumps(value), encoding="utf-8")
            adapter = [*ADAPTER, "scripted", f"handshake={root / 'adapter'}", f"responses={root / 'responses'}"]
            report, replayed = str(root / "report"), str(root / "replayed")
            self.command("run", "--corpus", str(PINNED), "--collection", "example", "--include-deprecated",
                         "--report", report, "--", *adapter)
            self.command("check", report)
            self.command("inspect", report, "--format", "markdown")
            doc = json.loads(Path(report).read_bytes())
            self.assertEqual(len(doc["implementations"][0]["groups"]), 14)
            self.assertEqual(doc["implementations"][0]["counts"]["fail"], 0)
            self.assertEqual(doc["corpus"]["snapshot"]["sha256"], snapshot.inputs.content)
            self.command("replay", report, "--corpus", str(PINNED), "--record", str(root / "record"),
                         "--report", replayed, "--", *adapter)
            self.command("compare", "--baseline", report, "--candidate", replayed, "--json", str(root / "comparison"))
            self.assertEqual(json.loads((root / "comparison").read_bytes())["result"]["result"], "equal")
            corpus = doc["corpus"]
            case_id = doc["implementations"][0]["checks"][0]["case_id"]
            corpus["files"] = [entry for entry in corpus["files"] if entry["path"] != f"examples/cases/{case_id}.json"]
            self.assertEqual(read_report(json.dumps(doc).encode()).status, ReadStatus.INVALID)
            manifest = {entry["path"]: entry["sha256"] for entry in corpus["files"]}
            corpus["snapshot"]["sha256"] = hashlib.sha256(canonicalize(manifest).encode()).hexdigest()
            self.assertEqual(read_report(json.dumps(doc).encode()).diagnostics[0].code, "report.snapshot")

    def test_request_specific_widths_on_the_wire(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            handshake = json.loads(ASYMMETRIC.read_bytes())
            parse_handshake(handshake)
            for change in ("duplicate", "version", "format"):
                broken = copy.deepcopy(handshake)
                if change == "duplicate":
                    broken["standards"].append(broken["standards"][0])
                elif change == "version":
                    broken["version"] = 1
                else:
                    broken["standards"][0]["ref"] += ":1"
                with self.assertRaises(ProtocolViolation):
                    parse_handshake(broken)
            self.command("run", "--corpus", str(PINNED), "--report", str(root / "report"), "--",
                         *ADAPTER, "ok", f"handshake={ASYMMETRIC}", f"record={root / 'wire'}", expected=3)
            wire = [json.loads(line) for line in (root / "wire").read_bytes().splitlines()][1:]
            widths = set()
            for item in wire:
                self.assertEqual(set(item), {"id", "type", "standard", "configuration", "input", "request"})
                req = item["request"]
                self.assertEqual((req["strictness"], req["view"]), ("strict", "sequence"))
                for field in ("tag", "length"):
                    widths.add((req["operation"], item["configuration"][field]["width"]))
            self.assertEqual(widths, {("decode", 1), ("decode", 2), ("encode", 1)})
            doc = json.loads((root / "report").read_bytes())
            for group in doc["implementations"][0]["groups"]:
                request = group["request"]
                self.assertEqual(group["counts"]["selected"], EXPECTED[tuple(request[k] for k in ("operation", "strictness", "view"))])
            self.assertTrue(doc["implementations"][0]["not_judged"])

    def test_mixed_layout_stops_before_handshake(self) -> None:
        for path, key in (("examples/cases/example.case.000001.json", "schema"), ("registry.json", "schema")):
            snapshot = SnapshotCopy(self)
            document = snapshot.read(path)
            document[key] += ":1"
            snapshot.write(path, document)
            marker = snapshot.root / "wire"
            self.command("run", "--corpus", str(snapshot.root), "--report", str(snapshot.root / "report"),
                         "--", *ADAPTER, "ok", f"record={marker}", expected=1)
            self.assertFalse(marker.exists())
            defect = load_snapshot(snapshot.root).defects[0]
            self.assertEqual(defect.path, path)
            self.assertIn(document[key], defect.message)

    def test_unregistered_case_directory_rejects_the_snapshot(self) -> None:
        snapshot = SnapshotCopy(self)
        path = "retired/cases/example.case.000001.json"
        case = snapshot.read("examples/cases/example.case.000001.json")
        case["schema"] += ":1"
        snapshot.write(path, case)
        loaded = load_snapshot(snapshot.root, Collection.EXAMPLE)
        self.assertFalse(loaded.usable)
        self.assertIn(("retired/cases", "snapshot.unregistered-format"),
                      [(defect.path, defect.code) for defect in loaded.defects])
