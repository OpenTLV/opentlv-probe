# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The release asset tool: versions, reproducible builds, the asset contract, and attachment."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release_assets", ROOT / "scripts" / "release_assets.py")
assets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(assets)

GIT_ENVIRONMENT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
WHEEL = "opentlv_probe-1.0.0rc1-py3-none-any.whl"
SDIST = "opentlv_probe-1.0.0rc1.tar.gz"


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ("git", "-C", str(root), "-c", "user.name=Release Test", "-c", "user.email=release@example.invalid",
         "-c", "commit.gpgsign=false", *args),
        capture_output=True, text=True, env={**os.environ, **GIT_ENVIRONMENT},
    )
    if result.returncode:
        raise AssertionError(f"git {args} failed: {result.stderr}")
    return result.stdout.strip()


def make_project(root: Path, version: str) -> str:
    """Commit a minimal copy of the Probe package with the given package version and return its SHA."""
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    declared = assets.project(pyproject.encode())["version"]
    (root / "src" / "opentlv_probe").mkdir(parents=True)
    (root / "pyproject.toml").write_bytes(pyproject.replace(f'version = "{declared}"', f'version = "{version}"').encode())
    (root / "LICENSE").write_bytes((ROOT / "LICENSE").read_bytes())
    (root / "README.md").write_bytes(b"# OpenTLV Probe\n")
    (root / "src" / "opentlv_probe" / "__init__.py").write_bytes(b'"""Probe."""\n')
    (root / "src" / "opentlv_probe" / "cli.py").write_bytes(b"def run():\n    return 0\n")
    (root / "src" / "opentlv_probe" / "py.typed").write_bytes(b"")
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "candidate")
    return git(root, "rev-parse", "HEAD")


def rewrite_wheel(path: Path, name: str, data: bytes) -> None:
    with zipfile.ZipFile(path) as wheel:
        contents = [(info, wheel.read(info)) for info in wheel.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as wheel:
        for info, original in contents:
            wheel.writestr(info, data if info.filename == name else original)


def add_to_sdist(path: Path, name: str, data: bytes) -> None:
    with tarfile.open(path, "r:gz") as archive:
        members = [(member, archive.extractfile(member).read()) for member in archive.getmembers()]
    with tarfile.open(path, "w:gz", format=tarfile.PAX_FORMAT) as archive:
        for member, original in members:
            archive.addfile(member, io.BytesIO(original))
        extra = tarfile.TarInfo(name)
        extra.size = len(data)
        archive.addfile(extra, io.BytesIO(data))


class VersionTests(unittest.TestCase):
    def test_release_versions_map_to_package_versions(self) -> None:
        for release, package in [("0.1.0", "0.1.0"), ("0.1.0-rc.1", "0.1.0rc1"), ("1.2.3-alpha.0", "1.2.3a0"),
                                 ("10.20.30-beta.2", "10.20.30b2")]:
            with self.subTest(release=release):
                self.assertEqual(assets.package_version(release), package)

    def test_versions_without_a_package_version_are_refused(self) -> None:
        for release in ["v0.1.0", "0.1", "01.0.0", "0.1.0-rc1", "0.1.0-rc.01", "0.1.0-dev.1", "0.1.0-RC.1",
                        "0.1.0+build.1", "0.1.0-rc.1+build", " 0.1.0", ""]:
            with self.subTest(release=release), self.assertRaisesRegex(ValueError, "must be X.Y.Z"):
                assets.package_version(release)

    def test_release_version_must_match_the_declared_version(self) -> None:
        pyproject = b'[project]\nversion = "0.1.0rc1"\n'
        self.assertEqual(assets.expected_version(pyproject, "0.1.0-rc.1"), "0.1.0rc1")
        self.assertEqual(assets.expected_version(pyproject, None), "0.1.0rc1")
        for release in ["0.1.0", "0.1.0-rc.2", "0.1.0-beta.1"]:
            with self.subTest(release=release), self.assertRaisesRegex(ValueError, "declares 0.1.0rc1"):
                assets.expected_version(pyproject, release)


class BuildAndVerifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.enterClassContext(mock.patch.dict(os.environ, GIT_ENVIRONMENT))
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.root = cls.work / "checkout"
        cls.root.mkdir()
        cls.sha = make_project(cls.root, "1.0.0rc1")
        cls.built = cls.work / "built"
        assets.build(cls.root, cls.built, "1.0.0-rc.1")

    def copy(self) -> Path:
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "assets"
        shutil.copytree(self.built, directory)
        return directory

    def verify(self, directory: Path, version: str | None = "1.0.0-rc.1", sha: str | None = None) -> dict[str, str]:
        return assets.verify(directory, self.root, sha or self.sha, version)

    def test_build_writes_verified_assets_and_checksums(self) -> None:
        self.assertEqual(sorted(path.name for path in self.built.iterdir()), sorted([WHEEL, SDIST, "SHA256SUMS"]))
        digests = self.verify(self.built)
        self.assertEqual(self.verify(self.built, version=None), digests)
        listed = (self.built / "SHA256SUMS").read_text(encoding="ascii")
        self.assertEqual(listed, f"{digests[WHEEL]}  {WHEEL}\n{digests[SDIST]}  {SDIST}\n")

    def test_builds_of_the_same_commit_are_identical(self) -> None:
        again = Path(self.enterContext(tempfile.TemporaryDirectory())) / "again"
        assets.build(self.root, again, None)
        for name in (WHEEL, SDIST, "SHA256SUMS"):
            self.assertEqual((again / name).read_bytes(), (self.built / name).read_bytes())

    def test_build_refuses_a_dirty_checkout_a_used_output_and_another_version(self) -> None:
        output = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaisesRegex(ValueError, "declares 1.0.0rc1"):
            assets.build(self.root, output / "a", "1.0.0")
        (output / "b").mkdir()
        (output / "b" / "stale").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "must be empty"):
            assets.build(self.root, output / "b", None)
        untracked = self.root / "src" / "opentlv_probe" / "extra.py"
        untracked.write_bytes(b"")
        self.addCleanup(untracked.unlink)
        with self.assertRaisesRegex(ValueError, "clean checkout"):
            assets.build(self.root, output / "c", None)

    def test_directory_must_hold_exactly_the_listed_assets(self) -> None:
        directory = self.copy()
        (directory / "notes.txt").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "expected only"):
            self.verify(directory)
        directory = self.copy()
        (directory / SDIST).unlink()
        with self.assertRaisesRegex(ValueError, "expected only"):
            self.verify(directory)

    def test_checksums_must_be_exact(self) -> None:
        listed = (self.built / "SHA256SUMS").read_text(encoding="ascii")
        first, second = listed.splitlines()
        for text, message in [
            (listed.replace(first[:8], "00000000"), "differs from SHA256SUMS"),
            (f"{second}\n{first}\n", "sorted by name"),
            (f"{first}\n", "must list exactly"),
            (listed.rstrip("\n"), "must list exactly"),
            (listed.replace("  ", " *"), "must list exactly"),
            (listed + listed, "must list exactly"),
        ]:
            with self.subTest(text=text):
                directory = self.copy()
                (directory / "SHA256SUMS").write_text(text, encoding="ascii", newline="\n")
                with self.assertRaisesRegex(ValueError, message):
                    self.verify(directory)

    def test_assets_must_contain_exactly_the_candidate_files(self) -> None:
        for change, message in [
            (lambda d: rewrite_wheel(d / WHEEL, "opentlv_probe/cli.py", b"def run():\n    return 1\n"),
             "cli.py differs from the candidate"),
            (lambda d: rewrite_wheel(d / WHEEL, "opentlv_probe-1.0.0rc1.dist-info/METADATA", b"Name: other\n"),
             "RECORD does not match"),
            (lambda d: add_to_sdist(d / SDIST, "opentlv_probe-1.0.0rc1/tests/extra.py", b""),
             "files differ from the candidate"),
        ]:
            with self.subTest(message=message):
                directory = self.copy()
                change(directory)
                assets.write_checksums(directory, [WHEEL, SDIST])
                with self.assertRaisesRegex(ValueError, message):
                    self.verify(directory)

    def test_assets_must_belong_to_the_candidate_commit_and_version(self) -> None:
        with self.assertRaisesRegex(ValueError, "declares 1.0.0rc1"):
            self.verify(self.built, version="1.0.0")
        with self.assertRaisesRegex(ValueError, "full lowercase commit SHA"):
            self.verify(self.built, sha=self.sha[:12])
        other = self.work / "other"
        shutil.copytree(self.root, other)
        (other / "src" / "opentlv_probe" / "cli.py").write_bytes(b"def run():\n    return 2\n")
        git(other, "commit", "--quiet", "--all", "-m", "changed candidate")
        changed = git(other, "rev-parse", "HEAD")
        git(self.root, "fetch", "--quiet", str(other), "main")
        with self.assertRaisesRegex(ValueError, "cli.py differs from the candidate"):
            self.verify(self.built, sha=changed)


class AttachTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.digests = {"a.whl": "1" * 64, "a.tar.gz": "2" * 64, "SHA256SUMS": "3" * 64}
        self.release: dict[str, dict] = {}
        self.uploads: list[list[str]] = []
        self.lost_uploads = False
        self.enterContext(mock.patch.object(assets, "run", side_effect=self.gh))

    def gh(self, *args: str) -> str:
        if args[:2] == ("gh", "api"):
            self.assertEqual(args[2], "repos/example/repo/releases/tags/v1.0.0")
            return json.dumps({"assets": list(self.release.values())})
        self.assertEqual(args[:4], ("gh", "release", "upload", "v1.0.0"))
        self.assertEqual(args[-2:], ("--repo", "example/repo"))
        names = [Path(path).name for path in args[4:-2]]
        self.uploads.append(names)
        if not self.lost_uploads:
            for name in names:
                self.release[name] = self.asset(name)
        return ""

    def asset(self, name: str, digest: str | None = None, state: str = "uploaded") -> dict:
        return {"name": name, "state": state, "digest": "sha256:" + (digest or self.digests[name])}

    def attach(self) -> None:
        assets.attach(self.directory, "1.0.0", "example/repo", self.digests)

    def test_uploads_only_missing_assets(self) -> None:
        self.release["a.whl"] = self.asset("a.whl")
        self.attach()
        self.assertEqual(self.uploads, [["SHA256SUMS", "a.tar.gz"]])
        self.attach()
        self.assertEqual(len(self.uploads), 1)

    def test_conflicting_or_unexpected_assets_stop_attachment(self) -> None:
        for name, asset, message in [
            ("a.whl", self.asset("a.whl", "f" * 64), "does not match"),
            ("a.whl", self.asset("a.whl", state="starter"), "does not match"),
            ("a.whl", {"name": "a.whl", "state": "uploaded", "digest": None}, "does not match"),
            ("other.zip", self.asset("a.whl") | {"name": "other.zip"}, "unexpected Release assets"),
        ]:
            with self.subTest(message=message, asset=asset):
                self.release = {name: asset}
                with self.assertRaisesRegex(ValueError, message):
                    self.attach()
        self.assertEqual(self.uploads, [])

    def test_upload_that_does_not_appear_fails(self) -> None:
        self.lost_uploads = True
        with self.assertRaisesRegex(ValueError, "still missing"):
            self.attach()
        self.assertEqual(len(self.uploads), 1)


if __name__ == "__main__":
    unittest.main()
