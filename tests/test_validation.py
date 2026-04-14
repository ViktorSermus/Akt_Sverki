from datetime import date
from decimal import Decimal

from app.config import MatchingConfig
from app.models import MatchResult, NormalizedRow
from app.validation import build_validation_report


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


def test_validation_extracts_and_compares_closing_balances():
    left_rows = [
        NormalizedRow(
            source_file="left.pdf",
            row_id="l:1",
            doc_number_norm="1",
            doc_date_norm=date(2026, 3, 31),
            amount_norm=Decimal("100.00"),
            raw_text="Сальдо конечное 100,00",
        )
    ]
    right_rows = [
        NormalizedRow(
            source_file="right.pdf",
            row_id="r:1",
            doc_number_norm="1",
            doc_date_norm=date(2026, 3, 31),
            amount_norm=Decimal("100.40"),
            raw_text="Сальдо конечное 100,40",
        )
    ]
    report = build_validation_report(
        left_rows=left_rows,
        right_rows=right_rows,
        match_result=MatchResult(matches=[], review_queue=[], unmatched_left=["l:1"], unmatched_right=["r:1"]),
        config=_cfg(),
    )
    assert report.left_closing_balance == "100.00"
    assert report.right_closing_balance == "100.40"
    assert report.closing_balance_ok is True
