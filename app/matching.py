from __future__ import annotations

from datetime import date
from decimal import Decimal
from itertools import combinations, product

from rapidfuzz import fuzz

from app.config import MatchingConfig
from app.models import MatchCandidate, MatchResult, NormalizedRow


def run_matching(left_rows: list[NormalizedRow], right_rows: list[NormalizedRow], config: MatchingConfig) -> MatchResult:
    exact_matches, used_left, used_right = _find_exact_matches(left_rows, right_rows, config)
    amount_date_matches, amount_date_left, amount_date_right = _find_amount_date_matches(
        left_rows, right_rows, used_left, used_right, config
    )
    used_left |= amount_date_left
    used_right |= amount_date_right
    aggregate_matches, aggregate_left, aggregate_right = _find_aggregate_matches(
        left_rows, right_rows, used_left, used_right, config
    )
    used_left |= aggregate_left
    used_right |= aggregate_right
    fuzzy_candidates = _find_fuzzy_candidates(left_rows, right_rows, used_left, used_right, config)

    matches = list(exact_matches) + list(amount_date_matches) + list(aggregate_matches)
    review_queue: list[MatchCandidate] = []
    unmatched_left: list[str] = []
    unmatched_right: list[str] = []

    matched_left = set(used_left)
    matched_right = set(used_right)

    for candidate in sorted(fuzzy_candidates, key=lambda item: item.confidence, reverse=True):
        if candidate.left_row_id in matched_left or candidate.right_row_id in matched_right:
            continue
        if candidate.confidence >= config.auto_match_min_confidence:
            matches.append(candidate)
            matched_left.add(candidate.left_row_id)
            matched_right.add(candidate.right_row_id)
        elif candidate.confidence >= config.review_min_confidence:
            review_queue.append(candidate)

    unmatched_left.extend([row.row_id for row in left_rows if row.row_id not in matched_left])
    unmatched_right.extend([row.row_id for row in right_rows if row.row_id not in matched_right])
    return MatchResult(matches=matches, review_queue=review_queue, unmatched_left=unmatched_left, unmatched_right=unmatched_right)


def _find_exact_matches(
    left_rows: list[NormalizedRow],
    right_rows: list[NormalizedRow],
    config: MatchingConfig,
) -> tuple[list[MatchCandidate], set[str], set[str]]:
    right_index: dict[tuple[str, str, str], NormalizedRow] = {}
    for row in right_rows:
        key = _exact_key(row)
        if key:
            right_index[key] = row
    matches: list[MatchCandidate] = []
    used_left: set[str] = set()
    used_right: set[str] = set()
    for left in left_rows:
        key = _exact_key(left)
        if not key:
            continue
        right = right_index.get(key)
        if not right or right.row_id in used_right:
            continue
        used_left.add(left.row_id)
        used_right.add(right.row_id)
        matches.append(
            MatchCandidate(
                left_row_id=left.row_id,
                right_row_id=right.row_id,
                match_type="exact",
                confidence=config.exact_match_confidence,
                reasons=["normalized number/date/amount are equal"],
                diff=_build_diff(left, right),
            )
        )
    return matches, used_left, used_right


def _find_fuzzy_candidates(
    left_rows: list[NormalizedRow],
    right_rows: list[NormalizedRow],
    used_left: set[str],
    used_right: set[str],
    config: MatchingConfig,
) -> list[MatchCandidate]:
    candidates: list[MatchCandidate] = []
    remaining_left = [row for row in left_rows if row.row_id not in used_left]
    remaining_right = [row for row in right_rows if row.row_id not in used_right]
    for left, right in product(remaining_left, remaining_right):
        confidence, reasons = _score_pair(left, right, config)
        if confidence <= 0:
            continue
        candidates.append(
            MatchCandidate(
                left_row_id=left.row_id,
                right_row_id=right.row_id,
                match_type="fuzzy",
                confidence=confidence,
                reasons=reasons,
                diff=_build_diff(left, right),
            )
        )
    return candidates


def _find_amount_date_matches(
    left_rows: list[NormalizedRow],
    right_rows: list[NormalizedRow],
    used_left: set[str],
    used_right: set[str],
    config: MatchingConfig,
) -> tuple[list[MatchCandidate], set[str], set[str]]:
    remaining_left = [row for row in left_rows if row.row_id not in used_left]
    remaining_right = [row for row in right_rows if row.row_id not in used_right]
    left_counts = _count_amount_date_keys(remaining_left)
    right_counts = _count_amount_date_keys(remaining_right)
    right_index: dict[tuple[str, str], NormalizedRow] = {}
    for row in remaining_right:
        key = _amount_date_key(row)
        if key and right_counts.get(key) == 1:
            right_index[key] = row
    matches: list[MatchCandidate] = []
    matched_left: set[str] = set()
    matched_right: set[str] = set()
    for left in remaining_left:
        key = _amount_date_key(left)
        if not key or left_counts.get(key) != 1:
            continue
        right = right_index.get(key)
        if not right:
            continue
        if left.row_id in matched_left or right.row_id in matched_right:
            continue
        if not _operation_compatible(left, right):
            continue
        matched_left.add(left.row_id)
        matched_right.add(right.row_id)
        matches.append(
            MatchCandidate(
                left_row_id=left.row_id,
                right_row_id=right.row_id,
                match_type="amount_date",
                confidence=config.auto_match_min_confidence,
                reasons=["auto by unique amount+date", "operation type is compatible"],
                diff=_build_diff(left, right),
            )
        )
    return matches, matched_left, matched_right


def _find_aggregate_matches(
    left_rows: list[NormalizedRow],
    right_rows: list[NormalizedRow],
    used_left: set[str],
    used_right: set[str],
    config: MatchingConfig,
) -> tuple[list[MatchCandidate], set[str], set[str]]:
    remaining_left = [row for row in left_rows if row.row_id not in used_left]
    remaining_right = [row for row in right_rows if row.row_id not in used_right]
    tolerance = Decimal(str(config.amount_abs_tolerance))
    date_tolerance = config.date_day_tolerance + 2
    scored_candidates: list[tuple[float, MatchCandidate, set[str], set[str]]] = []

    for left_pair in combinations(remaining_left, 2):
        if any(row.amount_norm is None for row in left_pair):
            continue
        left_sum = sum((row.amount_norm for row in left_pair), Decimal("0"))
        for right in remaining_right:
            if right.amount_norm is None:
                continue
            if abs(left_sum - right.amount_norm) > tolerance:
                continue
            if not all(_operation_compatible(left, right) for left in left_pair):
                continue
            if not _aggregate_date_compatible(list(left_pair), [right], date_tolerance):
                continue
            score = _aggregate_candidate_score(left_sum, right.amount_norm, list(left_pair), [right], date_tolerance)
            candidate = MatchCandidate(
                left_row_id=left_pair[0].row_id,
                right_row_id=right.row_id,
                match_type="aggregate",
                confidence=min(1.0, config.auto_match_min_confidence + (score * 0.02)),
                reasons=["auto by aggregate amount (2:1)", "operation type is compatible"],
                diff={
                    "doc_number_left": left_pair[0].doc_number_raw,
                    "doc_number_right": right.doc_number_raw,
                    "doc_date_left": left_pair[0].doc_date_raw,
                    "doc_date_right": right.doc_date_raw,
                    "amount_left": str(left_sum),
                    "amount_right": right.amount_raw or str(right.amount_norm),
                    "related_left_row_ids": [left_pair[0].row_id, left_pair[1].row_id],
                    "related_right_row_ids": [right.row_id],
                },
            )
            scored_candidates.append((score, candidate, {left_pair[0].row_id, left_pair[1].row_id}, {right.row_id}))

    for right_pair in combinations(remaining_right, 2):
        if any(row.amount_norm is None for row in right_pair):
            continue
        right_sum = sum((row.amount_norm for row in right_pair), Decimal("0"))
        for left in remaining_left:
            if left.amount_norm is None:
                continue
            if abs(right_sum - left.amount_norm) > tolerance:
                continue
            if not all(_operation_compatible(left, right) for right in right_pair):
                continue
            if not _aggregate_date_compatible([left], list(right_pair), date_tolerance):
                continue
            score = _aggregate_candidate_score(left.amount_norm, right_sum, [left], list(right_pair), date_tolerance)
            candidate = MatchCandidate(
                left_row_id=left.row_id,
                right_row_id=right_pair[0].row_id,
                match_type="aggregate",
                confidence=min(1.0, config.auto_match_min_confidence + (score * 0.02)),
                reasons=["auto by aggregate amount (1:2)", "operation type is compatible"],
                diff={
                    "doc_number_left": left.doc_number_raw,
                    "doc_number_right": right_pair[0].doc_number_raw,
                    "doc_date_left": left.doc_date_raw,
                    "doc_date_right": right_pair[0].doc_date_raw,
                    "amount_left": left.amount_raw or str(left.amount_norm),
                    "amount_right": str(right_sum),
                    "related_left_row_ids": [left.row_id],
                    "related_right_row_ids": [right_pair[0].row_id, right_pair[1].row_id],
                },
            )
            scored_candidates.append((score, candidate, {left.row_id}, {right_pair[0].row_id, right_pair[1].row_id}))

    matches: list[MatchCandidate] = []
    matched_left: set[str] = set()
    matched_right: set[str] = set()
    for _, candidate, candidate_left, candidate_right in sorted(scored_candidates, key=lambda item: item[0], reverse=True):
        if candidate_left & matched_left or candidate_right & matched_right:
            continue
        matches.append(candidate)
        matched_left |= candidate_left
        matched_right |= candidate_right
    return matches, matched_left, matched_right


def _score_pair(left: NormalizedRow, right: NormalizedRow, config: MatchingConfig) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = 0.0
    doc_weight, date_weight, amount_weight = _resolve_weights(left, right, reasons)
    left_has_doc = bool(left.doc_number_norm)
    right_has_doc = bool(right.doc_number_norm)

    doc_score = _doc_similarity(left.doc_number_norm, right.doc_number_norm)
    if doc_score > 0:
        score += doc_weight * doc_score
        reasons.append(f"doc number similarity={doc_score:.2f}")

    date_score = _date_similarity(left.doc_date_norm, right.doc_date_norm, config.date_day_tolerance)
    if date_score > 0:
        score += date_weight * date_score
        reasons.append(f"date proximity={date_score:.2f}")

    amount_score = _amount_similarity(left.amount_norm, right.amount_norm, Decimal(str(config.amount_abs_tolerance)))
    if amount_score > 0:
        score += amount_weight * amount_score
        reasons.append(f"amount proximity={amount_score:.2f}")

    operation_score = _operation_similarity(left, right)
    if operation_score > 0:
        score += 0.10 * operation_score
        reasons.append(f"operation compatibility={operation_score:.2f}")

    payment_ref_score = _payment_ref_similarity(left.payment_ref_norm, right.payment_ref_norm)
    if payment_ref_score > 0:
        score += 0.10 * payment_ref_score
        reasons.append(f"payment ref similarity={payment_ref_score:.2f}")

    if not left_has_doc and not right_has_doc and date_score == 1.0 and amount_score == 1.0:
        reasons.append("auto by amount+date (doc number missing in both rows)")
        score = max(score, config.auto_match_min_confidence)

    return min(score, 1.0), reasons


def _resolve_weights(left: NormalizedRow, right: NormalizedRow, reasons: list[str]) -> tuple[float, float, float]:
    left_has_doc = bool(left.doc_number_norm)
    right_has_doc = bool(right.doc_number_norm)
    if left_has_doc and right_has_doc:
        return 0.5, 0.25, 0.25
    if not left_has_doc and not right_has_doc:
        reasons.append("doc number missing in both rows; applying relaxed date/amount scoring")
        return 0.0, 0.35, 0.35
    reasons.append("doc number missing in one row; applying relaxed date/amount scoring")
    return 0.0, 0.30, 0.30


def _doc_similarity(left: str | None, right: str | None) -> float:
    if not left or not right:
        return 0.0
    return fuzz.ratio(left, right) / 100.0


def _date_similarity(left: date | None, right: date | None, tolerance_days: int) -> float:
    if not left or not right:
        return 0.0
    delta = abs((left - right).days)
    if delta > tolerance_days:
        return 0.0
    return max(0.0, 1 - (delta / max(tolerance_days, 1)))


def _amount_similarity(left: Decimal | None, right: Decimal | None, tolerance: Decimal) -> float:
    if left is None or right is None:
        return 0.0
    delta = abs(left - right)
    if delta > tolerance:
        return 0.0
    return float(max(Decimal("0"), Decimal("1") - (delta / tolerance)))


def _operation_similarity(left: NormalizedRow, right: NormalizedRow) -> float:
    if not left.operation_type_norm or not right.operation_type_norm:
        return 0.0
    return 1.0 if left.operation_type_norm == right.operation_type_norm else 0.0


def _operation_compatible(left: NormalizedRow, right: NormalizedRow) -> bool:
    if not left.operation_type_norm or not right.operation_type_norm:
        return True
    return left.operation_type_norm == right.operation_type_norm


def _payment_ref_similarity(left: str | None, right: str | None) -> float:
    if not left or not right:
        return 0.0
    return fuzz.ratio(left, right) / 100.0


def _amount_date_key(row: NormalizedRow) -> tuple[str, str] | None:
    if not row.doc_date_norm or row.amount_norm is None:
        return None
    return row.doc_date_norm.isoformat(), str(row.amount_norm)


def _count_amount_date_keys(rows: list[NormalizedRow]) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for row in rows:
        key = _amount_date_key(row)
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return counts


def _aggregate_date_compatible(left_rows: list[NormalizedRow], right_rows: list[NormalizedRow], tolerance_days: int) -> bool:
    left_dates = [row.doc_date_norm for row in left_rows if row.doc_date_norm]
    right_dates = [row.doc_date_norm for row in right_rows if row.doc_date_norm]
    if not left_dates or not right_dates:
        return True
    for left_date in left_dates:
        for right_date in right_dates:
            if abs((left_date - right_date).days) <= tolerance_days:
                return True
    return False


def _aggregate_candidate_score(
    left_amount: Decimal,
    right_amount: Decimal,
    left_rows: list[NormalizedRow],
    right_rows: list[NormalizedRow],
    tolerance_days: int,
) -> float:
    amount_delta = abs(left_amount - right_amount)
    amount_score = float(max(Decimal("0"), Decimal("1") - amount_delta))
    left_dates = [row.doc_date_norm for row in left_rows if row.doc_date_norm]
    right_dates = [row.doc_date_norm for row in right_rows if row.doc_date_norm]
    if not left_dates or not right_dates:
        date_score = 0.7
    else:
        min_delta = min(abs((l - r).days) for l in left_dates for r in right_dates)
        date_score = max(0.0, 1 - (min_delta / max(tolerance_days, 1)))
    return 0.7 * amount_score + 0.3 * date_score


def _exact_key(row: NormalizedRow) -> tuple[str, str, str] | None:
    if not row.doc_number_norm or not row.doc_date_norm or row.amount_norm is None:
        return None
    return row.doc_number_norm, row.doc_date_norm.isoformat(), str(row.amount_norm)


def _build_diff(left: NormalizedRow, right: NormalizedRow) -> dict[str, str | None]:
    return {
        "doc_number_left": left.doc_number_raw,
        "doc_number_right": right.doc_number_raw,
        "payment_ref_left": left.payment_ref_raw,
        "payment_ref_right": right.payment_ref_raw,
        "operation_left": left.operation_type_norm,
        "operation_right": right.operation_type_norm,
        "doc_date_left": left.doc_date_raw,
        "doc_date_right": right.doc_date_raw,
        "amount_left": left.amount_raw,
        "amount_right": right.amount_raw,
    }
