from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.ai_scoring import AIScoringConfig, rerank_review_candidates
from app.config import MatchingConfig
from app.deidentification import TokenStore, deidentify_rows
from app.extraction import normalize_rows
from app.ingestion import ingest_file
from app.matching import run_matching
from app.models import MatchResult, NormalizedRow
from app.validation import ValidationReport, build_validation_report


@dataclass(slots=True)
class PipelineOutput:
    left_rows: list[NormalizedRow]
    right_rows: list[NormalizedRow]
    match_result: MatchResult
    validation: ValidationReport
    token_store: TokenStore


def run_reconciliation(
    left_file: Path,
    right_file: Path,
    config: MatchingConfig,
    ai_config: AIScoringConfig | None = None,
) -> PipelineOutput:
    left_parsed = ingest_file(left_file)
    right_parsed = ingest_file(right_file)

    left_rows = normalize_rows(left_parsed)
    right_rows = normalize_rows(right_parsed)
    left_operational = [row for row in left_rows if row.extra.get("is_operational_row")]
    right_operational = [row for row in right_rows if row.extra.get("is_operational_row")]

    left_deid, token_store = deidentify_rows(left_rows)
    right_deid, token_store = deidentify_rows(right_rows, token_store=token_store)

    match_result = run_matching(left_operational, right_operational, config)
    if ai_config:
        left_by_id = {row.row.row_id: row for row in left_deid}
        right_by_id = {row.row.row_id: row for row in right_deid}
        match_result.review_queue = rerank_review_candidates(match_result.review_queue, left_by_id, right_by_id, ai_config)

    validation = build_validation_report(left_rows, right_rows, match_result, config)
    return PipelineOutput(
        left_rows=left_rows,
        right_rows=right_rows,
        match_result=match_result,
        validation=validation,
        token_store=token_store,
    )
