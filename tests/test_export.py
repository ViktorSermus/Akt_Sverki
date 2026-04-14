from datetime import date
from decimal import Decimal

from app.export import build_export_frames
from app.models import MatchCandidate, MatchResult, NormalizedRow


def test_export_includes_protocol_disagreements_sheet():
    left = [
        NormalizedRow(
            source_file="a.pdf",
            row_id="a:1",
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    right = [
        NormalizedRow(
            source_file="b.pdf",
            row_id="b:1",
            doc_date_raw="26.03.2026",
            doc_date_norm=date(2026, 3, 26),
            amount_raw="67 086,00",
            amount_norm=Decimal("67086.00"),
        )
    ]
    review = [
        MatchCandidate(
            left_row_id="a:1",
            right_row_id="b:1",
            match_type="fuzzy",
            confidence=0.64,
            reasons=["doc number missing in both rows; applying relaxed date/amount scoring"],
            diff={
                "doc_number_left": None,
                "doc_number_right": None,
                "doc_date_left": "26.03.2026",
                "doc_date_right": "26.03.2026",
                "amount_left": "67 086,00",
                "amount_right": "67 086,00",
            },
        )
    ]
    result = MatchResult(matches=[], review_queue=review, unmatched_left=[], unmatched_right=[])
    frames = build_export_frames(result, left, right)
    assert "protocol_disagreements" in frames
    row = frames["protocol_disagreements"].iloc[0].to_dict()
    assert row["reason_code"] == "MISSING_DOC_NUMBER_BOTH"
