# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline loading and validation of a Corpus snapshot."""

from __future__ import annotations

import unittest

from helpers import (
    DIGEST_CLAUSE_REMOVED,
    DIGEST_COMPLETE,
    DIGEST_EXAMPLE_2,
    DIGEST_EXAMPLE_3,
    EXAMPLE_1,
    EXAMPLE_2,
    EXAMPLE_LOG,
    FIRST,
    REGISTRY,
    SNAPSHOT,
    SnapshotCopy,
    codes,
    demo_assertion,
    demo_case,
)

from opentlv_probe import (
    Collection,
    Projection,
    Revision,
    SnapshotNotFound,
    State,
    Unusable,
    load_snapshot,
)


class PinnedSnapshotTest(unittest.TestCase):
    """The unmodified pinned release."""

    def test_example_collection_projects_the_published_lifecycle(self) -> None:
        snapshot = load_snapshot(SNAPSHOT, Collection.EXAMPLE)
        self.assertTrue(snapshot.usable)
        self.assertEqual(snapshot.defects, ())
        self.assertEqual(snapshot.unusable, {})
        projections = {case_id: case.projection for case_id, case in snapshot.cases.items()}
        self.assertEqual(
            projections,
            {
                "example.case.000001": Projection(
                    State.ACTIVE, DIGEST_COMPLETE, None, (Revision(DIGEST_CLAUSE_REMOVED, "correction"),)
                ),
                "example.case.000002": Projection(State.ACTIVE, DIGEST_EXAMPLE_2),
                "example.case.000003": Projection(State.DEPRECATED, DIGEST_EXAMPLE_3),
            },
        )

    def test_pinned_conformance_collection(self) -> None:
        snapshot = load_snapshot(SNAPSHOT)
        self.assertTrue(snapshot.usable)
        self.assertEqual(snapshot.collection, Collection.CONFORMANCE)
        self.assertEqual(set(snapshot.cases), {f"fixed.flat.{i:06d}" for i in range(1, 19)})
        self.assertEqual((snapshot.unusable, snapshot.defects), ({}, ()))

    def test_missing_snapshot_directory(self) -> None:
        with self.assertRaises(SnapshotNotFound):
            load_snapshot(SNAPSHOT / "missing")


class InvalidCaseTest(unittest.TestCase):
    """Invalid case files are Corpus defects and never usable."""

    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)

    def load(self):
        return load_snapshot(self.copy.root, Collection.EXAMPLE)

    def assert_case_defect(self, case_id: str, code: str) -> None:
        snapshot = self.load()
        self.assertTrue(snapshot.usable)
        self.assertNotIn(case_id, snapshot.cases)
        self.assertEqual(snapshot.unusable[case_id].reason, Unusable.DEFECT)
        self.assertIn(code, [defect.code for defect in snapshot.defects if defect.case_id == case_id])

    def test_strict_json_violation(self) -> None:
        text = self.copy.path(EXAMPLE_2).read_text(encoding="utf-8")
        self.copy.write_bytes(EXAMPLE_2, text.replace('"width": 8,', '"width": 8.0,', 1).encode())
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertIn("json.number", codes(snapshot))

    def test_duplicate_member(self) -> None:
        text = self.copy.path(EXAMPLE_2).read_text(encoding="utf-8")
        self.copy.write_bytes(EXAMPLE_2, text.replace('"id":', '"id": "x", "id":', 1).encode())
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertIn("json.duplicate-member", codes(snapshot))

    def test_case_schema_violation(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["extra"] = True
        self.copy.write(EXAMPLE_2, document)
        self.assert_case_defect("example.case.000002", "case.schema")

    def test_payload_schema_violation(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["normative"]["input"]["octets"] = document["normative"]["input"]["octets"].upper()
        self.copy.write(EXAMPLE_2, document)
        self.assert_case_defect("example.case.000002", "case.payload")

    def test_file_name_must_match_the_id(self) -> None:
        self.copy.write("examples/cases/example.case.000003.json", self.copy.read(EXAMPLE_2))
        self.assert_case_defect("example.case.000003", "case.path")

    def test_serial_must_be_allocated(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["id"] = "example.case.000004"
        self.copy.write("examples/cases/example.case.000004.json", document)
        self.assert_case_defect("example.case.000004", "case.serial")

    def test_namespace_must_belong_to_the_collection(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["id"] = "fixed.flat.000001"
        self.copy.write("examples/cases/fixed.flat.000001.json", document)
        self.assert_case_defect("fixed.flat.000001", "case.namespace")

    def test_related_case_must_exist(self) -> None:
        document = self.copy.read(EXAMPLE_1)
        document["informative"]["related"] = ["example.case.000004"]
        self.copy.write(EXAMPLE_1, document)
        self.assert_case_defect("example.case.000001", "case.related")

    def test_removed_key_is_never_reused(self) -> None:
        log = self.copy.read(EXAMPLE_LOG)
        log["events"][0]["removed_keys"] = ["decode"]
        self.copy.write(EXAMPLE_LOG, log)
        self.assert_case_defect("example.case.000001", "case.removed-key")

    def test_other_files_in_the_cases_directory(self) -> None:
        self.copy.write_bytes("examples/cases/notes.txt", b"notes\n")
        self.copy.write("examples/cases/example.case.000000.json", self.copy.read(EXAMPLE_2))
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertIn("case.path", codes(snapshot))
        self.assertFalse(snapshot.cases)

    def test_numbered_case_schema_rejects_snapshot(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["schema"] = "urn:opentlv:corpus:schema:case:2"
        self.copy.write(EXAMPLE_2, document)
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertIn("snapshot.numbered-identity", codes(snapshot))

    def test_unreadable_case_rejects_snapshot(self) -> None:
        self.copy.write_bytes(EXAMPLE_2, b"{")
        snapshot = self.load()
        self.assertEqual(snapshot.cases, {})


class RegistryAndSchemaTest(unittest.TestCase):
    """An invalid registry, log, or schema makes the collection unusable."""

    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)

    def assert_unusable(self, code: str, collection: Collection = Collection.EXAMPLE) -> None:
        snapshot = load_snapshot(self.copy.root, collection)
        self.assertFalse(snapshot.usable)
        self.assertEqual(snapshot.cases, {})
        self.assertIn(code, codes(snapshot))

    def edit_registry(self, edit) -> None:
        registry = self.copy.read(REGISTRY)
        edit(registry)
        self.copy.write(REGISTRY, registry)

    def test_registry_schema_violation(self) -> None:
        self.edit_registry(lambda registry: registry.pop("licenses"))
        self.assert_unusable("registry.schema")

    def test_unsupported_registry_schema(self) -> None:
        self.edit_registry(lambda registry: registry.update(schema="urn:opentlv:corpus:schema:registry:2"))
        self.assert_unusable("snapshot.numbered-identity")

    def test_missing_registry(self) -> None:
        self.copy.path(REGISTRY).unlink()
        self.assert_unusable("snapshot.missing")

    def test_duplicate_registry_entry(self) -> None:
        self.edit_registry(lambda registry: registry["namespaces"].append(dict(registry["namespaces"][1])))
        self.assert_unusable("registry.duplicate")

    def test_reason_hierarchy(self) -> None:
        self.edit_registry(
            lambda registry: registry["reasons"].append(
                {"id": "other.value", "parent": "truncated", "description": "Misplaced child"}
            )
        )
        self.assert_unusable("registry.reason")

    def test_edition_lists_every_ancestor(self) -> None:
        self.edit_registry(lambda registry: registry["standards"][0]["rules"][0]["requests"][0]["reasons"].remove("truncated.header"))
        self.assert_unusable("registry.reason")

    def test_payload_schema_matches_the_edition(self) -> None:
        self.edit_registry(
            lambda registry: registry["standards"][0].update(payload_schema="urn:opentlv:corpus:schema:other")
        )
        self.assert_unusable("snapshot.identity-mismatch")

    def test_lifecycle_log_of_another_collection(self) -> None:
        log = self.copy.read(EXAMPLE_LOG)
        log["collection"] = "conformance"
        self.copy.write(EXAMPLE_LOG, log)
        self.assert_unusable("lifecycle.collection")

    def test_unsupported_lifecycle_schema(self) -> None:
        log = self.copy.read(EXAMPLE_LOG)
        log["schema"] = "urn:opentlv:corpus:schema:lifecycle:2"
        self.copy.write(EXAMPLE_LOG, log)
        self.assert_unusable("snapshot.numbered-identity")

    def test_lifecycle_schema_violation(self) -> None:
        log = self.copy.read(EXAMPLE_LOG)
        del log["events"][1]["review"]
        self.copy.write(EXAMPLE_LOG, log)
        self.assert_unusable("lifecycle.schema")

    def test_missing_payload_schema(self) -> None:
        self.copy.path("schemas/fixed.schema.json").unlink()
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertEqual(snapshot.cases, {})
        self.assertIn("snapshot.schema-files", codes(snapshot))
        self.assertFalse(snapshot.usable)

    def test_schema_must_be_self_contained(self) -> None:
        schema = self.copy.read("schemas/fixed.schema.json")
        schema["allOf"] = [{"$ref": "https://example.com/other.schema.json"}]
        self.copy.write("schemas/fixed.schema.json", schema)
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertEqual(snapshot.cases, {})
        self.assertIn("schema.reference", codes(snapshot))

    def test_schema_identity_must_match(self) -> None:
        schema = self.copy.read("schemas/case.schema.json")
        schema["$id"] = "urn:opentlv:corpus:schema:case:9"
        self.copy.write("schemas/case.schema.json", schema)
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertEqual(snapshot.cases, {})
        self.assertIn("snapshot.numbered-identity", codes(snapshot))

    def test_schema_must_use_draft_2020_12(self) -> None:
        schema = self.copy.read("schemas/case.schema.json")
        schema["$schema"] = "http://json-schema.org/draft-07/schema#"
        self.copy.write("schemas/case.schema.json", schema)
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertEqual(snapshot.cases, {})
        self.assertIn("schema.dialect", codes(snapshot))

    def test_date_format_is_checked(self) -> None:
        document = self.copy.read(EXAMPLE_2)
        document["informative"]["oracle"]["review"]["date"] = "2026-02-30"
        self.copy.write(EXAMPLE_2, document)
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertEqual(snapshot.unusable["example.case.000002"].reason, Unusable.DEFECT)


class GenericDomainTest(unittest.TestCase):
    """A second, synthetic domain is loaded through the registry alone."""

    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)
        self.copy.add_demo_domain()

    def load(self):
        return load_snapshot(self.copy.root)

    def test_registry_selects_the_payload_schema_and_directory(self) -> None:
        case_id = self.copy.write_demo_case(
            1, [demo_assertion("decode"), demo_assertion("first", FIRST, requires=["view-first"])]
        )
        snapshot = self.load()
        self.assertEqual(snapshot.defects, ())
        case = snapshot.cases[case_id]
        self.assertEqual(case.path, f"demo/cases/{case_id}.json")
        self.assertEqual([check.check_id for check in case.checks()], [f"{case_id}/decode", f"{case_id}/first"])
        self.assertEqual(case.checks()[1].requires, frozenset({"view-first"}))

    def test_payload_schema_is_applied(self) -> None:
        schema = self.copy.read("schemas/demo.schema.json")
        schema["properties"] = {"normative": {"properties": {"input": {"required": ["bits"]}}}}
        self.copy.write("schemas/demo.schema.json", schema)
        case_id = self.copy.write_demo_case(1)
        snapshot = self.load()
        self.assertIn("case.payload", codes(snapshot))
        self.assertNotIn(case_id, snapshot.cases)

    def assert_defect(self, assertions, code: str) -> None:
        case_id = self.copy.write_demo_case(1, assertions)
        snapshot = self.load()
        self.assertNotIn(case_id, snapshot.cases)
        self.assertIn(code, codes(snapshot))

    def test_unregistered_request(self) -> None:
        request = {"operation": "encode", "strictness": "strict", "view": "sequence"}
        self.assert_defect([demo_assertion("encode", request)], "case.request")

    def test_vocabulary_belongs_to_the_individual_request(self) -> None:
        registry = self.copy.read(REGISTRY)
        sequence, _ = registry["standards"][-1]["rules"][0]["requests"]
        sequence.update(clauses=["demo.layout"], capabilities=[], reasons=["truncated"])
        self.copy.write(REGISTRY, registry)
        attributes = {"clauses": ["demo.first"], "requires": ["view-first"],
                      "result": {"outcome": "reject", "reason": "truncated.value"}}
        case_id = self.copy.write_demo_case(1, [demo_assertion("first", FIRST, **attributes)])
        self.assertIn(case_id, self.load().cases)
        self.copy.write_demo_case(1, [demo_assertion("sequence", **attributes)])
        snapshot = self.load()
        self.assertNotIn(case_id, snapshot.cases)
        self.assertEqual(set(codes(snapshot)), {"case.clause", "case.reason", "case.capability"})

    def test_unregistered_clause(self) -> None:
        self.assert_defect([demo_assertion("decode", clauses=["element.tag"])], "case.clause")

    def test_unregistered_capability(self) -> None:
        self.assert_defect([demo_assertion("decode", requires=["view-last"])], "case.capability")

    def test_expected_reason_must_be_a_leaf_of_the_edition(self) -> None:
        reject = {"outcome": "reject", "reason": "truncated"}
        self.assert_defect([demo_assertion("decode", result=reject)], "case.reason")

    def test_reason_of_another_edition_is_not_registered_here(self) -> None:
        reject = {"outcome": "reject", "reason": "truncated.header.tag"}
        self.assert_defect([demo_assertion("decode", result=reject)], "case.reason")

    def test_leaf_reason_is_accepted(self) -> None:
        case_id = self.copy.write_demo_case(
            1, [demo_assertion("decode", result={"outcome": "reject", "reason": "truncated.value"})]
        )
        self.assertIn(case_id, self.load().cases)

    def test_duplicate_assertion_key(self) -> None:
        self.assert_defect(
            [demo_assertion("decode"), demo_assertion("decode", FIRST, requires=["view-first"])], "case.duplicate-key"
        )

    def test_redundant_assertions(self) -> None:
        self.assert_defect([demo_assertion("decode"), demo_assertion("again")], "case.redundant-assertion")

    def test_case_in_another_domain_directory(self) -> None:
        document = demo_case("demo.flat.000001")
        self.copy.write("fixed/cases/demo.flat.000001.json", document)
        snapshot = self.load()
        self.assertIn("case.path", codes(snapshot))
        self.assertEqual(snapshot.cases, {})

    def test_case_id_used_by_two_files(self) -> None:
        self.copy.write_demo_case(1)
        self.copy.write("fixed/cases/demo.flat.000001.json", demo_case("demo.flat.000001"))
        snapshot = self.load()
        self.assertEqual(codes(snapshot).count("case.duplicate-id"), 2)
        self.assertEqual(snapshot.cases, {})

    def test_namespace_must_permit_the_standard(self) -> None:
        document = demo_case("fixed.flat.000001")
        registry = self.copy.read(REGISTRY)
        registry["namespaces"][0]["highest_serial"] = 1
        self.copy.write(REGISTRY, registry)
        self.copy.write("demo/cases/fixed.flat.000001.json", document)
        self.assertIn("case.namespace", codes(self.load()))

    def test_unregistered_standard(self) -> None:
        document = demo_case("demo.flat.000001")
        document["normative"]["standard"]["ref"] = "urn:opentlv:corpus:standard:missing"
        self.copy.write("demo/cases/demo.flat.000001.json", document)
        self.assertIn("case.standard", codes(self.load()))

    def test_missing_payload_schema_file(self) -> None:
        self.copy.path("schemas/demo.schema.json").unlink()
        self.copy.write_demo_case(1)
        self.assertIn("snapshot.schema-files", codes(self.load()))


if __name__ == "__main__":
    unittest.main()
