from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from app.ai_scoring import AIScoringConfig
from app.config import load_matching_config
from app.export import build_export_frames, export_excel
from app.pipeline import run_reconciliation


def render_app() -> None:
    st.set_page_config(page_title="Акты сверки AI", layout="wide")
    st.title("Локальная сверка актов")
    st.caption("Strict Local by default. Обезличивание перед AI-слоем включено в pipeline.")

    left_file = st.file_uploader("Файл компании A", type=["pdf", "xls", "xlsx", "doc", "docx", "jpg", "jpeg", "png"])
    right_file = st.file_uploader("Файл компании B", type=["pdf", "xls", "xlsx", "doc", "docx", "jpg", "jpeg", "png"])
    use_ai = st.toggle("Использовать локальный AI scoring (localhost)", value=True)

    if not left_file or not right_file:
        st.info("Загрузите оба файла для запуска сверки.")
        return

    if st.button("Сравнить", type="primary"):
        with TemporaryDirectory() as tmp:
            left_path = Path(tmp) / left_file.name
            right_path = Path(tmp) / right_file.name
            left_path.write_bytes(left_file.getvalue())
            right_path.write_bytes(right_file.getvalue())

            config = load_matching_config(Path("config/mvp_metrics.yaml"))
            ai_config = AIScoringConfig(enabled=use_ai) if use_ai else None
            output = run_reconciliation(left_path, right_path, config, ai_config=ai_config)

        st.success("Сверка завершена.")
        st.metric("Совпало", len(output.match_result.matches))
        st.metric("Требует проверки", len(output.match_result.review_queue))
        st.metric("Не совпало", len(output.match_result.unmatched_left) + len(output.match_result.unmatched_right))
        st.markdown("### Итог по акту")
        st.write(
            {
                "left_opening_balance": output.validation.left_opening_balance,
                "right_opening_balance": output.validation.right_opening_balance,
                "left_closing_balance": output.validation.left_closing_balance,
                "right_closing_balance": output.validation.right_closing_balance,
                "closing_balance_delta": output.validation.closing_balance_delta,
                "closing_balance_ok": output.validation.closing_balance_ok,
            }
        )

        if output.validation.quality_warnings:
            for warning in output.validation.quality_warnings:
                st.warning(warning)

        frames = build_export_frames(output.match_result, output.left_rows, output.right_rows)
        tab_matched, tab_review, tab_unmatched, tab_disagreements = st.tabs(["Совпало", "Требует проверки", "Не совпало", "Протокол разногласий"])
        with tab_matched:
            st.write(
                [
                    {
                        "left_row_id": c.left_row_id,
                        "right_row_id": c.right_row_id,
                        "confidence": round(c.confidence, 4),
                        "match_type": c.match_type,
                    }
                    for c in output.match_result.matches
                ]
            )
        with tab_review:
            for idx, candidate in enumerate(output.match_result.review_queue):
                st.markdown(f"**Пара {idx + 1}: {candidate.left_row_id} ↔ {candidate.right_row_id}**")
                st.write({"confidence": round(candidate.confidence, 4), "reasons": candidate.reasons, "diff": candidate.diff})
                col1, col2 = st.columns(2)
                with col1:
                    st.button("Подтвердить", key=f"approve_{idx}")
                with col2:
                    st.button("Отклонить", key=f"reject_{idx}")
                st.divider()
        with tab_unmatched:
            st.write({"unmatched_left": output.match_result.unmatched_left, "unmatched_right": output.match_result.unmatched_right})
        with tab_disagreements:
            st.dataframe(frames["protocol_disagreements"], use_container_width=True)

        st.download_button(
            label="Скачать отчет XLSX",
            data=export_excel(frames),
            file_name="reconciliation_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        st.download_button(
            label="Скачать review_queue CSV",
            data=frames["review_queue"].to_csv(index=False).encode("utf-8-sig"),
            file_name="review_queue.csv",
            mime="text/csv",
        )
