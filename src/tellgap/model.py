"""The record model: what a span is inside TellGap, before any policy touches it."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

UNSET = "UNSET"
OK = "OK"
ERROR = "ERROR"

#: OTLP/JSON prints the status enum by name; some writers use the numeric value.
STATUS_CODES = {
    0: UNSET,
    1: OK,
    2: ERROR,
    "STATUS_CODE_UNSET": UNSET,
    "STATUS_CODE_OK": OK,
    "STATUS_CODE_ERROR": ERROR,
}

#: Fields that identify or time a span. They align and select observations and never count as evidence.
IDENTITY_FIELDS = ("trace_id", "span_id", "parent_span_id", "start_time", "end_time")


@dataclass(frozen=True, slots=True)
class Span:
    trace_id: str
    span_id: str
    parent_span_id: str
    service: str
    name: str
    kind: str
    status: str
    attributes: tuple[tuple[str, str], ...] = ()
    start_time: str = ""
    end_time: str = ""
    #: Attributes whose recorded value was not a string. Values are rendered as
    #: text; these are the ones a Collector condition with a string literal
    #: would not match.
    typed: tuple[str, ...] = ()

    def attribute(self, key: str) -> str | None:
        for name, value in self.attributes:
            if name == key:
                return value
        return None

    def replace_attributes(self, attributes: Iterable[tuple[str, str]], typed: Iterable[str] | None = None) -> "Span":
        return Span(
            self.trace_id,
            self.span_id,
            self.parent_span_id,
            self.service,
            self.name,
            self.kind,
            self.status,
            tuple(sorted(attributes)),
            self.start_time,
            self.end_time,
            self.typed if typed is None else tuple(sorted(set(typed))),
        )
