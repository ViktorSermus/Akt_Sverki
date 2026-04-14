from __future__ import annotations

from io import BytesIO

import pandas as pd

from app.models import MatchResult, NormalizedRow


def build_export_frames(match_result: MatchResult, left_rows: list[NormalizedRow], right_rows: list[NormalizedRow]) -> dict[str, pd.DataFrame]:
    left_map = {row.row_id: row for row in left_rows}
    right_map = {row.row_id: row for row in right_rows}

    matched_rows = [_pair_to_record(candidate, left_map, right_map, candidate.match_type) for candidate in match_result.matches]
    review_rows = [_pair_to_record(candidate, left_map, right_map, "review") for candidate in match_result.review_queue]
    unmatched_rows = [_single_to_record(row_id, "left", left_map) for row_id in match_result.unmatched_left]
    unmatched_rows.extend([_single_to_record(row_id, "right", right_map) for row_id in match_result.unmatched_right])
    protocol_rows = [
        _review_to_disagreement(candidate, left_map, right_map) for candidate in match_result.review_queue
    ]
    protocol_rows.extend(
        [
            _unmatched_to_disagreement(row_id, "left", left_map)
            for row_id in match_result.unmatched_left
            if _is_material_row(left_map[row_id])
        ]
    )
    protocol_rows.extend(
        [
            _unmatched_to_disagreement(row_id, "right", right_map)
            for row_id in match_result.unmatched_right
            if _is_material_row(right_map[row_id])
        ]
    )

    return {
        "matched": pd.DataFrame(matched_rows),
        "review_queue": pd.DataFrame(review_rows),
        "unmatched": pd.DataFrame(unmatched_rows),
        "protocol_disagreements": pd.DataFrame(protocol_rows),
    }


def export_excel(frames: dict[str, pd.DataFrame]) -> bytes:
    out = BytesIO()
    with pd.ExcelWriter(out, engine="xlsxwriter") as writer:
        for sheet_name, frame in frames.items():
            safe_name = sheet_name[:31]
            frame.to_excel(writer, sheet_name=safe_name, index=False)
    return out.getvalue()


def _pair_to_record(candidate, left_map: dict[str, NormalizedRow], right_map: dict[str, NormalizedRow], status: str) -> dict[str, object]:
    left = left_map[candidate.left_row_id]
    right = right_map[candidate.right_row_id]
    related_left = candidate.diff.get("related_left_row_ids") if isinstance(candidate.diff, dict) else None
    related_right = candidate.diff.get("related_right_row_ids") if isinstance(candidate.diff, dict) else None
    return {
        "status": status,
        "confidence": round(candidate.confidence, 4),
        "left_row_id": left.row_id,
        "right_row_id": right.row_id,
        "left_doc_number": left.doc_number_raw,
        "right_doc_number": right.doc_number_raw,
        "left_date": left.doc_date_raw,
        "right_date": right.doc_date_raw,
        "left_amount": str(left.amount_norm) if left.amount_norm is not None else left.amount_raw,
        "right_amount": str(right.amount_norm) if right.amount_norm is not None else right.amount_raw,
        "related_left_row_ids": ", ".join(related_left) if isinstance(related_left, list) else None,
        "related_right_row_ids": ", ".join(related_right) if isinstance(related_right, list) else None,
    }


def _single_to_record(row_id: str, side: str, rows: dict[str, NormalizedRow]) -> dict[str, object]:
    row = rows[row_id]
    return {
        "status": "unmatched",
        "side": side,
        "row_id": row.row_id,
        "doc_number": row.doc_number_raw,
        "date": row.doc_date_raw,
        "amount": str(row.amount_norm) if row.amount_norm is not None else row.amount_raw,
    }


def _review_to_disagreement(candidate, left_map: dict[str, NormalizedRow], right_map: dict[str, NormalizedRow]) -> dict[str, object]:
    left = left_map[candidate.left_row_id]
    right = right_map[candidate.right_row_id]
    reason_code = _reason_code(candidate.reasons, candidate.diff)
    return {
        "source": "review_queue",
        "reason_code": reason_code,
        "recommended_action": _recommended_action(reason_code),
        "left_row_id": candidate.left_row_id,
        "right_row_id": candidate.right_row_id,
        "confidence": round(candidate.confidence, 4),
        "left_doc_number": left.doc_number_raw,
        "right_doc_number": right.doc_number_raw,
        "left_date": left.doc_date_raw,
        "right_date": right.doc_date_raw,
        "left_amount": str(left.amount_norm) if left.amount_norm is not None else left.amount_raw,
        "right_amount": str(right.amount_norm) if right.amount_norm is not None else right.amount_raw,
        "reasons": "; ".join(candidate.reasons),
    }


def _unmatched_to_disagreement(row_id: str, side: str, rows: dict[str, NormalizedRow]) -> dict[str, object]:
    row = rows[row_id]
    return {
        "source": "unmatched",
        "reason_code": "NO_COUNTERPART_ROW",
        "recommended_action": "Проверить, есть ли операция у контрагента; запросить первичку/выписку.",
        "left_row_id": row_id if side == "left" else None,
        "right_row_id": row_id if side == "right" else None,
        "confidence": None,
        "left_doc_number": row.doc_number_raw if side == "left" else None,
        "right_doc_number": row.doc_number_raw if side == "right" else None,
        "left_date": row.doc_date_raw if side == "left" else None,
        "right_date": row.doc_date_raw if side == "right" else None,
        "left_amount": str(row.amount_norm) if side == "left" and row.amount_norm is not None else (row.amount_raw if side == "left" else None),
        "right_amount": str(row.amount_norm) if side == "right" and row.amount_norm is not None else (row.amount_raw if side == "right" else None),
        "reasons": "Операция найдена только с одной стороны акта.",
    }


def _reason_code(reasons: list[str], diff: dict[str, object]) -> str:
    doc_left = diff.get("doc_number_left")
    doc_right = diff.get("doc_number_right")
    date_left = diff.get("doc_date_left")
    date_right = diff.get("doc_date_right")
    amount_left = diff.get("amount_left")
    amount_right = diff.get("amount_right")
    if not doc_left and not doc_right:
        return "MISSING_DOC_NUMBER_BOTH"
    if not doc_left or not doc_right:
        return "MISSING_DOC_NUMBER_ONE_SIDE"
    if doc_left != doc_right:
        return "DOC_NUMBER_MISMATCH"
    if amount_left and amount_right and amount_left != amount_right:
        return "AMOUNT_MISMATCH"
    if date_left and date_right and date_left != date_right:
        return "DATE_MISMATCH"
    if any("operation compatibility=0.00" in reason for reason in reasons):
        return "OPERATION_TYPE_MISMATCH"
    return "REQUIRES_REVIEW"


def _recommended_action(reason_code: str) -> str:
    mapping = {
        "MISSING_DOC_NUMBER_BOTH": "Проверить назначение платежа и первичку; при совпадении суммы/даты подтвердить вручную.",
        "MISSING_DOC_NUMBER_ONE_SIDE": "Уточнить номер первичного документа у стороны без номера.",
        "DOC_NUMBER_MISMATCH": "Сверить первичные документы и номера платежных поручений.",
        "AMOUNT_MISMATCH": "Проверить частичную оплату, возврат или корректировку.",
        "DATE_MISMATCH": "Проверить дату проводки и банковской выписки (сдвиг по дням/периодам).",
        "OPERATION_TYPE_MISMATCH": "Проверить тип операции (оплата/возврат/корректировка).",
        "REQUIRES_REVIEW": "Проверить пару вручную по первичке и выписке.",
    }
    return mapping.get(reason_code, "Проверить пару вручную по первичке и выписке.")


def _is_material_row(row: NormalizedRow) -> bool:
    return bool(
        row.amount_norm is not None
        or row.doc_number_norm
        or row.payment_ref_norm
        or row.doc_date_norm
    )
