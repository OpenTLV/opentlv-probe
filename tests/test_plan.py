# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Execution plans: their content, their rules, and their verification with a snapshot."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import re
import shutil
import unittest
from importlib.resources import files
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import CONFORMANCE_LOG, DEMO_REF, FIRST, SEQUENCE, SNAPSHOT, SnapshotCopy, demo_assertion

from jsonschema import Draft202012Validator

from opentlv_probe import (
    PLAN_SCHEMA,
    Collection,
    PlanVerification,
    SelectionPolicy,
    build_plan,
    load_snapshot,
    plan_text,
    read_plan,
    select,
    verify_plan,
)
from opentlv_probe.cli import main

C1, C2, C3, C4, C5 = (f"demo.flat.{serial:06d}" for serial in range(1, 6))
ALL = [f"{C1}/decode", f"{C1}/first", f"{C2}/decode", f"{C3}/decode"]


def sealed(document: dict[str, Any]) -> dict[str, Any]:
    """Return a plan with the digest that its other members require, calculated without Probe code."""
    covered = {name: value for name, value in document.items() if name != "digest"}
    # For ASCII text, this is the canonical form of RFC 8785.
    text = json.dumps(covered, sort_keys=True, separators=(",", ":"))
    return {**covered, "digest": "sha256:" + hashlib.sha256(text.encode("ascii")).hexdigest()}


def encoded(document: Any) -> bytes:
    return json.dumps(document).encode()


class PlanTest(unittest.TestCase):
    """Plans on synthetic cases.

    | Case | Tags | Checks                     | State      |
    | ---- | ---- | -------------------------- | ---------- |
    | C1   | one  | first: view-first; decode  | active     |
    | C2   | one  | decode                     | active     |
    | C3   | two  | decode                     | active     |
    | C4   | one  | decode                     | deprecated |
    | C5   | one  | decode                     | invalid    |
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.copy = SnapshotCopy(cls)
        cls.copy.add_demo_domain()
        for serial, tag in enumerate(("one", "one", "two", "one", "one"), 1):
            assertions = [demo_assertion("decode")]
            if serial == 1:
                assertions.insert(0, demo_assertion("first", FIRST, requires=["view-first"]))
            path = f"demo/cases/{cls.copy.write_demo_case(serial, assertions)}.json"
            document = cls.copy.read(path)
            document["informative"]["tags"] = [tag]
            cls.copy.write(path, document)
        for case_id, event, reason in ((C4, "deprecate", "retired"), (C5, "invalidate", "incorrect")):
            digest = cls.copy.digest(f"demo/cases/{case_id}.json")
            cls.copy.append_event(CONFORMANCE_LOG, event=event, case=case_id, digest=digest, reason=reason)
        cls.snapshot = load_snapshot(cls.copy.root)

    def changed_copy(self) -> SnapshotCopy:
        result = SnapshotCopy(self)
        shutil.copytree(self.copy.root, result.root, dirs_exist_ok=True)
        return result

    def codes(self, document: Any, root: Path | None = None) -> list[str]:
        snapshot = self.snapshot if root is None else load_snapshot(root)
        result = verify_plan(read_plan(encoded(document)), snapshot)
        self.assertEqual(bool(result.groups), not result.diagnostics)
        return [item.code for item in result.diagnostics]

    def command(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(args, out, err)
        return code, out.getvalue(), err.getvalue()

    # Content

    def test_plan_accounts_for_the_whole_selection(self) -> None:
        plan = build_plan(self.snapshot)
        manifest = {
            path.relative_to(self.copy.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.copy.root.rglob("*")
            if path.is_file()
        }
        content = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(plan["corpus"], {"collection": "conformance", "sha256": content})
        self.assertEqual([check["check_id"] for check in plan["checks"]], ALL)
        for check in plan["checks"]:
            case_id = check["check_id"].partition("/")[0]
            case = self.copy.read(f"demo/cases/{case_id}.json")
            definition = {name: case[name] for name in ("schema", "id", "normative")}
            text = json.dumps(definition, sort_keys=True, separators=(",", ":"))
            self.assertEqual(check["digest"], "sha256:" + hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(check["state"], "active")
        self.assertEqual(
            plan["excluded"], [{"case_id": C4, "reason": "deprecated"}, {"case_id": C5, "reason": "invalid"}]
        )
        self.assertEqual(plan["groups"], [ALL])
        self.assertEqual(plan, sealed(plan))

    def test_equal_inputs_give_equal_bytes(self) -> None:
        other = load_snapshot(self.changed_copy().root)
        descriptors = [(DEMO_REF, "flat", *SEQUENCE.values()), (DEMO_REF, "flat", *FIRST.values())]
        first = build_plan(
            self.snapshot,
            SelectionPolicy.of([C1, C2, C3], requests=descriptors, tags=["one", "two"]),
            [[C1], [C2, C3]],
        )
        second = build_plan(
            other,
            SelectionPolicy.of([C3, C2, C1, C3], requests=descriptors[::-1], tags=["two", "one", "two"]),
            [[f"{C3}/decode", C2], [f"{C1}/first", f"{C1}/decode"]],
        )
        self.assertEqual(plan_text(first), plan_text(second))
        self.assertEqual(first["groups"], [ALL[:2], ALL[2:]])
        self.assertNotEqual(first["digest"], build_plan(self.snapshot)["digest"])

    def test_every_filter_survives_a_round_trip(self) -> None:
        for filters in (
            {},
            {"case_ids": [C2, C4]},
            {"case_ids": [C4], "include_deprecated": True},
            {"formats": [DEMO_REF], "rules": ["flat"], "tags": ["one"]},
            {"required_capabilities": ["view-first"]},
            {"requests": [(DEMO_REF, "flat", *FIRST.values())]},
        ):
            with self.subTest(filters=filters):
                policy = SelectionPolicy.of(**filters)
                text = plan_text(build_plan(self.snapshot, policy))
                saved = read_plan(text.encode())
                self.assertIsNone(saved.diagnostic)
                self.assertEqual(plan_text(saved.document), text)
                self.assertEqual(
                    verify_plan(saved, self.snapshot), PlanVerification((select(self.snapshot, policy).checks,))
                )

    def test_plan_has_no_expectation_and_schema_is_closed(self) -> None:
        text = plan_text(build_plan(self.snapshot))
        for member in ("expect", "outcome", "octets", "configuration"):
            self.assertNotIn(f'"{member}"', text)
        schema = json.loads(
            (files("opentlv_probe") / "execution_plan/schemas/execution-plan-1.schema.json").read_bytes()
        )
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["$id"], PLAN_SCHEMA)
        pending = [schema]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                if item.get("type") == "object":
                    self.assertIs(item["additionalProperties"], False)
                    self.assertEqual(set(item["required"]), set(item["properties"]))
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)

    # Groups

    def test_groups_keep_the_order_and_every_check(self) -> None:
        for groups, expected in (
            ([[C3], [C1, C2]], [ALL[:3], ALL[3:]]),
            ([[name] for name in reversed(ALL)], [[name] for name in ALL]),
            ([[ALL[3], ALL[0]], [ALL[2], ALL[1]]], [[ALL[0], ALL[3]], [ALL[1], ALL[2]]]),
        ):
            with self.subTest(groups=groups):
                plan = build_plan(self.snapshot, groups=groups)
                self.assertEqual(plan["groups"], expected)
                verified = verify_plan(read_plan(encoded(plan)), self.snapshot)
                self.assertEqual([[check.check_id for check in group] for group in verified.groups], expected)

    def test_refused_groups(self) -> None:
        for groups, message in (
            ([], "4 of 4 selected checks are in no group"),
            ([[C1], [C2]], f"1 of 4 selected checks are in no group, first {C3}/decode"),
            ([[C1, C2, C3], []], "a group is empty"),
            ([[C1, C2], [C2, C3]], f"{C2}/decode is named more than once"),
            ([[C1, f"{C1}/first", C2, C3]], f"{C1}/first is named more than once"),
            ([[C1, C2, C3], [C4]], f"{C4} is not a selected check"),
            ([[C1, C2, C3], [f"{C1}/other"]], f"{C1}/other is not a selected check"),
        ):
            with self.subTest(groups=groups), self.assertRaisesRegex(ValueError, re.escape(message)):
                build_plan(self.snapshot, groups=groups)

    def test_refused_selections(self) -> None:
        for policy, message in (
            (SelectionPolicy.of([C4]), "has no check"),
            (SelectionPolicy.of(["demo.flat.000009"]), "has no case demo.flat.000009"),
            (SelectionPolicy.of(tags=["other"]), "has no tag other"),
        ):
            with self.subTest(policy=policy), self.assertRaisesRegex(ValueError, message):
                build_plan(self.snapshot, policy)

    # Rules of a saved plan

    def test_changed_plan_without_a_new_digest_is_refused(self) -> None:
        plan = build_plan(self.snapshot, groups=[[C1], [C2, C3]])
        for change in (
            lambda p: p["corpus"].update(sha256="0" * 64),
            lambda p: p["selection"].update(include_deprecated=True),
            lambda p: p["selection"]["tags"].append("one"),
            lambda p: p["checks"][0].update(digest="sha256:" + "0" * 64),
            lambda p: p["excluded"].pop(),
            lambda p: p.update(groups=[ALL]),
        ):
            document = copy.deepcopy(plan)
            change(document)
            self.assertEqual(self.codes(document), ["plan.digest"])

    def test_contradictions_are_refused_with_their_location(self) -> None:
        plan = build_plan(self.snapshot, SelectionPolicy.of(tags=["one", "two"]), [[C1], [C2, C3]])
        for change, code, location in (
            (lambda p: p["checks"].insert(1, p["checks"][0]), "plan.duplicate", "/checks/1"),
            (lambda p: p["checks"].reverse(), "plan.order", "/checks/1"),
            (lambda p: p["excluded"].reverse(), "plan.order", "/excluded/1"),
            (lambda p: p["excluded"].append(p["excluded"][1]), "plan.duplicate", "/excluded/2"),
            (lambda p: p["selection"]["tags"].reverse(), "plan.order", "/selection/tags/1"),
            (lambda p: p["groups"].reverse(), "plan.order", "/groups/1"),
            (lambda p: p["groups"][0].reverse(), "plan.order", "/groups/0/1"),
            (lambda p: p["groups"].pop(), "plan.grouping", "/groups"),
            (lambda p: p["groups"][1].append(ALL[0]), "plan.grouping", "/groups/1/2"),
            (lambda p: p["groups"][1].append(f"{C4}/decode"), "plan.grouping", "/groups/1/2"),
            (lambda p: p["checks"].pop(), "plan.grouping", "/groups/1/1"),
            (lambda p: p["groups"].append([]), "plan.invalid", "/groups/2"),
            (lambda p: p.update(checks=[]), "plan.invalid", "/checks"),
            (lambda p: p.update(adapter=["program"]), "plan.invalid", "(document)"),
            (lambda p: p["excluded"][0].update(reason="corpus-defect"), "plan.invalid", "/excluded/0/reason"),
            (lambda p: p["checks"][0].update(state="invalid"), "plan.invalid", "/checks/0/state"),
            (lambda p: p["selection"].update(cases=["demo.flat.000000"]), "plan.invalid", "/selection/cases/0"),
            (lambda p: p["selection"].update(tags=["one\n"]), "plan.invalid", "/selection/tags/0"),
            (lambda p: p.update(schema=PLAN_SCHEMA[:-1] + "2"), "plan.unsupported", "/schema"),
            (lambda p: p.pop("schema"), "plan.unsupported", "(document)"),
        ):
            with self.subTest(code=code, location=location):
                document = copy.deepcopy(plan)
                change(document)
                found = read_plan(encoded(sealed(document))).diagnostic
                self.assertEqual((found.code, found.location), (code, location))
                self.assertEqual(self.codes(sealed(document)), [code])

    def test_text_that_is_no_strict_json_is_refused(self) -> None:
        text = plan_text(build_plan(self.snapshot))
        for data, code in (
            (b"", "json.syntax"),
            (b"[]", "plan.unsupported"),
            (text.replace('"schema"', '"digest": "", "schema"', 1).encode(), "json.duplicate-member"),
            (b"\xef\xbb\xbf" + text.encode(), "json.encoding"),
            (b" " * (16 * 1024 * 1024 + 1), "plan.size"),
        ):
            with self.subTest(code=code):
                self.assertEqual(read_plan(data).diagnostic.code, code)

    # Verification with a snapshot

    def test_changed_snapshot_is_refused(self) -> None:
        def tags(target: SnapshotCopy, case_id: str, value: list[str]) -> None:
            document = target.read(f"demo/cases/{case_id}.json")
            document["informative"]["tags"] = value
            target.write(f"demo/cases/{case_id}.json", document)

        def title(target: SnapshotCopy) -> None:
            document = target.read(f"demo/cases/{C1}.json")
            document["informative"]["title"] = "Another title"
            target.write(f"demo/cases/{C1}.json", document)

        def definition(target: SnapshotCopy) -> None:
            document = target.read(f"demo/cases/{C1}.json")
            document["normative"]["input"]["octets"] = "0103"
            target.write(f"demo/cases/{C1}.json", document)

        def event(target: SnapshotCopy, name: str, reason: str) -> None:
            digest = target.digest(f"demo/cases/{C2}.json")
            target.append_event(CONFORMANCE_LOG, event=name, case=C2, digest=digest, reason=reason)

        def other_collection(target: SnapshotCopy) -> None:
            document = target.read("examples/cases/example.case.000001.json")
            document["informative"]["title"] = "Another title"
            target.write("examples/cases/example.case.000001.json", document)

        for name, change, expected in (
            # The definition digest covers neither tags nor titles.
            ("title", title, []),
            ("same tag selection", lambda c: tags(c, C2, ["one", "two"]), []),
            ("tag removed", lambda c: tags(c, C2, ["two"]), ["plan.check-missing"]),
            ("tag added", lambda c: tags(c, C3, ["one"]), ["plan.check-added"]),
            ("no tag left", lambda c: [tags(c, i, []) for i in (C1, C2, C4, C5)],
             ["plan.filter", *["plan.check-missing"] * 3, *["plan.exclusion"] * 2]),
            ("definition", definition, ["plan.definition"] * 2),
            ("deprecated", lambda c: event(c, "deprecate", "retired"), ["plan.check-missing", "plan.exclusion"]),
            ("invalidated", lambda c: event(c, "invalidate", "incorrect"), ["plan.check-missing", "plan.exclusion"]),
            ("other collection", other_collection, []),
        ):
            with self.subTest(name=name):
                plan = build_plan(self.snapshot, SelectionPolicy.of(tags=["one"]))
                target = self.changed_copy()
                change(target)
                self.assertEqual(self.codes(plan, target.root), ["plan.snapshot", *expected])
                # With the digest of the new snapshot, only an unchanged selection is verified.
                plan["corpus"]["sha256"] = load_snapshot(target.root).inputs.content
                self.assertEqual(self.codes(sealed(plan), target.root), expected)

    def test_planned_deprecated_case_that_becomes_active_or_invalid(self) -> None:
        plan = build_plan(self.snapshot, SelectionPolicy.of([C4], True))
        self.assertEqual(plan["checks"][0]["state"], "deprecated")
        plan["checks"][0]["state"] = "active"
        self.assertEqual(self.codes(sealed(plan)), ["plan.lifecycle"])
        target = self.changed_copy()
        digest = target.digest(f"demo/cases/{C4}.json")
        target.append_event(CONFORMANCE_LOG, event="invalidate", case=C4, digest=digest, reason="incorrect")
        plan = build_plan(self.snapshot, SelectionPolicy.of([C4], True))
        self.assertEqual(self.codes(plan, target.root), ["plan.snapshot", "plan.check-missing", "plan.exclusion"])

    def test_forged_plans_are_refused(self) -> None:
        plan = build_plan(self.snapshot, groups=[[C1], [C2, C3]])
        for change, expected in (
            (lambda p: p["checks"][0].update(digest="sha256:" + "0" * 64), ["plan.definition"]),
            (lambda p: (p["checks"].pop(), p["groups"][1].pop()), ["plan.check-added"]),
            (lambda p: p["excluded"].pop(), ["plan.exclusion"]),
            (lambda p: p["excluded"][0].update(reason="invalid"), ["plan.exclusion"]),
            (lambda p: p["selection"].update(include_deprecated=True), ["plan.check-added", "plan.exclusion"]),
            (lambda p: p["selection"]["cases"].append("demo.flat.000009"),
             ["plan.filter", *["plan.check-missing"] * 4, *["plan.exclusion"] * 2]),
        ):
            with self.subTest(expected=expected):
                document = copy.deepcopy(plan)
                change(document)
                self.assertEqual(self.codes(sealed(document)), expected)

    def test_other_collection_and_defects_are_refused(self) -> None:
        plan = build_plan(self.snapshot)
        example = load_snapshot(self.copy.root, Collection.EXAMPLE)
        found = verify_plan(read_plan(encoded(plan)), example)
        self.assertEqual([item.code for item in found.diagnostics], ["plan.collection"])
        for name, data in ((f"demo/cases/{C3}.json", b"{}"), ("demo/cases/notes.txt", b"")):
            with self.subTest(name=name):
                target = self.changed_copy()
                target.write_bytes(name, data)
                self.assertEqual(self.codes(plan, target.root), ["plan.snapshot-defect"])
                with self.assertRaisesRegex(ValueError, "Corpus defects"):
                    build_plan(load_snapshot(target.root))
        # A defect of a single case leaves the collection usable, and still gives no plan.
        target = self.changed_copy()
        document = target.read(f"demo/cases/{C3}.json")
        document["informative"]["title"] = ""
        target.write(f"demo/cases/{C3}.json", document)
        self.assertTrue(load_snapshot(target.root).usable)
        self.assertEqual(self.codes(plan, target.root), ["plan.snapshot-defect"])

    # Commands

    def test_commands_agree_with_the_python_api_and_start_nothing(self) -> None:
        path = self.copy.root.parent / "plan.json"
        corpus = ("--corpus", str(self.copy.root))
        refuse = mock.Mock(side_effect=AssertionError("a process or connection was started"))
        for options, policy, groups in (
            ([], SelectionPolicy(), None),
            (["--tag", "one", "--independent", "cases"], SelectionPolicy.of(tags=["one"]), [[C1], [C2]]),
            (["--independent", "checks"], SelectionPolicy(), [[name] for name in ALL]),
            (["--group", C3, "--group", C2, C1], SelectionPolicy(), [[C1, C2], [C3]]),
        ):
            with self.subTest(options=options), mock.patch("subprocess.Popen", refuse), mock.patch("socket.socket", refuse):
                plan = build_plan(self.snapshot, policy, groups)
                lines = "".join(
                    f"{index}\t{name}\t{check['digest']}\t{check['state']}\n"
                    for index, group in enumerate(plan["groups"])
                    for name in group
                    for check in plan["checks"]
                    if check["check_id"] == name
                )
                code, out, err = self.command("plan", *corpus, *options)
                self.assertEqual((code, out), (0, lines))
                self.assertIn(f"plan: {plan['digest']}: {len(plan['checks'])} checks in {len(plan['groups'])} group", err)
                self.assertEqual(self.command("plan", *corpus, *options, "--json", "-")[:2], (0, plan_text(plan)))
                self.assertEqual(self.command("plan", *corpus, *options, "--json", str(path))[:2], (0, ""))
                self.assertEqual(path.read_bytes(), plan_text(plan).encode())
                self.assertEqual(self.command("verify-plan", str(path), *corpus)[:2], (0, lines))
                self.assertEqual(path.read_bytes(), plan_text(plan).encode())

    def test_commands_select_the_recorded_collection(self) -> None:
        path = self.copy.root.parent / "example.json"
        corpus = ("--corpus", str(SNAPSHOT))
        self.assertEqual(self.command("plan", *corpus, "--collection", "example", "--json", str(path))[0], 0)
        code, out, err = self.command("verify-plan", str(path), *corpus)
        self.assertEqual((code, len(out.splitlines())), (0, 2))
        self.assertIn("note: example cases are never conformance evidence", err)

    def test_exit_codes(self) -> None:
        directory = self.copy.root.parent
        path, bad, stale = directory / "good.json", directory / "bad.json", self.changed_copy()
        path.write_text(plan_text(build_plan(self.snapshot)), encoding="utf-8")
        bad.write_bytes(b"{}")
        stale.write_bytes("demo/cases/notes.txt", b"")
        defective = self.changed_copy()
        document = defective.read(f"demo/cases/{C3}.json")
        document["informative"]["title"] = ""
        defective.write(f"demo/cases/{C3}.json", document)
        root, unused = str(self.copy.root), directory / "unused.json"
        for args, expected, message in (
            (["plan", "--corpus", root, "--case", C4], 1, "no plan was made: the selection has no check"),
            (["plan", "--corpus", str(stale.root)], 1, "cannot be used: found 1 Corpus defect"),
            (["plan", "--corpus", str(defective.root)], 1, "no plan was made: the snapshot has Corpus defects"),
            (["plan", "--corpus", root, "--tag", "other"], 2, "has no tag other"),
            (["plan", "--corpus", root, "--group", C1], 2, "2 of 4 selected checks are in no group"),
            (["plan", "--corpus", root, "--group", C1, "--independent", "cases"], 2, "not allowed with"),
            (["plan", "--corpus", str(directory / "none")], 2, "is not a directory"),
            (["verify-plan", str(bad), "--corpus", root], 1, "plan.unsupported"),
            (["verify-plan", str(bad), "--corpus", str(directory / "none")], 2, "is not a directory"),
            (["verify-plan", str(path), "--corpus", str(stale.root)], 1, "plan: not verified"),
            (["verify-plan", str(directory / "none.json"), "--corpus", root], 2, "cannot read the plan"),
            (["verify-plan", str(path)], 2, "--corpus"),
        ):
            with self.subTest(args=args):
                extra = ["--json", str(unused)] if args[0] == "plan" else []
                code, out, err = self.command(*args, *extra)
                self.assertEqual((code, out), (expected, ""), err)
                self.assertIn(message, err)
                self.assertFalse(unused.exists())
        code, _, err = self.command("plan", "--corpus", root, "--json", str(directory / "none" / "plan.json"))
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err)

    def test_many_differences_are_shortened(self) -> None:
        plan = build_plan(self.snapshot)
        plan["excluded"] = [{"case_id": f"demo.other.{n:06d}", "reason": "invalid"} for n in range(1, 31)]
        path = self.copy.root.parent / "many.json"
        path.write_bytes(encoded(sealed(plan)))
        code, _, err = self.command("verify-plan", str(path), "--corpus", str(self.copy.root))
        self.assertEqual((code, err.count("plan.exclusion")), (1, 20))
        self.assertIn(": 12 more\n", err)


if __name__ == "__main__":
    unittest.main()
