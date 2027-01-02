# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""Offline loading of one collection from a Corpus snapshot.

The loader reads the registry, the collection's lifecycle log, and its case
files from a snapshot directory, such as a checkout of a Corpus release. It
never uses the network, and it reads only regular files below the snapshot
root through no link, as `paths` defines, so it never reads anything outside
that directory.

A case is usable only when its file is strictly valid JSON, valid against
the case schema that its `schema` identity names and the payload schema
that the registry records for its format, consistent with the registry and
the collection, and bound to the lifecycle log by its definition digest.
Every other case is reported as a Corpus defect, or as unsupported when
Probe does not support its case schema identity. When the registry or the
lifecycle log is invalid, no case of the collection is usable.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .layout import FORMAT, SnapshotInputs, inspect_layout
from .canonical import DEFINITION_MEMBERS, definition_digest
from .lifecycle import LogDefect, LogProjection, project
from .model import Case, Collection, Defect, Request, Unusable, UnusableCase
from .paths import OutsideSnapshot, snapshot_path
from .schemas import SchemaStore, SchemaUnavailable
from .strictjson import JsonValue, StrictJsonError, parse

CASE_SCHEMAS = frozenset({"urn:opentlv:corpus:schema:case"})
"""The case schema identities that Probe supports."""

REGISTRY_SCHEMAS = frozenset({"urn:opentlv:corpus:schema:registry"})
"""The registry schema identities that Probe supports."""

LIFECYCLE_SCHEMAS = frozenset({"urn:opentlv:corpus:schema:lifecycle"})
"""The lifecycle log schema identities that Probe supports."""

REGISTRY_PATH = "registry.json"
LOG_PATHS = {Collection.CONFORMANCE: "lifecycle.json", Collection.EXAMPLE: "examples/lifecycle.json"}
EXAMPLE_CASES = "examples/cases"

_CASE_ID = re.compile(r"[a-z][a-z0-9]{0,15}\.[a-z][a-z0-9]{0,15}\.[0-9]{6}", re.ASCII)


class SnapshotNotFound(Exception):
    """The snapshot path is not a directory."""


def is_case_id(text: str) -> bool:
    """Whether a text has the grammar of a case ID."""
    return _CASE_ID.fullmatch(text) is not None and not text.endswith("000000")


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One loaded collection of a Corpus snapshot.

    `root` is the resolved snapshot directory. `usable` is false when the
    registry or the lifecycle log is invalid; no case is usable then.
    `cases` holds every usable case, with its verified projection, and
    `unusable` every other case file that has a case ID as its name.
    `defects` lists every Corpus defect that was found. `formats` maps each
    format that the registry of a usable collection registers to its rule
    sets, and `capabilities` holds every registered capability.
    """

    root: Path
    collection: Collection
    usable: bool
    cases: dict[str, Case] = field(default_factory=dict)
    unusable: dict[str, UnusableCase] = field(default_factory=dict)
    defects: tuple[Defect, ...] = ()
    inputs: SnapshotInputs | None = None
    formats: Mapping[str, frozenset[str]] = field(default_factory=dict)
    capabilities: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class _Format:
    ref: str
    domain: str
    payload_schema: str
    rules: dict[str, dict[Request, _Vocabulary]]


@dataclass(frozen=True, slots=True)
class _Vocabulary:
    clauses: frozenset[str]
    leaves: frozenset[str]
    capabilities: frozenset[str]


@dataclass(frozen=True, slots=True)
class _Namespace:
    collection: str
    standards: frozenset[tuple[str, str]]
    highest_serial: int


@dataclass(frozen=True, slots=True)
class _Registry:
    formats: dict[str, _Format]
    namespaces: dict[str, _Namespace]
    capabilities: frozenset[str]


@dataclass(slots=True)
class _CaseFile:
    case_id: str
    path: str
    domain: str | None
    document: dict[str, JsonValue] | None = None
    digest: str | None = None
    unusable: Unusable | None = None
    detail: str = ""


def _strings(value: JsonValue) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _objects(value: JsonValue) -> list[dict[str, JsonValue]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _request(value: JsonValue) -> Request:
    assert isinstance(value, dict)
    return Request(str(value["operation"]), str(value["strictness"]), str(value["view"]))


def _duplicates(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    repeated: list[str] = []
    for value in values:
        if value in seen and value not in repeated:
            repeated.append(value)
        seen.add(value)
    return repeated


class _Loader:
    def __init__(self, root: Path, collection: Collection) -> None:
        self.root = root
        self.collection = collection
        self.inputs = SnapshotInputs(root)
        self.schemas = SchemaStore(root, self.inputs.read)
        self.defects: list[Defect] = []

    def defect(self, path: str, code: str, message: str, case_id: str | None = None) -> None:
        self.defects.append(Defect(path, code, message, case_id))

    def read(self, relative: str, case_id: str | None = None) -> JsonValue | None:
        try:
            data = self.inputs.read(relative)
        except FileNotFoundError:
            self.defect(relative, "snapshot.missing", "file does not exist", case_id)
            return None
        except OutsideSnapshot as error:
            self.defect(relative, error.code, error.message, case_id)
            return None
        except OSError as error:
            self.defect(relative, "snapshot.unreadable", f"cannot read file: {error.strerror}", case_id)
            return None
        try:
            return parse(data)
        except StrictJsonError as error:
            self.defect(relative, error.code, error.message, case_id)
            return None

    def validate(
        self, relative: str, identity: str, document: JsonValue, code: str, case_id: str | None = None
    ) -> bool:
        try:
            error = self.schemas.first_error(identity, document)
        except SchemaUnavailable as unavailable:
            self.defect(unavailable.path, unavailable.code, unavailable.message)
            self.defect(relative, code, f"cannot be validated: {identity} is unavailable", case_id)
            return False
        if error is not None:
            self.defect(relative, code, f"invalid against {identity}: {error}", case_id)
            return False
        return True

    def validated_document(
        self, relative: str, supported: frozenset[str], code: str
    ) -> dict[str, JsonValue] | None:
        document = self.read(relative)
        if document is None:
            return None
        identity = document.get("schema") if isinstance(document, dict) else None
        if not isinstance(document, dict) or not isinstance(identity, str):
            self.defect(relative, code, "document has no schema identity")
            return None
        if identity not in supported:
            self.defect(relative, code, f"schema identity {identity} is not supported")
            return None
        if not self.validate(relative, identity, document, code):
            return None
        return document

    # Registry

    def registry(self) -> _Registry | None:
        document = self.validated_document(REGISTRY_PATH, REGISTRY_SCHEMAS, "registry.schema")
        if document is None:
            return None
        before = len(self.defects)
        standards = _objects(document["standards"])
        namespaces = _objects(document["namespaces"])
        reasons = _objects(document["reasons"])
        capabilities = _objects(document["capabilities"])
        licenses = _objects(document["licenses"])
        for kind, entries, member in (
            ("standard", standards, "ref"),
            ("namespace", namespaces, "id"),
            ("reason", reasons, "id"),
            ("capability", capabilities, "id"),
            ("license", licenses, "id"),
        ):
            for repeated in _duplicates(str(entry[member]) for entry in entries):
                self.defect(REGISTRY_PATH, "registry.duplicate", f"{kind} {repeated} is registered more than once")

        parents: dict[str, str | None] = {}
        for reason in reasons:
            parent = reason.get("parent")
            parents[str(reason["id"])] = parent if isinstance(parent, str) else None
        for reason_id, parent in parents.items():
            if parent is not None and (parent not in parents or reason_id.rpartition(".")[0] != parent):
                self.defect(
                    REGISTRY_PATH,
                    "registry.reason",
                    f"reason {reason_id} is not a registered parent {parent} followed by one segment",
                )
        registered_capabilities = {str(entry["id"]) for entry in capabilities}

        formats: dict[str, _Format] = {}
        for standard in standards:
            format_entry = self.format_entry(standard, parents, registered_capabilities)
            if format_entry is not None:
                formats.setdefault(format_entry.ref, format_entry)

        result: dict[str, _Namespace] = {}
        for namespace in namespaces:
            namespace_id = str(namespace["id"])
            pairs = set()
            for entry in _objects(namespace["standards"]):
                ref, rules = str(entry["ref"]), str(entry["rules"])
                format_entry = formats.get(ref)
                if format_entry is None or rules not in format_entry.rules:
                    self.defect(
                        REGISTRY_PATH,
                        "registry.namespace",
                        f"namespace {namespace_id} permits {ref} with rules {rules}, which is not registered",
                    )
                pairs.add((ref, rules))
            serial = namespace["highest_serial"]
            result.setdefault(
                namespace_id,
                _Namespace(str(namespace["collection"]), frozenset(pairs), serial if isinstance(serial, int) else 0),
            )
        if len(self.defects) != before:
            return None
        return _Registry(formats, result, frozenset(registered_capabilities))

    def format_entry(
        self,
        standard: Mapping[str, JsonValue],
        parents: Mapping[str, str | None],
        registered_capabilities: set[str],
    ) -> _Format | None:
        ref = str(standard["ref"])
        match = FORMAT.fullmatch(ref)
        if match is None:
            self.defect(REGISTRY_PATH, "registry.standard", f"standard {ref} is not a standard reference")
            return None
        domain = match.group(1)
        valid = True
        payload_schema = str(standard["payload_schema"])
        if payload_schema != f"urn:opentlv:corpus:schema:{domain}":
            self.defect(
                REGISTRY_PATH,
                "registry.payload-schema",
                f"standard {ref} has payload schema {payload_schema}, not the schema of its format",
            )
            valid = False
        if not str(standard["contract"]).startswith(f"{domain}/"):
            self.defect(REGISTRY_PATH, "registry.contract", f"standard {ref} has a contract outside {domain}/")
            valid = False
        rules: dict[str, dict[Request, _Vocabulary]] = {}
        for rule in _objects(standard["rules"]):
            rule_id = str(rule["id"])
            if rule_id in rules:
                self.defect(REGISTRY_PATH, "registry.duplicate", f"{ref} repeats rule set {rule_id}")
            requests = rules.setdefault(rule_id, {})
            for entry in _objects(rule["requests"]):
                request = _request(entry)
                where = f"{ref} {rule_id} {request}"
                if request in requests:
                    self.defect(REGISTRY_PATH, "registry.duplicate", f"duplicate request {where}")
                reasons = set(_strings(entry["reasons"]))
                for reason in sorted(reasons):
                    if reason not in parents:
                        self.defect(REGISTRY_PATH, "registry.reason", f"{where} lists unregistered reason {reason}")
                    elif parents[reason] is not None and parents[reason] not in reasons:
                        self.defect(REGISTRY_PATH, "registry.reason", f"{where} omits the parent of {reason}")
                capabilities = frozenset(_strings(entry["capabilities"]))
                for capability in sorted(capabilities - registered_capabilities):
                    self.defect(REGISTRY_PATH, "registry.capability", f"{where} lists unregistered capability {capability}")
                requests[request] = _Vocabulary(
                    frozenset(_strings(entry["clauses"])),
                    frozenset(reasons.difference(parents.get(reason) for reason in reasons)),
                    capabilities,
                )
        return _Format(ref, domain, payload_schema, rules) if valid else None

    # Lifecycle log

    def log(self) -> dict[str, JsonValue] | None:
        relative = LOG_PATHS[self.collection]
        document = self.validated_document(relative, LIFECYCLE_SCHEMAS, "lifecycle.schema")
        if document is None:
            return None
        if document["collection"] != self.collection.value:
            self.defect(relative, "lifecycle.collection", f"log is not the log of the {self.collection} collection")
            return None
        return document

    # Case files

    def case_files(self, registry: _Registry) -> list[_CaseFile]:
        if self.collection is Collection.EXAMPLE:
            directories = [(EXAMPLE_CASES, None)]
        else:
            domains = sorted({format_entry.domain for format_entry in registry.formats.values()})
            directories = [(f"{domain}/cases", domain) for domain in domains]
        files: list[_CaseFile] = []
        for relative, domain in directories:
            try:
                directory = snapshot_path(self.root, relative, directory=True)
                entries = sorted(directory.iterdir(), key=lambda item: item.name)
            except FileNotFoundError:
                continue
            except OutsideSnapshot as error:
                self.defect(relative, error.code, error.message)
                continue
            except OSError as error:
                self.defect(relative, "snapshot.unreadable", f"cannot read directory: {error.strerror}")
                continue
            for entry in entries:
                path = f"{relative}/{entry.name}"
                stem = entry.name.removesuffix(".json")
                # Reading the file checks that it is a regular file and not a link.
                if not entry.name.endswith(".json") or not is_case_id(stem):
                    self.defect(path, "case.path", "the cases directory holds only files named <case-id>.json")
                    continue
                files.append(_CaseFile(stem, path, domain))
        return files

    def parse_case(self, case_file: _CaseFile) -> None:
        document = self.read(case_file.path, case_file.case_id)
        if document is None:
            case_file.unusable, case_file.detail = Unusable.DEFECT, "case file cannot be read as strict JSON"
            return
        if not isinstance(document, dict):
            self.defect(case_file.path, "case.schema", "case document is not a JSON object", case_file.case_id)
            case_file.unusable, case_file.detail = Unusable.DEFECT, "case document is not a JSON object"
            return
        case_file.document = document
        if all(member in document for member in DEFINITION_MEMBERS):
            case_file.digest = definition_digest(document)
        identity = document.get("schema")
        if identity not in CASE_SCHEMAS:
            self.defect(case_file.path, "case.schema", f"unexpected schema {identity!r}", case_file.case_id)
            case_file.unusable = Unusable.DEFECT
            case_file.detail = f"case schema identity {identity!r} is not supported"

    def check_case(
        self,
        case_file: _CaseFile,
        registry: _Registry,
        removed_keys: frozenset[str],
        collection_ids: frozenset[str],
    ) -> None:
        document = case_file.document
        if document is None or case_file.unusable is not None:
            return
        case_id, path = case_file.case_id, case_file.path
        before = len(self.defects)
        identity = str(document["schema"])
        if not self.validate(path, identity, document, "case.schema", case_id):
            case_file.unusable, case_file.detail = Unusable.DEFECT, "case is invalid against its case schema"
            return
        if document["id"] != case_id:
            self.defect(path, "case.path", f"file name does not match the case ID {document['id']}", case_id)
        normative = document["normative"]
        assert isinstance(normative, dict)
        standard = normative["standard"]
        assert isinstance(standard, dict)
        ref, rules = str(standard["ref"]), str(standard["rules"])
        format_entry = registry.formats.get(ref)
        if format_entry is None:
            self.defect(path, "case.standard", f"standard {ref} is not registered", case_id)
        else:
            if case_file.domain is not None and case_file.domain != format_entry.domain:
                self.defect(path, "case.path", f"case is not in the directory of domain {format_entry.domain}", case_id)
            if self.validate(path, format_entry.payload_schema, document, "case.payload", case_id):
                self.check_registered(case_file, format_entry, registry, ref, rules)
        self.check_assertions(case_file, removed_keys)
        related = _strings(_informative(document).get("related", []))
        for other in related:
            if other == case_id or other not in collection_ids:
                message = f"related case {other} is not another case of the collection"
                self.defect(path, "case.related", message, case_id)
        if len(self.defects) != before:
            case_file.unusable, case_file.detail = Unusable.DEFECT, "case violates the Corpus contract"

    def check_registered(
        self, case_file: _CaseFile, format_entry: _Format, registry: _Registry, ref: str, rules: str
    ) -> None:
        case_id, path = case_file.case_id, case_file.path

        def report(code: str, message: str) -> None:
            self.defect(path, code, message, case_id)

        namespace_id, _, serial = case_id.rpartition(".")
        namespace = registry.namespaces.get(namespace_id)
        if namespace is None or namespace.collection != self.collection.value:
            report("case.namespace", f"namespace {namespace_id} is not registered for the {self.collection} collection")
        elif (ref, rules) not in namespace.standards:
            report("case.namespace", f"namespace {namespace_id} does not permit {ref} with rules {rules}")
        elif int(serial) > namespace.highest_serial:
            report("case.serial", f"serial {serial} exceeds the highest allocated serial")
        if rules not in format_entry.rules:
            report("case.standard", f"rule set {rules} is not registered for {ref}")
        for assertion in _assertions(case_file.document):
            key = assertion["key"]
            vocabulary = format_entry.rules.get(rules, {}).get(_request(assertion["request"]))
            if vocabulary is None:
                report("case.request", f"assertion {key} has a request that {ref} does not register")
                continue
            for clause in sorted(set(_strings(assertion["clauses"])) - vocabulary.clauses):
                report("case.clause", f"assertion {key} cites unregistered clause {clause}")
            for capability in sorted(set(_strings(assertion.get("requires", []))) - vocabulary.capabilities):
                report("case.capability", f"assertion {key} requires unregistered capability {capability}")
            for result in _expected_results(assertion):
                reason = result.get("reason")
                if result.get("outcome") == "reject" and reason not in vocabulary.leaves:
                    report("case.reason", f"assertion {key} expects {reason}, which is not a leaf reason of {ref}")

    def check_assertions(self, case_file: _CaseFile, removed_keys: frozenset[str]) -> None:
        case_id, path = case_file.case_id, case_file.path
        assertions = _assertions(case_file.document)
        keys = [str(assertion["key"]) for assertion in assertions]
        for key in _duplicates(keys):
            self.defect(path, "case.duplicate-key", f"assertion key {key} is not unique", case_id)
        for key in sorted(set(keys) & removed_keys):
            self.defect(path, "case.removed-key", f"assertion key {key} was removed by a revision", case_id)
        signatures = [
            (_request(assertion["request"]), frozenset(_strings(assertion.get("requires", []))))
            for assertion in assertions
        ]
        if len(set(signatures)) != len(signatures):
            self.defect(path, "case.redundant-assertion", "two assertions have the same request and requires", case_id)

    # Whole collection

    def load(self) -> Snapshot:
        self.defects.extend(inspect_layout(self.inputs))
        if self.defects:
            return Snapshot(self.root, self.collection, usable=False, defects=tuple(self.defects))
        registry = self.registry()
        log = self.log() if registry is not None else None
        if registry is None or log is None:
            return Snapshot(self.root, self.collection, usable=False, defects=tuple(self.defects))

        for name in ("case", "lifecycle", "registry", *(entry.domain for entry in registry.formats.values())):
            try:
                self.schemas.validator(f"urn:opentlv:corpus:schema:{name}")
            except SchemaUnavailable as error:
                self.defect(error.path, error.code, error.message)
        if self.defects:
            return Snapshot(self.root, self.collection, usable=False, defects=tuple(self.defects))

        files = self.case_files(registry)
        for repeated in _duplicates(case_file.case_id for case_file in files):
            for case_file in files:
                if case_file.case_id == repeated:
                    self.defect(case_file.path, "case.duplicate-id", "case ID is used by more than one file", repeated)
                    case_file.unusable, case_file.detail = Unusable.DEFECT, "case ID is used by more than one file"
        for case_file in files:
            if case_file.unusable is None:
                self.parse_case(case_file)

        by_id: dict[str, _CaseFile] = {}
        for case_file in files:
            by_id.setdefault(case_file.case_id, case_file)
        stable = log.get("stable")
        after_seq = stable.get("after_seq") if isinstance(stable, dict) else None
        relative = LOG_PATHS[self.collection]
        try:
            projection: LogProjection = project(
                _objects(log["events"]),
                after_seq if isinstance(after_seq, int) else None,
                {
                    case_id: case_file.digest if case_file.unusable is not Unusable.DEFECT else None
                    for case_id, case_file in by_id.items()
                },
            )
        except LogDefect as error:
            self.defect(relative, error.code, error.message)
            return Snapshot(self.root, self.collection, usable=False, defects=tuple(self.defects))

        collection_ids = frozenset(by_id)
        for case_id, case_file in by_id.items():
            self.check_case(case_file, registry, projection.removed_keys.get(case_id, frozenset()), collection_ids)
            mismatch = projection.mismatches.get(case_id)
            if mismatch is not None:
                self.defect(relative, "lifecycle.digest", f"{case_id}: {mismatch}", case_id)
                case_file.unusable, case_file.detail = Unusable.DEFECT, "case file does not match its lifecycle log"

        cases: dict[str, Case] = {}
        unusable: dict[str, UnusableCase] = {}
        for case_id, case_file in sorted(by_id.items()):
            if case_file.unusable is not None:
                unusable[case_id] = UnusableCase(case_id, case_file.path, case_file.unusable, case_file.detail)
                continue
            assert case_file.document is not None
            cases[case_id] = Case(
                case_id, case_file.path, self.collection, case_file.document, projection.projections[case_id]
            )
        return Snapshot(
            self.root,
            self.collection,
            True,
            cases,
            unusable,
            tuple(self.defects),
            self.inputs,
            {ref: frozenset(entry.rules) for ref, entry in registry.formats.items()},
            registry.capabilities,
        )


def _informative(document: Mapping[str, JsonValue] | None) -> dict[str, JsonValue]:
    informative = document.get("informative") if document is not None else None
    return informative if isinstance(informative, dict) else {}


def _assertions(document: Mapping[str, JsonValue] | None) -> list[dict[str, JsonValue]]:
    normative = document.get("normative") if document is not None else None
    return _objects(normative.get("assertions")) if isinstance(normative, dict) else []


def _expected_results(assertion: Mapping[str, JsonValue]) -> list[dict[str, JsonValue]]:
    expect = assertion["expect"]
    assert isinstance(expect, dict)
    if "result" in expect:
        result = expect["result"]
        return [result] if isinstance(result, dict) else []
    return _objects(expect.get("one_of"))


def load_snapshot(root: Path | str, collection: Collection = Collection.CONFORMANCE) -> Snapshot:
    """Load one collection of the Corpus snapshot in the directory `root`.

    Raises `SnapshotNotFound` when `root` is not a directory. Every problem
    with the data itself is reported in the returned snapshot.
    """
    path = Path(root)
    if not path.is_dir():
        raise SnapshotNotFound(f"{root} is not a directory")
    return _Loader(path.resolve(strict=True), collection).load()
