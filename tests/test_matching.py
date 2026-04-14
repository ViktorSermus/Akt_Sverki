from datetime import date
from decimal import Decimal

from app.config import MatchingConfig
from app.matching import run_matching
from app.models import NormalizedRow


def _cfg() -> MatchingConfig:
    return MatchingConfig(
        precision_min=0.95,
        recall_min=0.85,
        manual_review_share_max=0.30,
        exact_match_confidence=1.0,
        auto_match_min_confidence=0.92,
        review_min_confidence=0.60,
        amount_abs_tolerance=1.0,
        date_day_tolerance=3,
        missing_core_field_rate_max=0.05,
        parsing_error_rate_max=0.03,
    )


def test_exact_match():
    left = [
        NormalizedRow(
            source_file="a.xlsx",
            row_id="a:1",
            doc_number_raw="123",
            doc_number_norm="123",
            doc_date_raw="01.01.2026",
            doc_date_norm=date(2026, 1, 1),
            amount_raw="1000,00",
            amount_norm=Decimal("1000.00"),
        )
    ]
    right = [
        NormalizedRow(
            source_file="b.xlsx",
            row_id="b:1",
            doc_number_raw="123",
            doc_number_norm="123",
            doc_date_raw="01.01.2026",
            doc_date_norm=date(2026, 1, 1),
            amount_raw="1000.00",
            amount_norm=Decimal("1000.00"),
        )
    ]
    result = run_matching(left, right, _cfg())
    assert len(result.matches) == 1
    assert not result.review_queue


def test_fuzzy_goes_to_review():
    left = [
        NormalizedRow(
            source_file="a.xlsx",
            row_id="a:2",
            doc_number_raw="AB-123",
            doc_number_norm="AB123",
            doc_date_raw="01.01.2026",
            doc_date_norm=date(2026, 1, 1),
            amount_raw="500,00",
            amount_norm=Decimal("500.00"),
        )
    ]
    right = [
        NormalizedRow(
            source_file="b.xlsx",
            row_id="b:2",
            doc_number_raw="AB124",
            doc_number_norm="AB124",
            doc_date_raw="02.01.2026",
            doc_date_norm=date(2026, 1, 2),
            amount_raw="500,20",
            amount_norm=Decimal("500.20"),
        )
    ]
    result = run_matching(left, right, _cfg())
    assert len(result.matches) == 0
    assert len(result.review_queue) == 1


def test_missing_doc_numbers_but_same_date_amount_auto_matches():
    left = [
        NormalizedRow(
            source_file="a.pdf",
            row_id="a:3",
            doc_number_raw=None,
            doc_number_norm=None,
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    right = [
        NormalizedRow(
            source_file="b.pdf",
            row_id="b:3",
            doc_number_raw=None,
            doc_number_norm=None,
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    result = run_matching(left, right, _cfg())
    assert len(result.matches) == 1
    assert len(result.review_queue) == 0
    assert "auto by amount+date (doc number missing in both rows)" in result.matches[0].reasons


def test_unique_amount_date_match_with_different_doc_numbers():
    left = [
        NormalizedRow(
            source_file="a.pdf",
            row_id="a:4",
            doc_number_raw="000000580",
            doc_number_norm="000000580",
            operation_type_norm="payment",
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    right = [
        NormalizedRow(
            source_file="b.pdf",
            row_id="b:4",
            doc_number_raw="54",
            doc_number_norm="54",
            operation_type_norm="payment",
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    result = run_matching(left, right, _cfg())
    assert len(result.matches) == 1
    assert result.matches[0].match_type == "amount_date"
    assert "auto by unique amount+date" in result.matches[0].reasons


def test_unique_amount_date_match_respects_operation_type():
    left = [
        NormalizedRow(
            source_file="a.pdf",
            row_id="a:5",
            operation_type_norm="payment",
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="100,00",
            amount_norm=Decimal("100.00"),
        )
    ]
    right = [
        NormalizedRow(
            source_file="b.pdf",
            row_id="b:5",
            operation_type_norm="adjustment",
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="100,00",
            amount_norm=Decimal("100.00"),
        )
    ]
    result = run_matching(left, right, _cfg())
    assert len(result.matches) == 0


def test_aggregate_match_two_to_one():
    left = [
        NormalizedRow(
            source_file="a.pdf",
            row_id="a:6",
            operation_type_norm="payment",
            doc_date_raw="27.03.2026",
            doc_date_norm=date(2026, 3, 27),
            amount_raw="6 000,00",
            amount_norm=Decimal("6000.00"),
        ),
        NormalizedRow(
            source_file="a.pdf",
            row_id="a:7",
            operation_type_norm="payment",
            doc_date_raw="27.03.2026",
            doc_date_norm=date(2026, 3, 27),
            amount_raw="61 086,00",
            amount_norm=Decimal("61086.00"),
        ),
    ]
    right = [
        NormalizedRow(
            source_file="b.pdf",
            row_id="b:6",
            operation_type_norm="payment",
            doc_date_raw="31.03.2026",
            doc_date_norm=date(2026, 3, 31),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    result = run_matching(left, right, _cfg())
    assert len(result.matches) == 1
    assert result.matches[0].match_type == "aggregate"
    assert "auto by aggregate amount (2:1)" in result.matches[0].reasons
    assert set(result.matches[0].diff["related_left_row_ids"]) == {"a:6", "a:7"}
