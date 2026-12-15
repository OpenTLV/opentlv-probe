# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The file system boundary of a snapshot.

Each test moves a valid file or directory of the snapshot elsewhere and
puts a link in its place, so only the link, never the content, can cause
the defect. Symbolic link tests are skipped where the account cannot create
symbolic links, such as Windows without the privilege; junction tests run
only on Windows.
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest
from pathlib import Path

from helpers import EXAMPLE_2, REGISTRY, SnapshotCopy, codes

from opentlv_probe import Collection, Unusable, load_snapshot
from opentlv_probe.paths import OutsideSnapshot, snapshot_path


def symbolic_link(test: unittest.TestCase, target: Path, link: Path) -> None:
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError) as error:
        test.skipTest(f"cannot create symbolic links here: {error}")


def junction(test: unittest.TestCase, target: Path, link: Path) -> None:
    if sys.platform != "win32":
        test.skipTest("junctions exist only on Windows")
    import _winapi

    _winapi.CreateJunction(str(target), str(link))


class LinkTest(unittest.TestCase):
    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)
        self.outside = self.copy.root.parent / "outside"
        self.outside.mkdir()

    def move_out(self, relative: str) -> tuple[Path, Path]:
        """Move an entry out of the snapshot and return its new and old paths."""
        original = self.copy.path(relative)
        moved = self.outside / original.name
        shutil.move(original, moved)
        return moved, original

    def load(self):
        return load_snapshot(self.copy.root, Collection.EXAMPLE)

    def assert_link_defect(self, snapshot, path: str) -> None:
        self.assertIn(("snapshot.link", path), [(defect.code, defect.path) for defect in snapshot.defects])

    def test_schema_file_linked_outside(self) -> None:
        symbolic_link(self, *self.move_out("schemas/case-1.schema.json"))
        snapshot = self.load()
        self.assert_link_defect(snapshot, "schemas/case-1.schema.json")
        self.assertEqual(snapshot.cases, {})

    def test_case_file_linked_outside(self) -> None:
        symbolic_link(self, *self.move_out(EXAMPLE_2))
        snapshot = self.load()
        self.assert_link_defect(snapshot, EXAMPLE_2)
        self.assertEqual(snapshot.unusable["example.case.000002"].reason, Unusable.DEFECT)
        self.assertEqual(sorted(snapshot.cases), ["example.case.000001", "example.case.000003"])

    def test_registry_linked_outside(self) -> None:
        symbolic_link(self, *self.move_out(REGISTRY))
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assert_link_defect(snapshot, REGISTRY)

    def test_link_inside_the_snapshot_is_also_refused(self) -> None:
        original = self.copy.path("schemas/fixed-1.schema.json")
        moved = self.copy.path("store/fixed-1.schema.json")
        moved.parent.mkdir()
        shutil.move(original, moved)
        symbolic_link(self, moved, original)
        snapshot = self.load()
        self.assert_link_defect(snapshot, "schemas/fixed-1.schema.json")
        self.assertEqual(snapshot.cases, {})

    def test_cases_directory_linked_outside(self) -> None:
        symbolic_link(self, *self.move_out("examples/cases"))
        snapshot = self.load()
        self.assert_link_defect(snapshot, "examples/cases")
        self.assertEqual(snapshot.cases, {})

    def test_schemas_directory_junction(self) -> None:
        junction(self, *self.move_out("schemas"))
        snapshot = self.load()
        self.assertFalse(snapshot.usable)
        self.assertIn("snapshot.link", codes(snapshot))
        self.assertEqual(snapshot.cases, {})

    def test_cases_directory_junction(self) -> None:
        junction(self, *self.move_out("examples/cases"))
        snapshot = self.load()
        self.assert_link_defect(snapshot, "examples/cases")
        self.assertEqual(snapshot.cases, {})

    def test_snapshot_root_may_be_reached_through_a_link(self) -> None:
        link = self.copy.root.parent / "pinned"
        if sys.platform == "win32":
            junction(self, self.copy.root, link)
        else:
            symbolic_link(self, self.copy.root, link)
        snapshot = load_snapshot(link, Collection.EXAMPLE)
        self.assertEqual(snapshot.defects, ())
        self.assertEqual(len(snapshot.cases), 3)
        self.assertEqual(snapshot.root, self.copy.root.resolve())


class EntryKindTest(unittest.TestCase):
    def setUp(self) -> None:
        self.copy = SnapshotCopy(self)

    def test_registry_must_be_a_regular_file(self) -> None:
        self.copy.path(REGISTRY).unlink()
        self.copy.path(REGISTRY).mkdir()
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertFalse(snapshot.usable)
        self.assertEqual(codes(snapshot), ["snapshot.file"])

    def test_case_file_must_be_a_regular_file(self) -> None:
        self.copy.path(EXAMPLE_2).unlink()
        self.copy.path(EXAMPLE_2).mkdir()
        snapshot = load_snapshot(self.copy.root, Collection.EXAMPLE)
        self.assertEqual(snapshot.unusable["example.case.000002"].reason, Unusable.DEFECT)
        self.assertIn("snapshot.file", codes(snapshot))

    def test_only_plain_relative_paths(self) -> None:
        root = self.copy.root.resolve()
        for relative in ("../registry.json", "schemas/../registry.json", "./registry.json", "/registry.json", ""):
            with self.subTest(relative=relative), self.assertRaises(OutsideSnapshot) as context:
                snapshot_path(root, relative)
            self.assertEqual(context.exception.code, "snapshot.path")

    def test_plain_paths_resolve_inside_the_root(self) -> None:
        root = self.copy.root.resolve()
        self.assertEqual(snapshot_path(root, "schemas/case-1.schema.json"), root / "schemas" / "case-1.schema.json")
        self.assertEqual(snapshot_path(root, "examples/cases", directory=True), root / "examples" / "cases")
        with self.assertRaises(FileNotFoundError):
            snapshot_path(root, "registry.json/inner")


if __name__ == "__main__":
    unittest.main()
