# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""OpenTLV Probe, the generic test runner for the OpenTLV Corpus.

The command-line interface is the supported way to use Probe. The names
exported here form the experimental Python API: it shares the engine of the
command-line interface and may change in any release.
"""

from .adapter import (
    PROTOCOL_VERSIONS,
    Handshake,
    Identity,
    Limit,
    Limits,
    ProtocolViolation,
    Response,
    ResponseStatus,
)
from .canonical import canonicalize, definition_digest, file_digest
from .execution import (
    AdapterCommand,
    CheckExecution,
    ExecutionControls,
    ExecutionStatus,
    SessionResult,
    SessionStatus,
    StreamCapture,
    execute,
)
from .model import (
    Case,
    Check,
    Collection,
    Defect,
    Projection,
    Request,
    Revision,
    State,
    Unusable,
    UnusableCase,
)
from .selection import Excluded, Exclusion, Selection, SelectionPolicy, select
from .snapshot import (
    CASE_SCHEMAS,
    LIFECYCLE_SCHEMAS,
    REGISTRY_SCHEMAS,
    Snapshot,
    SnapshotNotFound,
    load_snapshot,
)
from .strictjson import StrictJsonError
from .support import (
    Applicability,
    InvalidDeclaration,
    StandardSupport,
    SupportDecision,
    SupportDeclaration,
    decide,
)

__all__ = [
    "CASE_SCHEMAS",
    "LIFECYCLE_SCHEMAS",
    "PROTOCOL_VERSIONS",
    "REGISTRY_SCHEMAS",
    "AdapterCommand",
    "Applicability",
    "Case",
    "Check",
    "CheckExecution",
    "Collection",
    "Defect",
    "Excluded",
    "Exclusion",
    "ExecutionControls",
    "ExecutionStatus",
    "Handshake",
    "Identity",
    "InvalidDeclaration",
    "Limit",
    "Limits",
    "Projection",
    "ProtocolViolation",
    "Request",
    "Response",
    "ResponseStatus",
    "Revision",
    "Selection",
    "SelectionPolicy",
    "SessionResult",
    "SessionStatus",
    "Snapshot",
    "SnapshotNotFound",
    "StandardSupport",
    "State",
    "StreamCapture",
    "StrictJsonError",
    "SupportDecision",
    "SupportDeclaration",
    "Unusable",
    "UnusableCase",
    "canonicalize",
    "decide",
    "definition_digest",
    "execute",
    "file_digest",
    "load_snapshot",
    "select",
]
