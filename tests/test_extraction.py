from decimal import Decimal

from app.extraction import _extract_amount, _extract_operation_type, _extract_payment_ref, _is_balance_row, _is_operational_row


def test_extract_amount_ignores_date_fragments():
    text = 'Операция "Оплата" 67 086,00 тг. от 31.03.2026'
    assert _extract_amount(text) == "67 086,00"


def test_extract_payment_ref_from_parentheses():
    text = "Оплата (54 от 26.03.2026) 67 086,00"
    assert _extract_payment_ref(text) == "54"


def test_extract_operation_type_payment():
    text = "Поступление денежных средств 000000580 (26.03.2026)"
    assert _extract_operation_type(text) == "payment"


def test_balance_row_not_operational():
    text = "Сальдо конечное 67 086,00"
    assert _is_balance_row(text)
    assert not _is_operational_row(
        text=text,
        amount_norm=Decimal("67086.00"),
        doc_date_raw=None,
        operation_type_norm=None,
        payment_ref_raw=None,
        doc_number_raw=None,
        is_balance_row=True,
    )


def test_operation_row_detected():
    text = "Оплата (54 от 26.03.2026) 67 086,00"
    assert _is_operational_row(
        text=text,
        amount_norm=Decimal("67086.00"),
        doc_date_raw="26.03.2026",
        operation_type_norm="payment",
        payment_ref_raw="54",
        doc_number_raw=None,
        is_balance_row=False,
    )
