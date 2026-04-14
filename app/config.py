from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(slots=True)
class MatchingConfig:
    precision_min: float
    recall_min: float
    manual_review_share_max: float
    exact_match_confidence: float
    auto_match_min_confidence: float
    review_min_confidence: float
    amount_abs_tolerance: float
    date_day_tolerance: int
    missing_core_field_rate_max: float
    parsing_error_rate_max: float


def load_matching_config(config_path: Path) -> MatchingConfig:
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return MatchingConfig(
        precision_min=data["quality_targets"]["precision_min"],
        recall_min=data["quality_targets"]["recall_min"],
        manual_review_share_max=data["quality_targets"]["manual_review_share_max"],
        exact_match_confidence=data["matching_thresholds"]["exact_match_confidence"],
        auto_match_min_confidence=data["matching_thresholds"]["auto_match_min_confidence"],
        review_min_confidence=data["matching_thresholds"]["review_min_confidence"],
        amount_abs_tolerance=data["tolerances"]["amount_abs_tolerance"],
        date_day_tolerance=data["tolerances"]["date_day_tolerance"],
        missing_core_field_rate_max=data["validation_rules"]["missing_core_field_rate_max"],
        parsing_error_rate_max=data["validation_rules"]["parsing_error_rate_max"],
    )
