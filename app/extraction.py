from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.models import NormalizedRow, ParsedRow

DOC_NUMBER_RE = re.compile(r"(?:док(?:умент)?[а-я]*\s*№?|№)\s*([A-Za-zА-Яа-я0-9\-/]+)", re.IGNORECASE)
DATE_RE = re.compile(r"\b(\d{2}[./-]\d{2}[./-]\d{2,4})\b")
AMOUNT_RE = re.compile(r"(?<!\d)(\d{1,3}(?:[\s\u00A0]\d{3})*(?:[.,]\d{2})|\d+(?:[.,]\d{2}))(?!\d)")
CURRENCY_RE = re.compile(r"\b(RUB|RUR|USD|EUR|KZT|руб\.?|тенге|доллар(?:ов)?|евро)\b", re.IGNORECASE)
PAYMENT_REF_PAREN_RE = re.compile(r"\((\d{1,12})\s+от\s+\d{2}[./-]\d{2}[./-]\d{2,4}\)", re.IGNORECASE)
PAYMENT_REF_WORD_RE = re.compile(
    r"(?:поступление(?:\s+денежных\s+средств)?|оплата|платеж[а-я]*|п\/п)\s+([A-Za-zА-Яа-я0-9\-/]{1,20})",
    re.IGNORECASE,
)
BALANCE_RE = re.compile(r"(?:сальдо|остаток|оборот[а-я]*|opening\s+balance|closing\s+balance|na\s+konec|na\s+nachalo|на\s+конец|на\s+начало)", re.IGNORECASE)


def normalize_rows(rows: list[ParsedRow]) -> list[NormalizedRow]:
    normalized: list[NormalizedRow] = []
    for row in rows:
        text = row.raw_text or ""
        doc_number_raw = _extract_doc_number(text)
        payment_ref_raw = _extract_payment_ref(text)
        doc_date_raw = _extract_date(text)
        amount_raw = _extract_amount(text)
        amount_norm = _parse_amount(amount_raw)
        currency = _extract_currency(text)
        operation_type_norm = _extract_operation_type(text)
        is_balance_row = _is_balance_row(text)
        is_operational_row = _is_operational_row(
            text=text,
            amount_norm=amount_norm,
            doc_date_raw=doc_date_raw,
            operation_type_norm=operation_type_norm,
            payment_ref_raw=payment_ref_raw,
            doc_number_raw=doc_number_raw,
            is_balance_row=is_balance_row,
        )
        normalized.append(
            NormalizedRow(
                source_file=row.source_file,
                row_id=row.row_id,
                doc_number_raw=doc_number_raw,
                doc_number_norm=_normalize_doc_number(doc_number_raw),
                payment_ref_raw=payment_ref_raw,
                payment_ref_norm=_normalize_doc_number(payment_ref_raw),
                doc_date_raw=doc_date_raw,
                doc_date_norm=_parse_date(doc_date_raw),
                amount_raw=amount_raw,
                amount_norm=amount_norm,
                operation_type_norm=operation_type_norm,
                currency=currency,
                counterparty=_extract_counterparty(row.raw_data),
                notes=text,
                raw_text=text,
                extra={
                    "raw_data": row.raw_data,
                    "is_operational_row": is_operational_row,
                    "is_balance_row": is_balance_row,
                },
            )
        )
    return normalized


def _extract_doc_number(text: str) -> str | None:
    match = DOC_NUMBER_RE.search(text)
    return match.group(1).strip() if match else None


def _extract_date(text: str) -> str | None:
    match = DATE_RE.search(text)
    return match.group(1) if match else None


def _extract_amount(text: str) -> str | None:
    best_candidate: str | None = None
    best_score = -1
    for match in AMOUNT_RE.finditer(text):
        value = match.group(1)
        start = match.start(1)
        end = match.end(1)
        if _is_date_fragment(text, start, end):
            continue
        score = _amount_candidate_score(value)
        if score > best_score:
            best_candidate = value
            best_score = score
    return best_candidate


def _extract_currency(text: str) -> str | None:
    match = CURRENCY_RE.search(text)
    if not match:
        return None
    token = match.group(1).lower()
    if token in {"rub", "rur", "руб", "руб."}:
        return "RUB"
    if token.startswith("доллар") or token == "usd":
        return "USD"
    if token == "eur" or token == "евро":
        return "EUR"
    if token in {"kzt", "тенге"}:
        return "KZT"
    return token.upper()


def _normalize_doc_number(value: str | None) -> str | None:
    if not value:
        return None
    normalized = re.sub(r"[^A-Za-zА-Яа-я0-9]", "", value).upper()
    return normalized or None


def _extract_payment_ref(text: str) -> str | None:
    paren = PAYMENT_REF_PAREN_RE.search(text)
    if paren:
        return paren.group(1).strip()
    word = PAYMENT_REF_WORD_RE.search(text)
    if word:
        return word.group(1).strip()
    return None


def _extract_operation_type(text: str) -> str | None:
    lowered = text.lower()
    if any(token in lowered for token in ("поступление денежных средств", "оплата", "платеж", "п/п")):
        return "payment"
    if any(token in lowered for token in ("возврат", "корректировка", "сторно")):
        return "adjustment"
    return None


def _is_balance_row(text: str) -> bool:
    return bool(BALANCE_RE.search(text))


def _is_operational_row(
    text: str,
    amount_norm: Decimal | None,
    doc_date_raw: str | None,
    operation_type_norm: str | None,
    payment_ref_raw: str | None,
    doc_number_raw: str | None,
    is_balance_row: bool,
) -> bool:
    if is_balance_row:
        return False
    if amount_norm is None:
        return False
    if doc_date_raw:
        return True
    if operation_type_norm:
        return True
    if payment_ref_raw:
        return True
    if doc_number_raw:
        return True
    lowered = text.lower()
    return any(token in lowered for token in ("оплата", "поступление", "платеж", "возврат"))


def _parse_date(value: str | None):
    if not value:
        return None
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%d-%m-%Y", "%d-%m-%y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _parse_amount(value: str | None):
    if not value:
        return None
    cleaned = value.replace(" ", "").replace("\u00A0", "").replace(",", ".")
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _extract_counterparty(raw_data: dict[str, object]) -> str | None:
    for key, value in raw_data.items():
        key_lower = str(key).lower()
        if "контрагент" in key_lower or "компан" in key_lower:
            text = str(value).strip()
            return text or None
    return None


def _is_date_fragment(text: str, start: int, end: int) -> bool:
    left = max(0, start - 3)
    right = min(len(text), end + 3)
    snippet = text[left:right]
    return bool(re.search(r"\d{2}[./-]\d{2}[./-]\d{2,4}", snippet))


def _amount_candidate_score(value: str) -> int:
    score = 0
    if "," in value:
        score += 3
    if "." in value:
        score += 2
    if " " in value or "\u00A0" in value:
        score += 2
    digits = sum(ch.isdigit() for ch in value)
    score += min(digits, 8)
    return score
