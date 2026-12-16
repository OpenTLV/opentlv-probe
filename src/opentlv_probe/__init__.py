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
from .evaluation import (
    MISSING,
    Change,
    Difference,
    Disposition,
    Evaluation,
    ReasonMatch,
    Verdict,
    evaluate,
)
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
from .known_defects import (
    KNOWN_DEFECTS_SCHEMAS,
    InvalidKnownDefects,
    KnownDefect,
    Review,
    ReviewStatus,
    read_known_defects,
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
from .reporting import REPORT_SCHEMA, CiReason, CiResult, Report, build_report, report_error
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
    "KNOWN_DEFECTS_SCHEMAS",
    "LIFECYCLE_SCHEMAS",
    "MISSING",
    "PROTOCOL_VERSIONS",
    "REGISTRY_SCHEMAS",
    "REPORT_SCHEMA",
    "AdapterCommand",
    "Applicability",
    "Case",
    "Change",
    "Check",
    "CheckExecution",
    "CiReason",
    "CiResult",
    "Collection",
    "Defect",
    "Difference",
    "Disposition",
    "Evaluation",
    "Excluded",
    "Exclusion",
    "ExecutionControls",
    "ExecutionStatus",
    "Handshake",
    "Identity",
    "InvalidDeclaration",
    "InvalidKnownDefects",
    "KnownDefect",
    "Limit",
    "Limits",
    "Projection",
    "ProtocolViolation",
    "ReasonMatch",
    "Report",
    "Request",
    "Response",
    "ResponseStatus",
    "Review",
    "ReviewStatus",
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
    "Verdict",
    "build_report",
    "canonicalize",
    "decide",
    "definition_digest",
    "evaluate",
    "execute",
    "file_digest",
    "load_snapshot",
    "read_known_defects",
    "report_error",
    "select",
]
