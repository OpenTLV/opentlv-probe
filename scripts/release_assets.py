# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Build, verify, and attach the release assets of OpenTLV Probe.

The assets are the wheel, the source distribution, and SHA256SUMS. `build`
builds them reproducibly from a clean checkout, `verify` checks them against
SHA256SUMS and the files of the candidate commit, `attach` uploads them to
the GitHub Release of the version, and `version` prints the package version
of a release version. See docs/releasing.md.
"""

from __future__ import annotations

import argparse
import base64
import configparser
import email.parser
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

PROJECT = "opentlv-probe"
DISTRIBUTION = "opentlv_probe"
PACKAGE = "src/opentlv_probe"
SOURCE_FILES = ("LICENSE", "README.md", "pyproject.toml")
CHECKSUMS = "SHA256SUMS"
CHECKSUM_LINE = re.compile(r"([0-9a-f]{64})  (\S+)")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# Release versions that have a Python package version: X.Y.Z with an
# optional alpha, beta, or rc prerelease number, and no build metadata.
RELEASE_VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(alpha|beta|rc)\.(0|[1-9][0-9]*))?"
)
PRERELEASE = {"alpha": "a", "beta": "b", "rc": "rc"}
WHEEL = {"Wheel-Version": ["1.0"], "Root-Is-Purelib": ["true"], "Tag": ["py3-none-any"]}
BUILD = "import sys, flit_core.buildapi as b; b.build_wheel(sys.argv[1]); b.build_sdist(sys.argv[1])"
BUILD_WHEEL = "import sys, flit_core.buildapi as b; b.build_wheel(sys.argv[1])"


def package_version(version: str) -> str:
    """Return the Python package version of a release version."""
    match = RELEASE_VERSION.fullmatch(version)
    if not match:
        raise ValueError(
            f"release version {version!r} must be X.Y.Z or X.Y.Z-alpha.N, -beta.N, or -rc.N, "
            "without a leading v or build metadata"
        )
    major, minor, patch, label, number = match.groups()
    return f"{major}.{minor}.{patch}" + (f"{PRERELEASE[label]}{number}" if label else "")


def project(pyproject: bytes) -> dict:
    return tomllib.loads(pyproject.decode("utf-8"))["project"]


def expected_version(pyproject: bytes, version: str | None) -> str:
    """Return the package version, which must correspond to the release version if given."""
    declared = project(pyproject)["version"]
    if version is not None and package_version(version) != declared:
        raise ValueError(
            f"release version {version} requires the package version {package_version(version)}, "
            f"but pyproject.toml declares {declared}"
        )
    return declared


def asset_names(version: str) -> tuple[str, str]:
    return f"{DISTRIBUTION}-{version}-py3-none-any.whl", f"{DISTRIBUTION}-{version}.tar.gz"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(("git", "-C", str(root), *args), capture_output=True)
    if result.returncode:
        raise ValueError(f"git {' '.join(args[:2])} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def candidate_files(root: Path, sha: str) -> dict[str, bytes]:
    """Return the regular files of the candidate that the distributions contain."""
    if not COMMIT.fullmatch(sha):
        raise ValueError(f"expected a full lowercase commit SHA, got {sha!r}")
    if git(root, "rev-parse", "--verify", f"{sha}^{{commit}}").decode().strip() != sha:
        raise ValueError(f"{sha} is not a commit")
    archive = tarfile.open(fileobj=io.BytesIO(git(root, "archive", "--format=tar", sha, "--", PACKAGE, *SOURCE_FILES)))
    files = {}
    for member in archive:
        if member.isdir():
            continue
        if not member.isfile():
            raise ValueError(f"{member.name} is not a regular file in {sha}")
        files[member.name] = archive.extractfile(member).read()
    missing = [name for name in SOURCE_FILES if name not in files]
    if missing or not any(name.startswith(PACKAGE + "/") for name in files):
        raise ValueError(f"{sha} lacks {missing or PACKAGE}")
    return files


def run_build(code: str, source: Path, destination: Path, epoch: str) -> None:
    destination.mkdir(parents=True)
    environment = {**os.environ, "SOURCE_DATE_EPOCH": epoch}
    result = subprocess.run((sys.executable, "-I", "-c", code, str(destination.resolve())),
                            cwd=source, env=environment, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"building in {source} failed:\n{result.stderr.strip()}")


def write_checksums(directory: Path, names: list[str]) -> None:
    lines = "".join(f"{sha256((directory / name).read_bytes())}  {name}\n" for name in sorted(names))
    (directory / CHECKSUMS).write_bytes(lines.encode("ascii"))


def build(root: Path, output: Path, version: str | None) -> None:
    """Build the assets of the clean checkout at root twice, and from the sdist once."""
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError(f"{root} has uncommitted or untracked files; build from a clean checkout")
    package = expected_version((root / "pyproject.toml").read_bytes(), version)
    names = sorted(asset_names(package))
    wheel, sdist = asset_names(package)
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"{output} must be empty")
    epoch = git(root, "log", "-1", "--format=%ct", "HEAD").decode().strip()
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        for attempt in ("first", "second"):
            run_build(BUILD, root, work / attempt, epoch)
            found = sorted(path.name for path in (work / attempt).iterdir())
            if found != names:
                raise ValueError(f"the build produced {found}, expected {names}")
        for name in names:
            if (work / "first" / name).read_bytes() != (work / "second" / name).read_bytes():
                raise ValueError(f"{name} differs between two builds of the same commit")
        with tarfile.open(work / "first" / sdist) as archive:
            archive.extractall(work / "unpacked", filter="data")
        run_build(BUILD_WHEEL, work / "unpacked" / sdist.removesuffix(".tar.gz"), work / "from-sdist", epoch)
        if (work / "from-sdist" / wheel).read_bytes() != (work / "first" / wheel).read_bytes():
            raise ValueError(f"the wheel built from {sdist} differs from {wheel}")
        output.mkdir(parents=True, exist_ok=True)
        for name in names:
            shutil.copyfile(work / "first" / name, output / name)
    write_checksums(output, names)


def read_checksums(directory: Path, names: list[str]) -> dict[str, str]:
    """Check SHA256SUMS and the assets it lists, and return the digest of every asset."""
    found = sorted(path.name for path in directory.iterdir())
    if found != sorted([*names, CHECKSUMS]):
        raise ValueError(f"{directory}: expected only {', '.join(names)} and {CHECKSUMS}, found {found}")
    lines = (directory / CHECKSUMS).read_bytes().decode("ascii").split("\n")
    entries = [CHECKSUM_LINE.fullmatch(line) for line in lines[:-1]]
    if lines[-1] or not all(entries) or [entry[2] for entry in entries] != sorted(names):
        raise ValueError(f"{CHECKSUMS} must list exactly {' and '.join(sorted(names))}, one line each, sorted by name")
    digests = {}
    for entry in entries:
        actual = sha256((directory / entry[2]).read_bytes())
        if actual != entry[1]:
            raise ValueError(f"{entry[2]}: SHA-256 {actual} differs from {CHECKSUMS} ({entry[1]})")
        digests[entry[2]] = actual
    digests[CHECKSUMS] = sha256((directory / CHECKSUMS).read_bytes())
    return digests


def record_digest(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def check_metadata(name: str, metadata: bytes, settings: dict, version: str) -> None:
    fields = email.parser.BytesParser().parsebytes(metadata, headersonly=True)
    expected = {
        "Name": [PROJECT],
        "Version": [version],
        "Requires-Python": [settings["requires-python"]],
        "License-Expression": [settings["license"]],
        "Requires-Dist": list(settings.get("dependencies", [])),
        "License-File": list(settings.get("license-files", [])),
    }
    for field, values in expected.items():
        if fields.get_all(field, []) != values:
            raise ValueError(f"{name}: {field} is {fields.get_all(field, [])}, expected {values}")


def check_wheel(path: Path, files: dict[str, bytes], version: str) -> bytes:
    """Check the wheel against the candidate files and return its METADATA."""
    settings = project(files["pyproject.toml"])
    info = f"{DISTRIBUTION}-{version}.dist-info"
    package = {f"{DISTRIBUTION}/" + name.removeprefix(PACKAGE + "/"): data
               for name, data in files.items() if name.startswith(PACKAGE + "/")}
    licenses = {f"{info}/licenses/{name}": files[name] for name in settings.get("license-files", [])}
    generated = [f"{info}/{name}" for name in ("METADATA", "WHEEL", "RECORD", "entry_points.txt")]
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        if len(names) != len(set(names)) or sorted(names) != sorted([*package, *licenses, *generated]):
            raise ValueError(f"{path.name}: the files differ from the package of the candidate")
        contents = {name: wheel.read(name) for name in names}
    for name, data in {**package, **licenses}.items():
        if contents[name] != data:
            raise ValueError(f"{path.name}: {name} differs from the candidate")
    rows = contents[f"{info}/RECORD"].decode("utf-8").splitlines()
    record = {}
    for row in rows:
        file, digest, size = row.rsplit(",", 2)
        record[file] = (digest, size)
    if sorted(record) != sorted(names) or record.pop(f"{info}/RECORD") != ("", ""):
        raise ValueError(f"{path.name}: RECORD does not list every file exactly once")
    for file, (digest, size) in record.items():
        if (digest, size) != (record_digest(contents[file]), str(len(contents[file]))):
            raise ValueError(f"{path.name}: RECORD does not match {file}")
    metadata = contents[f"{info}/METADATA"]
    check_metadata(path.name, metadata, settings, version)
    tags = email.parser.BytesParser().parsebytes(contents[f"{info}/WHEEL"])
    for field, values in WHEEL.items():
        if tags.get_all(field, []) != values:
            raise ValueError(f"{path.name}: WHEEL {field} is {tags.get_all(field, [])}, expected {values}")
    entry_points = configparser.ConfigParser(delimiters=("=",), interpolation=None)
    entry_points.optionxform = str
    entry_points.read_string(contents[f"{info}/entry_points.txt"].decode("utf-8"))
    if entry_points.sections() != ["console_scripts"] or dict(entry_points["console_scripts"]) != settings["scripts"]:
        raise ValueError(f"{path.name}: the console scripts differ from pyproject.toml")
    return metadata


def check_sdist(path: Path, files: dict[str, bytes], version: str, metadata: bytes) -> None:
    root = f"{DISTRIBUTION}-{version}"
    expected = {f"{root}/{name}": data for name, data in files.items()}
    expected[f"{root}/PKG-INFO"] = metadata
    with tarfile.open(path, "r:gz") as archive:
        members = archive.getmembers()
        names = [member.name for member in members]
        if len(names) != len(set(names)) or sorted(names) != sorted(expected):
            raise ValueError(f"{path.name}: the files differ from the candidate")
        for member in members:
            if not member.isfile() or PurePosixPath(member.name).is_absolute():
                raise ValueError(f"{path.name}: {member.name} is not a regular file")
            if archive.extractfile(member).read() != expected[member.name]:
                raise ValueError(f"{path.name}: {member.name} differs from the candidate")


def verify(directory: Path, root: Path, sha: str, version: str | None) -> dict[str, str]:
    """Check the assets against SHA256SUMS and the candidate, and return their digests."""
    files = candidate_files(root, sha)
    package = expected_version(files["pyproject.toml"], version)
    wheel, sdist = asset_names(package)
    digests = read_checksums(directory, [wheel, sdist])
    metadata = check_wheel(directory / wheel, files, package)
    check_sdist(directory / sdist, files, package, metadata)
    return digests


def run(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"{' '.join(args[:3])} failed: {result.stderr.strip()}")
    return result.stdout


def release_assets(repo: str, tag: str) -> dict[str, dict]:
    release = json.loads(run("gh", "api", f"repos/{repo}/releases/tags/{tag}"))
    return {asset["name"]: asset for asset in release["assets"]}


def attach(directory: Path, version: str, repo: str, digests: dict[str, str]) -> None:
    """Upload missing assets and require every Release asset to match the verified digests."""
    tag = "v" + version
    for final_check in (False, True):
        assets = release_assets(repo, tag)
        unexpected = sorted(assets.keys() - digests.keys())
        if unexpected:
            raise ValueError(f"{tag} has unexpected Release assets: {unexpected}")
        missing = []
        for name, digest in sorted(digests.items()):
            asset = assets.get(name)
            if asset is None:
                missing.append(name)
            elif asset.get("state") != "uploaded" or asset.get("digest") != "sha256:" + digest:
                raise ValueError(f"{tag} asset {name} does not match the verified sha256:{digest}")
        if not missing:
            return
        if final_check:
            raise ValueError(f"{tag} is still missing Release assets: {missing}")
        run("gh", "release", "upload", tag, *(str(directory / name) for name in missing), "--repo", repo)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("version", help="print the package version of a release version")
    command.add_argument("--version", required=True, help="release version, such as 0.1.0-rc.1")
    command = commands.add_parser("build", help="build the assets of the clean checkout")
    command.add_argument("--output", required=True, type=Path, help="new or empty output directory")
    command.add_argument("--version", help="release version that pyproject.toml must correspond to")
    for name, text in (("verify", "check the assets against the candidate"),
                       ("attach", "verify the assets and attach them to the GitHub Release")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--dir", required=True, type=Path, help="directory with only the assets")
        command.add_argument("--sha", required=True, help="full commit SHA of the candidate")
        command.add_argument("--version", required=name == "attach",
                             help="release version that pyproject.toml must correspond to")
        if name == "attach":
            command.add_argument("--repo", required=True, help="OWNER/REPOSITORY of the Release")
    args = parser.parse_args(argv)
    root = Path.cwd()
    try:
        if args.command == "version":
            print(expected_version((root / "pyproject.toml").read_bytes(), args.version))
            return
        if args.command == "build":
            build(root, args.output, args.version)
            directory = args.output
            sha = git(root, "rev-parse", "--verify", "HEAD").decode().strip()
        else:
            directory, sha = args.dir, args.sha
        digests = verify(directory, root, sha, args.version)
        if args.command == "attach":
            attach(directory, args.version, args.repo, digests)
    except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile, tomllib.TOMLDecodeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    for name, digest in sorted(digests.items()):
        print(f"{digest}  {name}")


if __name__ == "__main__":
    main()
