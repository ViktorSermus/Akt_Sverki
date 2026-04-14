from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.config import MatchingConfig
from app.models import MatchResult, NormalizedRow


@dataclass(slots=True)
class ValidationReport:
    total_left: int
    total_right: int
    matched_count: int
    review_count: int
    unmatched_count: int
    manual_review_share: float
    missing_core_field_rate: float
    left_opening_balance: str | None
    right_opening_balance: str | None
    left_closing_balance: str | None
    right_closing_balance: str | None
    closing_balance_delta: str | None
    closing_balance_ok: bool | None
    quality_warnings: list[str]


def build_validation_report(
    left_rows: list[NormalizedRow],
    right_rows: list[NormalizedRow],
    match_result: MatchResult,
    config: MatchingConfig,
) -> ValidationReport:
    material_rows = [row for row in left_rows + right_rows if _is_material_for_quality(row)]
    total = len(material_rows)
    missing_core = sum(1 for row in material_rows if _missing_core_fields(row))
    missing_core_field_rate = (missing_core / total) if total else 0.0

    review_count = len(match_result.review_queue)
    matched_count = len(match_result.matches)
    unmatched_count = len(match_result.unmatched_left) + len(match_result.unmatched_right)
    manual_review_share = review_count / max(1, matched_count + review_count + unmatched_count)
    left_opening = _extract_balance(left_rows, "opening")
    right_opening = _extract_balance(right_rows, "opening")
    left_closing = _extract_balance(left_rows, "closing")
    right_closing = _extract_balance(right_rows, "closing")
    balance_delta, balance_ok = _compare_closing_balances(left_closing, right_closing, Decimal(str(config.amount_abs_tolerance)))

    warnings: list[str] = []
    if manual_review_share > config.manual_review_share_max:
        warnings.append("manual review share is above target")
    if total >= 20 and missing_core_field_rate > config.missing_core_field_rate_max:
        warnings.append("missing core field rate is above target")
    if balance_ok is False:
        warnings.append("closing balances differ between documents")
    if left_closing is None or right_closing is None:
        warnings.append("closing balance not found in one or both documents")

    return ValidationReport(
        total_left=len(left_rows),
        total_right=len(right_rows),
        matched_count=matched_count,
        review_count=review_count,
        unmatched_count=unmatched_count,
        manual_review_share=manual_review_share,
        missing_core_field_rate=missing_core_field_rate,
        left_opening_balance=_format_decimal(left_opening),
        right_opening_balance=_format_decimal(right_opening),
        left_closing_balance=_format_decimal(left_closing),
        right_closing_balance=_format_decimal(right_closing),
        closing_balance_delta=_format_decimal(balance_delta),
        closing_balance_ok=balance_ok,
        quality_warnings=warnings,
    )


def _missing_core_fields(row: NormalizedRow) -> bool:
    if row.extra.get("is_balance_row"):
        return row.amount_norm is None
    return not (row.doc_date_norm and row.amount_norm is not None)


def _is_material_for_quality(row: NormalizedRow) -> bool:
    return bool(row.extra.get("is_operational_row") or row.extra.get("is_balance_row"))


def _extract_balance(rows: list[NormalizedRow], kind: str) -> Decimal | None:
    keywords = ("сальдо начальное", "начальное сальдо", "на начало", "opening balance") if kind == "opening" else (
        "сальдо конечное",
        "конечное сальдо",
        "на конец",
        "closing balance",
        "итоговое сальдо",
    )
    for idx, row in enumerate(rows):
        text = (row.raw_text or "").lower()
        if any(keyword in text for keyword in keywords) and row.amount_norm is not None:
            return row.amount_norm
        if any(keyword in text for keyword in keywords) and row.amount_norm is None:
            nearby = _nearest_amount_around(rows, idx, window=2)
            if nearby is not None:
                return nearby
    # Fallback: if labeled balance row exists with amount.
    for idx, row in enumerate(rows):
        if row.extra.get("is_balance_row") and row.amount_norm is not None:
            return row.amount_norm
        if row.extra.get("is_balance_row") and row.amount_norm is None:
            nearby = _nearest_amount_around(rows, idx, window=2)
            if nearby is not None:
                return nearby
    return None


def _compare_closing_balances(left: Decimal | None, right: Decimal | None, tolerance: Decimal) -> tuple[Decimal | None, bool | None]:
    if left is None or right is None:
        return None, None
    delta = abs(left - right)
    return delta, delta <= tolerance


def _format_decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value.quantize(Decimal("0.01")))


def _nearest_amount_around(rows: list[NormalizedRow], idx: int, window: int) -> Decimal | None:
    best: Decimal | None = None
    best_distance: int | None = None
    left = max(0, idx - window)
    right = min(len(rows), idx + window + 1)
    for cur in range(left, right):
        if cur == idx:
            continue
        row = rows[cur]
        if row.amount_norm is None:
            continue
        distance = abs(cur - idx)
        if best is None or best_distance is None or distance < best_distance:
            best = row.amount_norm
            best_distance = distance
    return best
