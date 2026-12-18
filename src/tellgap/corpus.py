"""Corpora: labelled captures, each with a manifest that records facts and nothing else.

The manifest says what was captured and how it was verified. How the capture is
interpreted (scope, selection, representation) lives in the analysis
configuration, never here. Ground-truth labels are kept for evaluation and are
never read by the comparison.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Mapping

from .documents import DocumentError, load_document
from .ingest import read_otlp
from .model import Span

ROLES = ("healthy", "fault")
SENSITIVITY_CLASSES = ("synthetic", "public", "confidential")
SOURCES = ("synthetic", "integration_test", "controlled_experiment", "incident_export")
FORMATS = ("otlp_json",)
SCHEMA_VERSION = "1.0"

MANIFEST_FIELDS = (
    "schema_version",
    "identity",
    "workflow",
    "provenance",
    "ground_truth",
    "capture",
    "quality",
    "sensitivity",
)


class CorpusError(ValueError):
    """Input the analysis cannot trust."""


def _object(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise CorpusError(f"{where}: expected an object")
    return value


def _string(container: Mapping[str, Any], key: str, where: str, allowed: tuple[str, ...] | None = None) -> str:
    value = container.get(key)
    if not isinstance(value, str) or not value:
        raise CorpusError(f"{where}.{key}: expected a non-empty string")
    if allowed is not None and value not in allowed:
        raise CorpusError(f"{where}.{key}: expected one of {allowed}, got {value!r}")
    return value


def _optional_string(container: Mapping[str, Any], key: str, where: str) -> str | None:
    value = container.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise CorpusError(f"{where}.{key}: expected a string or null")
    return value


def _integer(container: Mapping[str, Any], key: str, where: str) -> int:
    value = container.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CorpusError(f"{where}.{key}: expected a non-negative integer")
    return value


def _boolean(container: Mapping[str, Any], key: str, where: str) -> bool:
    value = container.get(key)
    if not isinstance(value, bool):
        raise CorpusError(f"{where}.{key}: expected true or false")
    return value


def _stays_inside(path: str) -> bool:
    """A relative path under either naming convention: no root, no drive, no parent step.

    Both are checked whatever the current platform is, so a manifest means the
    same thing on every machine.
    """
    windows, posix = PureWindowsPath(path), PurePosixPath(path)
    return not (
        windows.is_absolute()
        or posix.is_absolute()
        or windows.drive
        or ".." in windows.parts
        or ".." in posix.parts
    )


def validate_manifest(manifest: Any, where: str) -> None:
    """Raise :class:`CorpusError` unless the manifest is a complete, consistent v1 manifest."""
    m = _object(manifest, where)
    unknown = set(m) - set(MANIFEST_FIELDS)
    if unknown:
        raise CorpusError(f"{where}: unknown field {sorted(unknown)[0]!r}")
    missing = set(MANIFEST_FIELDS) - set(m)
    if missing:
        raise CorpusError(f"{where}: missing {sorted(missing)[0]!r}")
    if m["schema_version"] != SCHEMA_VERSION:
        raise CorpusError(f"{where}: schema_version must be {SCHEMA_VERSION!r}, got {m['schema_version']!r}")

    identity = _object(m["identity"], f"{where}.identity")
    for key in ("corpus_id", "capture_id", "scenario_id", "failure_class"):
        _string(identity, key, f"{where}.identity")
    _string(identity, "role", f"{where}.identity", ROLES)

    workflow = _object(m["workflow"], f"{where}.workflow")
    _string(workflow, "name", f"{where}.workflow")
    _string(workflow, "symptom", f"{where}.workflow")

    provenance = _object(m["provenance"], f"{where}.provenance")
    _string(provenance, "source", f"{where}.provenance", SOURCES)
    for key in (
        "application_version",
        "collector_version",
        "collector_config_digest",
        "fault_configuration_digest",
        "workload_digest",
        "probe_version",
    ):
        _optional_string(provenance, key, f"{where}.provenance")

    truth = _object(m["ground_truth"], f"{where}.ground_truth")
    _string(truth, "verified_by", f"{where}.ground_truth")
    _optional_string(truth, "root_cause_component", f"{where}.ground_truth")
    _optional_string(truth, "affected_dependency", f"{where}.ground_truth")
    outcomes = _object(truth.get("outcomes"), f"{where}.ground_truth.outcomes")
    counts = {key: _integer(outcomes, key, f"{where}.ground_truth.outcomes") for key in ("attempted", "succeeded", "failed")}
    if counts["succeeded"] + counts["failed"] > counts["attempted"]:
        raise CorpusError(f"{where}.ground_truth.outcomes: succeeded + failed exceed attempted")

    capture = _object(m["capture"], f"{where}.capture")
    _string(capture, "format", f"{where}.capture", FORMATS)
    path = _string(capture, "path", f"{where}.capture")
    if not _stays_inside(path):
        raise CorpusError(f"{where}.capture.path: must stay inside the capture directory")
    digest = capture.get("sha256")
    if digest is not None and (not isinstance(digest, str) or len(digest) != 64):
        raise CorpusError(f"{where}.capture.sha256: expected a sha256 hex digest or null")
    if capture.get("window") is not None:
        window = _object(capture["window"], f"{where}.capture.window")
        _string(window, "start", f"{where}.capture.window")
        _string(window, "end", f"{where}.capture.window")

    quality = _object(m["quality"], f"{where}.quality")
    expected = _integer(quality, "expected_operations", f"{where}.quality")
    aligned = _integer(quality, "aligned_operations", f"{where}.quality")
    if aligned > expected:
        raise CorpusError(f"{where}.quality: aligned_operations exceeds expected_operations")
    _boolean(quality, "capture_complete", f"{where}.quality")

    sensitivity = _object(m["sensitivity"], f"{where}.sensitivity")
    _string(sensitivity, "classification", f"{where}.sensitivity", SENSITIVITY_CLASSES)


@dataclass(frozen=True)
class Capture:
    scenario_id: str
    capture_id: str
    manifest: Mapping[str, Any]
    spans: tuple[Span, ...]
    path: Path
    digest: str
    declared_digest: str | None

    @property
    def complete(self) -> bool:
        return bool(self.manifest["quality"]["capture_complete"])


class Corpus:
    """A validated set of captures, indexed by scenario and failure class."""

    def __init__(self, corpus_id: str, captures: list[Capture], root: Path):
        self.id = corpus_id
        self.captures = tuple(captures)
        self.root = root
        self.by_scenario: dict[str, list[Capture]] = {}
        self.class_of: dict[str, str] = {}
        self.role_of: dict[str, str] = {}
        self.symptom_of: dict[str, str] = {}
        for capture in self.captures:
            identity = capture.manifest["identity"]
            scenario = capture.scenario_id
            self.by_scenario.setdefault(scenario, []).append(capture)
            self.class_of[scenario] = identity["failure_class"]
            self.role_of[scenario] = identity["role"]
            self.symptom_of[scenario] = capture.manifest["workflow"]["symptom"]
        self.classes: dict[str, list[str]] = {}
        for scenario, failure_class in sorted(self.class_of.items()):
            self.classes.setdefault(failure_class, []).append(scenario)
        self.roles = {cls: self.role_of[scenarios[0]] for cls, scenarios in self.classes.items()}
        self.symptoms = {cls: self.symptom_of[scenarios[0]] for cls, scenarios in self.classes.items()}
        for cls, scenarios in self.classes.items():
            roles = {self.role_of[s] for s in scenarios}
            symptoms = {self.symptom_of[s] for s in scenarios}
            if len(roles) != 1 or len(symptoms) != 1:
                raise CorpusError(
                    f"failure class {cls!r} mixes roles or symptoms across its scenarios: {sorted(scenarios)}"
                )

    @property
    def scenarios(self) -> list[str]:
        return sorted(self.by_scenario)

    @property
    def healthy_classes(self) -> list[str]:
        return sorted(cls for cls, role in self.roles.items() if role == "healthy")

    @property
    def fault_classes(self) -> list[str]:
        return sorted(cls for cls, role in self.roles.items() if role == "fault")

    @property
    def sensitivity(self) -> str:
        found = {capture.manifest["sensitivity"]["classification"] for capture in self.captures}
        return "confidential" if "confidential" in found else "public" if "public" in found else "synthetic"

    def digest_map(self) -> dict[str, str]:
        return {capture.capture_id: capture.digest for capture in self.captures}


def _read_manifest(directory: Path) -> Mapping[str, Any]:
    for name in ("manifest.json", "manifest.yaml", "manifest.yml"):
        path = directory / name
        if path.exists():
            return load_document(path)
    raise CorpusError(f"{directory}: no manifest.json found")


def _capture_directories(root: Path) -> list[str]:
    index = root / "corpus.json"
    if index.exists():
        try:
            listed = json.loads(index.read_text(encoding="utf-8"))["captures"]
        except (ValueError, KeyError, TypeError) as exc:
            raise CorpusError(f"{index}: expected an object with a 'captures' list") from exc
        if not isinstance(listed, list) or not all(isinstance(item, str) for item in listed):
            raise CorpusError(f"{index}: 'captures' must be a list of capture directories")
        return [item.strip("/") for item in listed]
    return sorted(path.parent.relative_to(root).as_posix() for path in root.glob("*/*/manifest.json"))


def load_corpus(root: Path) -> Corpus:
    """Load and validate a corpus. Any problem is a :class:`CorpusError` (exit 2)."""
    root = Path(root)
    if not root.is_dir():
        raise CorpusError(f"corpus directory not found: {root}")
    directories = _capture_directories(root)
    if not directories:
        raise CorpusError(f"{root}: no captures found")
    captures: list[Capture] = []
    seen: set[str] = set()
    corpus_ids: set[str] = set()
    for relative in directories:
        directory = root / relative
        where = relative or "."
        try:
            manifest = _read_manifest(directory)
            validate_manifest(manifest, where)
        except (CorpusError, DocumentError) as exc:
            raise CorpusError(f"{where}: {exc}" if not str(exc).startswith(where) else str(exc)) from exc
        identity = manifest["identity"]
        capture_id = identity["capture_id"]
        if capture_id in seen:
            raise CorpusError(f"{where}: duplicate capture_id {capture_id!r}")
        seen.add(capture_id)
        corpus_ids.add(identity["corpus_id"])
        telemetry = directory / manifest["capture"]["path"]
        try:
            data = telemetry.read_bytes()
        except OSError as exc:
            raise CorpusError(f"{where}: cannot read telemetry ({exc})") from exc
        digest = hashlib.sha256(data).hexdigest()
        declared = manifest["capture"].get("sha256")
        if declared is not None and declared != digest:
            raise CorpusError(f"{where}: telemetry digest mismatch (manifest {declared[:12]}…, file {digest[:12]}…)")
        try:
            spans = tuple(read_otlp(telemetry))
        except ValueError as exc:
            raise CorpusError(f"{where}: {exc}") from exc
        captures.append(
            Capture(
                scenario_id=identity["scenario_id"],
                capture_id=capture_id,
                manifest=manifest,
                spans=spans,
                path=telemetry,
                digest=digest,
                declared_digest=declared,
            )
        )
    if len(corpus_ids) != 1:
        raise CorpusError(f"{root}: captures declare different corpus ids: {sorted(corpus_ids)}")
    return Corpus(corpus_ids.pop(), captures, root)
