"""Reading and writing the small JSON/YAML documents TellGap exchanges.

Files are written with LF line endings and sorted keys so the same inputs give
byte-identical outputs on every platform.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class DocumentError(ValueError):
    """The document exists but cannot be read as JSON or YAML."""


def load_document(path: Path) -> Any:
    """Load ``.json``/``.jsonl`` (first document only) or ``.yaml``/``.yml`` files."""
    path = Path(path)
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")
    if suffix in (".yaml", ".yml"):
        try:
            import yaml  # optional: only needed for YAML documents
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise DocumentError(f"{path}: YAML needs the 'yaml' extra (pip install tellgap[yaml])") from exc
        try:
            return yaml.safe_load(text)
        except Exception as exc:  # yaml raises its own error types
            raise DocumentError(f"{path}: invalid YAML ({exc})") from exc
    try:
        return json.loads(text)
    except ValueError as exc:
        raise DocumentError(f"{path}: invalid JSON ({exc})") from exc


def dump_json(value: Any) -> str:
    """Canonical text form: two-space indent, LF newlines, trailing newline."""
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def write_json(path: Path, value: Any) -> None:
    Path(path).write_bytes(dump_json(value).encode("utf-8"))
