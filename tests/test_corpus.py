"""Corpus loading: manifest validation, digests, discovery and consistency.

Every test works on a fresh copy under ``tmp_path``; nothing here touches the committed examples.
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from tellgap.corpus import CorpusError, load_corpus, validate_manifest
from tellgap.documents import load_document
from tellgap.fixtures.toy_checkout import manifest, write_corpus

PAYMENT = Path("payment_failure") / "payment_failure-run-1"
#: Built with chr() so the test reads the same whatever the file's escaping rules.
BACKSLASH = chr(92)


def fresh(tmp_path: Path, variant: str = "stable") -> Path:
    write_corpus(tmp_path, variant, 2 if variant == "unstable" else 1)
    return tmp_path


def manifest_path(root: Path, capture: Path = PAYMENT) -> Path:
    return root / capture / "manifest.json"


def rewrite(path: Path, change) -> None:
    document = load_document(path)
    change(document)
    path.write_bytes((json.dumps(document, indent=2) + "\n").encode("utf-8"))


def test_the_toy_corpus_loads_with_its_index(tmp_path):
    built = load_corpus(fresh(tmp_path))
    assert (built.id, len(built.captures), built.sensitivity) == ("toy-checkout", 5, "synthetic")
    assert built.scenarios == ["healthy", "payment_failure", "payment_unreachable", "provider_busy", "provider_down"]
    assert built.healthy_classes == ["healthy"] and len(built.fault_classes) == 4
    assert built.symptoms["payment_failure"] == "checkout_error"
    assert set(built.digest_map()) == {capture.capture_id for capture in built.captures}


def test_captures_are_discovered_without_an_index(tmp_path):
    root = fresh(tmp_path)
    (root / "corpus.json").unlink()
    assert len(load_corpus(root).captures) == 5


def test_an_incomplete_capture_is_a_fact_not_an_error(tmp_path):
    built = load_corpus(fresh(tmp_path, "incomplete"))
    marked = [capture for capture in built.captures if not capture.complete]
    assert [capture.capture_id for capture in marked] == ["provider_busy-run-1"]


def test_a_changed_telemetry_file_fails_the_digest(tmp_path):
    root = fresh(tmp_path)
    spans = root / PAYMENT / "spans.json"
    document = json.loads(spans.read_text(encoding="utf-8"))
    document[0]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["name"] = "renamed"
    spans.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(CorpusError, match="digest mismatch"):
        load_corpus(root)


def test_a_missing_digest_is_taken_from_the_file(tmp_path):
    root = fresh(tmp_path)
    rewrite(manifest_path(root), lambda d: d["capture"].update(sha256=None))
    capture = next(c for c in load_corpus(root).captures if c.capture_id == "payment_failure-run-1")
    assert capture.declared_digest is None and len(capture.digest) == 64


def test_duplicate_capture_ids_are_rejected(tmp_path):
    root = fresh(tmp_path)
    shutil.copytree(root / PAYMENT, root / "healthy" / "payment_failure-run-1")
    rewrite(root / "corpus.json", lambda d: d["captures"].append("healthy/payment_failure-run-1"))
    with pytest.raises(CorpusError, match="duplicate capture_id"):
        load_corpus(root)


def test_captures_must_declare_one_corpus_id(tmp_path):
    root = fresh(tmp_path)
    rewrite(manifest_path(root), lambda d: d["identity"].update(corpus_id="another"))
    with pytest.raises(CorpusError, match="different corpus ids"):
        load_corpus(root)


def test_a_failure_class_cannot_mix_roles_or_symptoms(tmp_path):
    root = fresh(tmp_path)
    busy = manifest_path(root, Path("provider_busy") / "provider_busy-run-1")

    def as_payment(document, symptom=None):
        document["identity"]["failure_class"] = "payment"
        if symptom:
            document["workflow"]["symptom"] = symptom

    rewrite(manifest_path(root), as_payment)
    rewrite(busy, lambda document: as_payment(document, "busy_error"))
    with pytest.raises(CorpusError, match="mixes roles or symptoms"):
        load_corpus(root)


def test_a_bad_index_is_an_input_error(tmp_path):
    root = fresh(tmp_path)
    (root / "corpus.json").write_text('{"captures": 5}', encoding="utf-8")
    with pytest.raises(CorpusError, match="'captures' must be a list"):
        load_corpus(root)


def test_telemetry_that_is_not_otlp_is_an_input_error_naming_the_capture(tmp_path):
    root = fresh(tmp_path)
    (root / PAYMENT / "spans.json").write_text('{"metrics": []}', encoding="utf-8")
    rewrite(manifest_path(root), lambda d: d["capture"].update(sha256=None))
    with pytest.raises(CorpusError, match="payment_failure/payment_failure-run-1.*resourceSpans"):
        load_corpus(root)


def test_missing_pieces_are_input_errors(tmp_path):
    root = fresh(tmp_path)
    (root / PAYMENT / "spans.json").unlink()
    with pytest.raises(CorpusError, match="cannot read telemetry"):
        load_corpus(root)
    with pytest.raises(CorpusError, match="corpus directory not found"):
        load_corpus(tmp_path / "nowhere")
    (tmp_path / "empty").mkdir()
    with pytest.raises(CorpusError, match="no captures"):
        load_corpus(tmp_path / "empty")


def test_a_broken_manifest_names_its_capture(tmp_path):
    root = fresh(tmp_path)
    manifest_path(root).write_text("{not json", encoding="utf-8")
    with pytest.raises(CorpusError, match="payment_failure/payment_failure-run-1.*invalid JSON"):
        load_corpus(root)


def test_yaml_manifests_are_accepted_when_pyyaml_is_installed(tmp_path):
    yaml = pytest.importorskip("yaml")
    root = fresh(tmp_path)
    for path in root.glob("*/*/manifest.json"):
        document = load_document(path)
        path.with_suffix(".yaml").write_bytes(yaml.safe_dump(document, sort_keys=False).encode("utf-8"))
        path.unlink()
    assert len(load_corpus(root).captures) == 5


def valid() -> dict:
    return manifest("healthy", "c", "0" * 64, 3)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda m: m.pop("quality"), "missing 'quality'"),
        (lambda m: m.update(extra=1), "unknown field 'extra'"),
        (lambda m: m.update(schema_version="0.9"), "schema_version"),
        (lambda m: m["identity"].update(role="unknown"), "identity.role"),
        (lambda m: m["identity"].update(failure_class=""), "identity.failure_class"),
        (lambda m: m.update(identity="healthy"), "identity: expected an object"),
        (lambda m: m["workflow"].update(symptom=""), "workflow.symptom"),
        (lambda m: m["provenance"].update(source="guess"), "provenance.source"),
        (lambda m: m["provenance"].update(collector_version=3), "collector_version"),
        (lambda m: m["ground_truth"].pop("verified_by"), "verified_by"),
        (lambda m: m["ground_truth"].update(outcomes={"attempted": 1}), "outcomes.succeeded"),
        (lambda m: m["ground_truth"].update(outcomes={"attempted": 1.5, "succeeded": 0, "failed": 1}), "attempted"),
        (lambda m: m["ground_truth"].update(outcomes={"attempted": True, "succeeded": 0, "failed": 0}), "attempted"),
        (lambda m: m["ground_truth"].update(outcomes={"attempted": 1, "succeeded": 2, "failed": 0}), "succeeded"),
        (lambda m: m["capture"].update(format="protobuf"), "capture.format"),
        (lambda m: m["capture"].update(path="../elsewhere.json"), "must stay inside"),
        (lambda m: m["capture"].update(path=".." + BACKSLASH + "elsewhere.json"), "must stay inside"),
        (lambda m: m["capture"].update(path="/etc/passwd"), "must stay inside"),
        (lambda m: m["capture"].update(path="C:/telemetry.json"), "must stay inside"),
        (lambda m: m["capture"].update(path="C:telemetry.json"), "must stay inside"),
        (lambda m: m["capture"].update(path=BACKSLASH * 2 + "server" + BACKSLASH + "share.json"), "must stay inside"),
        (lambda m: m["capture"].update(sha256="abc"), "sha256"),
        (lambda m: m["capture"].update(window={"start": "2026-01-01T00:00:00Z"}), "window.end"),
        (lambda m: m["quality"].update(expected_operations=-1), "expected_operations"),
        (lambda m: m["quality"].update(expected_operations=1), "exceeds"),
        (lambda m: m["quality"].update(capture_complete="yes"), "capture_complete"),
        (lambda m: m["sensitivity"].update(classification="secret"), "sensitivity.classification"),
    ],
)
def test_manifest_fields_are_validated(change, message):
    document = valid()
    change(document)
    with pytest.raises(CorpusError, match=message):
        validate_manifest(document, "capture")


def test_a_valid_manifest_with_optional_fields_passes():
    validate_manifest(valid(), "capture")
    document = valid()
    document["capture"]["window"] = {"start": "2026-01-01T00:00:00Z", "end": "2026-01-01T00:01:00Z"}
    document["ground_truth"].update(root_cause_component="payment", affected_dependency=None)
    document["provenance"].update(application_version=None, collector_version="0.167.0")
    validate_manifest(copy.deepcopy(document), "capture")
    with pytest.raises(CorpusError):
        validate_manifest(["healthy"], "capture")
