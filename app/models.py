from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass(slots=True)
class ParsedRow:
    source_file: str
    row_id: str
    raw_data: dict[str, Any]
    raw_text: str


@dataclass(slots=True)
class NormalizedRow:
    source_file: str
    row_id: str
    doc_number_raw: str | None = None
    doc_number_norm: str | None = None
    doc_date_raw: str | None = None
    doc_date_norm: date | None = None
    amount_raw: str | None = None
    amount_norm: Decimal | None = None
    operation_type_norm: str | None = None
    payment_ref_raw: str | None = None
    payment_ref_norm: str | None = None
    currency: str | None = None
    counterparty: str | None = None
    notes: str | None = None
    raw_text: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DeidentifiedRow:
    row: NormalizedRow
    ai_payload: dict[str, Any]
    tokenized_fields: dict[str, str]


@dataclass(slots=True)
class MatchCandidate:
    left_row_id: str
    right_row_id: str
    match_type: str
    confidence: float
    reasons: list[str]
    diff: dict[str, Any]


@dataclass(slots=True)
class MatchResult:
    matches: list[MatchCandidate]
    review_queue: list[MatchCandidate]
    unmatched_left: list[str]
    unmatched_right: list[str]
