from __future__ import annotations

import re
from dataclasses import dataclass, field
from hashlib import sha1

from app.models import DeidentifiedRow, NormalizedRow


INN_RE = re.compile(r"\b\d{10}(?:\d{2})?\b")
KPP_RE = re.compile(r"\b\d{9}\b")
CONTRACT_RE = re.compile(r"(?:договор[а-я]*\s*№?\s*)([A-Za-zА-Яа-я0-9\-/]+)", re.IGNORECASE)
FIO_RE = re.compile(r"\b[А-ЯЁ][а-яё]+(?:\s+[А-ЯЁ][а-яё]+){1,2}\b")
ADDRESS_RE = re.compile(r"\b(?:г\.|город|ул\.|улица|проспект|пр-т|дом|д\.)[^|,\n]*", re.IGNORECASE)


@dataclass(slots=True)
class TokenStore:
    mapping: dict[str, str] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

    def token(self, prefix: str, original: str) -> str:
        key = f"{prefix}:{original}"
        if key in self.mapping:
            return self.mapping[key]
        next_num = self.counters.get(prefix, 0) + 1
        self.counters[prefix] = next_num
        value = f"{prefix}_{next_num}"
        self.mapping[key] = value
        return value


def deidentify_rows(rows: list[NormalizedRow], token_store: TokenStore | None = None) -> tuple[list[DeidentifiedRow], TokenStore]:
    token_store = token_store or TokenStore()
    deidentified: list[DeidentifiedRow] = []
    for row in rows:
        text = row.raw_text or ""
        tokenized = {
            "inn": _tokenize_by_regex(text, INN_RE, "INN", token_store),
            "kpp": _tokenize_by_regex(text, KPP_RE, "KPP", token_store),
            "contract": _tokenize_contract(text, token_store),
            "fio": _tokenize_by_regex(text, FIO_RE, "PERSON", token_store),
            "address": _tokenize_by_regex(text, ADDRESS_RE, "ADDRESS", token_store),
            "payment_purpose": token_store.token("PAYMENT_PURPOSE", _safe_text_hash(text)),
        }
        payload = {
            "row_id": row.row_id,
            "doc_number_norm": row.doc_number_norm,
            "payment_ref_norm": row.payment_ref_norm,
            "operation_type_norm": row.operation_type_norm,
            "doc_date_norm": row.doc_date_norm.isoformat() if row.doc_date_norm else None,
            "amount_norm": str(row.amount_norm) if row.amount_norm is not None else None,
            "currency": row.currency,
            "tokens": tokenized,
        }
        deidentified.append(DeidentifiedRow(row=row, ai_payload=payload, tokenized_fields=tokenized))
    return deidentified, token_store


def _tokenize_contract(text: str, token_store: TokenStore) -> str | None:
    match = CONTRACT_RE.search(text)
    if not match:
        return None
    return token_store.token("CONTRACT", match.group(1))


def _tokenize_by_regex(text: str, pattern: re.Pattern[str], prefix: str, token_store: TokenStore) -> str | None:
    match = pattern.search(text)
    if not match:
        return None
    return token_store.token(prefix, match.group(0))


def _safe_text_hash(text: str) -> str:
    return sha1(text.encode("utf-8")).hexdigest()[:10]
