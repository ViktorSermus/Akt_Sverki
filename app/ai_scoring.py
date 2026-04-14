from __future__ import annotations

import json
from dataclasses import dataclass

import requests

from app.models import DeidentifiedRow, MatchCandidate


@dataclass(slots=True)
class AIScoringConfig:
    enabled: bool = True
    endpoint: str = "http://127.0.0.1:11434/api/generate"
    model: str = "qwen2.5:7b-instruct-q4_K_M"
    timeout_sec: int = 20


def rerank_review_candidates(
    review_candidates: list[MatchCandidate],
    left_deid: dict[str, DeidentifiedRow],
    right_deid: dict[str, DeidentifiedRow],
    ai_config: AIScoringConfig,
) -> list[MatchCandidate]:
    if not ai_config.enabled:
        return review_candidates

    rescored: list[MatchCandidate] = []
    for candidate in review_candidates:
        left = left_deid.get(candidate.left_row_id)
        right = right_deid.get(candidate.right_row_id)
        if not left or not right:
            rescored.append(candidate)
            continue
        ai_score, reason = _local_ai_score(left.ai_payload, right.ai_payload, ai_config)
        boosted = min(1.0, (candidate.confidence * 0.7) + (ai_score * 0.3))
        candidate.reasons.append(f"ai_score={ai_score:.2f} ({reason})")
        candidate.confidence = boosted
        rescored.append(candidate)
    return sorted(rescored, key=lambda item: item.confidence, reverse=True)


def _local_ai_score(left_payload: dict, right_payload: dict, config: AIScoringConfig) -> tuple[float, str]:
    prompt = (
        "You are a reconciliation assistant. "
        "Score from 0 to 1 how likely these records represent same document. "
        "Use doc number/date/amount and tokenized context only.\n"
        f"LEFT: {json.dumps(left_payload, ensure_ascii=False)}\n"
        f"RIGHT: {json.dumps(right_payload, ensure_ascii=False)}\n"
        "Return JSON: {\"score\": <float>, \"reason\": \"short reason\"}."
    )
    payload = {
        "model": config.model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0},
    }
    try:
        response = requests.post(config.endpoint, json=payload, timeout=config.timeout_sec)
        response.raise_for_status()
        response_text = response.json().get("response", "")
        parsed = json.loads(response_text)
        score = float(parsed.get("score", 0.0))
        reason = str(parsed.get("reason", "local model response"))
        return max(0.0, min(1.0, score)), reason
    except Exception:
        return 0.5, "fallback score (local model unavailable)"
