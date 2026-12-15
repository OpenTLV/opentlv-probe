# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The file system boundary of a Corpus snapshot.

Probe reads a snapshot only through plain relative paths below its root.
Every component of such a path must be a real directory or, for the last
component, a regular file. A symbolic link or a Windows junction anywhere
below the root is refused, wherever it points, so a link can never make
Probe read a file outside the snapshot. The root itself may be reached
through links; the loader resolves it once before reading.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

# The reparse tag of a Windows junction (IO_REPARSE_TAG_MOUNT_POINT).
_JUNCTION_TAG = 0xA0000003


class OutsideSnapshot(Exception):
    """A path does not lead to a plain file or directory inside the snapshot.

    `code` is `snapshot.path` for a path that is not plain and relative,
    `snapshot.link` for a path through a link, and `snapshot.file` for a
    path that ends in something other than the expected kind of entry.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _is_link(status: os.stat_result) -> bool:
    return stat.S_ISLNK(status.st_mode) or getattr(status, "st_reparse_tag", 0) == _JUNCTION_TAG


def snapshot_path(root: Path, relative: str, *, directory: bool = False) -> Path:
    """Return the path of a regular file, or a directory, inside the snapshot.

    `root` must already be resolved, and `relative` is a POSIX path below
    it. Raises `FileNotFoundError` when an entry does not exist,
    `OutsideSnapshot` when the path is not plain, passes through a link, or
    ends in the wrong kind of entry, and `OSError` when an entry cannot be
    inspected.
    """
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise OutsideSnapshot("snapshot.path", f"{relative} is not a plain relative path")
    path = root
    for index, part in enumerate(parts):
        path = path / part
        status = os.lstat(path)
        if _is_link(status):
            walked = "/".join(parts[: index + 1])
            raise OutsideSnapshot("snapshot.link", f"{walked} is a link; Probe follows no link inside the snapshot")
        if index < len(parts) - 1:
            if not stat.S_ISDIR(status.st_mode):
                raise FileNotFoundError(f"{relative} does not exist")
        elif directory and not stat.S_ISDIR(status.st_mode):
            raise OutsideSnapshot("snapshot.file", f"{relative} is not a directory")
        elif not directory and not stat.S_ISREG(status.st_mode):
            raise OutsideSnapshot("snapshot.file", f"{relative} is not a regular file")
    return path
