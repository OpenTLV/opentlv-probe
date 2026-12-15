# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Lifecycle projection and digest binding.

The example collection tests bind events to the published digests of the
example cases. The conformance tests of the phase boundary use synthetic
cases, whose digests only serve to build a well-formed log.
"""

from __future__ import annotations

import unittest

from helpers import (
    CONFORMANCE_LOG,
    DIGEST_CLAUSE_REMOVED,
    DIGEST_COMPLETE,
    DIGEST_EXAMPLE_2,
    DIGEST_EXAMPLE_3,
    DIGEST_SUBJECT_CHANGED,
    EXAMPLE_1,
    EXAMPLE_3,
    EXAMPLE_LOG,
    SnapshotCopy,
    codes,
)

from opentlv_probe import Collection, Revision, State, Unusable, load_snapshot


class ExampleLifecycleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)

    def load(self):
        return load_snapshot(self.copy.root, Collection.EXAMPLE)

    def test_revision_binds_the_current_case_to_the_revised_digest(self) -> None:
        case = self.load().cases["example.case.000001"]
        self.assertEqual(case.digest, DIGEST_COMPLETE)
        self.assertEqual(case.projection.history, (Revision(DIGEST_CLAUSE_REMOVED, "correction"),))

    def test_case_that_matches_only_the_superseded_digest_is_rejected(self) -> None:
        document = self.copy.read(EXAMPLE_1)
        document["normative"]["assertions"][0]["clauses"].remove("representation.tag")
        self.copy.write(EXAMPLE_1, document)
        snapshot = self.load()
        self.assertEqual(snapshot.unusable["example.case.000001"].reason, Unusable.DEFECT)
        self.assertIn("lifecycle.digest", codes(snapshot))

    def test_deprecation_binds_the_deprecation_digest(self) -> None:
        case = self.load().cases["example.case.000003"]
        self.assertEqual((case.state, case.digest), (State.DEPRECATED, DIGEST_EXAMPLE_3))

    def test_tampered_normative_definition_is_rejected(self) -> None:
        document = self.copy.read(EXAMPLE_1)
        document["normative"]["input"]["octets"] = "0000000034120001aa34120002bbcd"
        document["normative"]["assertions"][0]["expect"]["result"]["elements"][2]["value"] = "bbcd"
        self.copy.write(EXAMPLE_1, document)
        snapshot = self.load()
        self.assertNotIn("example.case.000001", snapshot.cases)
        (defect,) = [defect for defect in snapshot.defects if defect.case_id == "example.case.000001"]
        self.assertEqual((defect.path, defect.code), (EXAMPLE_LOG, "lifecycle.digest"))
        self.assertIn(DIGEST_SUBJECT_CHANGED, defect.message)
        self.assertEqual(sorted(snapshot.cases), ["example.case.000002", "example.case.000003"])

    def test_tampered_deprecated_case_is_rejected(self) -> None:
        document = self.copy.read(EXAMPLE_3)
        document["normative"]["input"]["octets"] = "10ffffffffffffffff0000"
        self.copy.write(EXAMPLE_3, document)
        self.assertEqual(self.load().unusable["example.case.000003"].reason, Unusable.DEFECT)

    def test_informative_change_keeps_the_binding(self) -> None:
        document = self.copy.read(EXAMPLE_1)
        document["informative"]["title"] = "Another title"
        document["informative"]["tags"].append("zz-added")
        self.copy.write(EXAMPLE_1, document)
        snapshot = self.load()
        self.assertEqual(snapshot.defects, ())
        self.assertEqual(snapshot.cases["example.case.000001"].digest, DIGEST_COMPLETE)

    def test_formatting_keeps_the_binding(self) -> None:
        document = self.copy.read(EXAMPLE_1)
        self.copy.write(EXAMPLE_1, dict(reversed(list(document.items()))), compact=True)
        snapshot = self.load()
        self.assertEqual(snapshot.defects, ())
        self.assertEqual(snapshot.cases["example.case.000001"].digest, DIGEST_COMPLETE)

    def test_tampered_log_digest_is_rejected(self) -> None:
        log = self.copy.read(EXAMPLE_LOG)
        log["events"][0]["revised_digest"] = DIGEST_SUBJECT_CHANGED
        self.copy.write(EXAMPLE_LOG, log)
        self.assertIn("lifecycle.digest", codes(self.load()))

    def test_event_not_bound_to_the_current_digest(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="deprecate", case="example.case.000001", digest=DIGEST_CLAUSE_REMOVED, reason="retired"
        )
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertEqual(codes(snapshot), ["lifecycle.digest"])

    def test_events_apply_in_seq_order(self) -> None:
        log = self.copy.read(EXAMPLE_LOG)
        log["events"][1]["seq"] = 3
        self.copy.write(EXAMPLE_LOG, log)
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertEqual(codes(snapshot), ["lifecycle.seq"])

    def test_transition_must_be_permitted(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="reinstate", case="example.case.000002", digest=DIGEST_EXAMPLE_2, reason="reconsidered"
        )
        self.assertEqual(codes(self.load()), ["lifecycle.transition"])

    def test_invalid_case_is_terminal(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="invalidate", case="example.case.000002", digest=DIGEST_EXAMPLE_2, reason="incorrect"
        )
        self.copy.append_event(
            EXAMPLE_LOG,
            event="revise",
            case="example.case.000002",
            digest=DIGEST_EXAMPLE_2,
            revised_digest=DIGEST_EXAMPLE_2,
            reason="correction",
        )
        self.assertEqual(codes(self.load()), ["lifecycle.transition"])

    def test_event_for_an_unknown_case(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="deprecate", case="example.case.000004", digest=DIGEST_EXAMPLE_2, reason="retired"
        )
        self.assertEqual(codes(self.load()), ["lifecycle.case"])

    def test_replacement_must_be_active(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG,
            event="deprecate",
            case="example.case.000002",
            digest=DIGEST_EXAMPLE_2,
            replacement="example.case.000003",
            reason="superseded",
        )
        self.assertEqual(codes(self.load()), ["lifecycle.replacement"])

    def test_replacement_must_be_another_case(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG,
            event="deprecate",
            case="example.case.000002",
            digest=DIGEST_EXAMPLE_2,
            replacement="example.case.000002",
            reason="duplicate",
        )
        self.assertEqual(codes(self.load()), ["lifecycle.replacement"])

    def test_deprecation_records_the_replacement(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG,
            event="deprecate",
            case="example.case.000002",
            digest=DIGEST_EXAMPLE_2,
            replacement="example.case.000001",
            reason="superseded",
        )
        case = self.load().cases["example.case.000002"]
        self.assertEqual((case.state, case.projection.replacement), (State.DEPRECATED, "example.case.000001"))

    def test_reinstatement_clears_the_deprecation(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="reinstate", case="example.case.000003", digest=DIGEST_EXAMPLE_3, reason="reconsidered"
        )
        case = self.load().cases["example.case.000003"]
        self.assertEqual((case.state, case.projection.replacement), (State.ACTIVE, None))

    def test_invalidation_of_a_deprecated_case(self) -> None:
        self.copy.append_event(
            EXAMPLE_LOG, event="invalidate", case="example.case.000003", digest=DIGEST_EXAMPLE_3, reason="unjustified"
        )
        self.assertEqual(self.load().cases["example.case.000003"].state, State.INVALID)


class PhaseBoundaryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)
        self.copy.add_demo_domain()

    def write_log(self, events: list, after_seq: int) -> None:
        log = self.copy.read(CONFORMANCE_LOG)
        log["stable"] = {"release": "1.0.0", "after_seq": after_seq}
        log["events"] = events
        self.copy.write(CONFORMANCE_LOG, log)

    def test_boundary_after_the_last_event(self) -> None:
        self.write_log([], 1)
        self.assertEqual(codes(load_snapshot(self.copy.root)), ["lifecycle.stable"])

    def test_correction_after_the_boundary(self) -> None:
        case_id = self.copy.write_demo_case(1)
        digest = self.copy.digest(f"demo/cases/{case_id}.json")
        self.write_log([], 0)
        self.copy.append_event(
            CONFORMANCE_LOG,
            event="revise",
            case=case_id,
            digest="sha256:" + "0" * 64,
            revised_digest=digest,
            reason="correction",
        )
        self.assertEqual(codes(load_snapshot(self.copy.root)), ["lifecycle.stable"])

    def test_migration_after_the_boundary(self) -> None:
        case_id = self.copy.write_demo_case(1)
        digest = self.copy.digest(f"demo/cases/{case_id}.json")
        self.write_log([], 0)
        self.copy.append_event(
            CONFORMANCE_LOG,
            event="revise",
            case=case_id,
            digest="sha256:" + "0" * 64,
            revised_digest=digest,
            reason="migration",
        )
        snapshot = load_snapshot(self.copy.root)
        self.assertEqual(snapshot.defects, ())
        self.assertEqual(snapshot.cases[case_id].projection.history[0].reason, "migration")


class LogLayoutTest(unittest.TestCase):
    def test_log_must_be_strict_json(self) -> None:
        copy = SnapshotCopy(self)
        text = copy.path(EXAMPLE_LOG).read_text(encoding="utf-8")
        copy.write_bytes(EXAMPLE_LOG, text.replace('"seq": 2', '"seq": 2.0').encode())
        snapshot = load_snapshot(copy.root, Collection.EXAMPLE)
        self.assertFalse(snapshot.usable)
        self.assertEqual(codes(snapshot), ["json.number"])


if __name__ == "__main__":
    unittest.main()
