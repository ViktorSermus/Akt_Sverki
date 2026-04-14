from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import pandas as pd
import pdfplumber
from docx import Document
from PIL import Image
import pytesseract

from app.models import ParsedRow

PDF_OCR_DPI = 250
PDF_MIN_CHARS_PER_PAGE = 120
PDF_MIN_LINES_PER_PAGE = 2


def ingest_file(file_path: Path) -> list[ParsedRow]:
    suffix = file_path.suffix.lower()
    if suffix in {".xls", ".xlsx"}:
        return _ingest_excel(file_path)
    if suffix == ".pdf":
        return _ingest_pdf(file_path)
    if suffix in {".doc", ".docx"}:
        return _ingest_docx(file_path)
    if suffix in {".jpg", ".jpeg", ".png"}:
        return _ingest_image(file_path)
    raise ValueError(f"Unsupported format: {suffix}")


def _row_from_dict(source_file: str, row_idx: int, payload: dict[str, Any]) -> ParsedRow:
    text_parts = [str(value).strip() for value in payload.values() if str(value).strip()]
    return ParsedRow(
        source_file=source_file,
        row_id=f"{source_file}:{row_idx}",
        raw_data=payload,
        raw_text=" | ".join(text_parts),
    )


def _ingest_excel(file_path: Path) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    sheets = pd.read_excel(file_path, sheet_name=None)
    for sheet_name, frame in sheets.items():
        frame = frame.fillna("")
        for idx, row in frame.iterrows():
            payload = {f"{sheet_name}:{column}": row[column] for column in frame.columns}
            rows.append(_row_from_dict(file_path.name, int(idx), payload))
    return rows


def _ingest_pdf(file_path: Path) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    text_line_count = 0
    text_char_count = 0
    page_count = 0
    table_row_count = 0
    with pdfplumber.open(file_path) as pdf:
        row_idx = 0
        page_count = len(pdf.pages)
        for page in pdf.pages:
            tables = page.extract_tables() or []
            for table in tables:
                for raw_row in table:
                    payload = {f"col_{i}": value or "" for i, value in enumerate(raw_row)}
                    rows.append(_row_from_dict(file_path.name, row_idx, payload))
                    row_idx += 1
                    table_row_count += 1
            page_text = page.extract_text() or ""
            for line in page_text.splitlines():
                if line.strip():
                    rows.append(_row_from_dict(file_path.name, row_idx, {"line": line.strip()}))
                    row_idx += 1
                    text_line_count += 1
                    text_char_count += len(line.strip())

    if _should_use_pdf_ocr(
        page_count=page_count,
        text_line_count=text_line_count,
        text_char_count=text_char_count,
        table_row_count=table_row_count,
    ):
        rows = _extend_pdf_rows_with_ocr(file_path, rows, start_idx=len(rows))
    return _dedupe_pdf_rows(rows)


def _ingest_docx(file_path: Path) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    document = Document(file_path)
    row_idx = 0
    for table in document.tables:
        for row in table.rows:
            payload = {f"col_{i}": cell.text.strip() for i, cell in enumerate(row.cells)}
            rows.append(_row_from_dict(file_path.name, row_idx, payload))
            row_idx += 1
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            rows.append(_row_from_dict(file_path.name, row_idx, {"line": text}))
            row_idx += 1
    return rows


def _ingest_image(file_path: Path) -> list[ParsedRow]:
    image = Image.open(file_path)
    text = pytesseract.image_to_string(image, lang="rus+eng")
    rows: list[ParsedRow] = []
    for idx, line in enumerate(text.splitlines()):
        if line.strip():
            rows.append(_row_from_dict(file_path.name, idx, {"ocr_line": line.strip()}))
    return rows


def _should_use_pdf_ocr(
    page_count: int,
    text_line_count: int,
    text_char_count: int,
    table_row_count: int,
) -> bool:
    if page_count <= 0:
        return False
    min_lines = page_count * PDF_MIN_LINES_PER_PAGE
    min_chars = page_count * PDF_MIN_CHARS_PER_PAGE
    if text_line_count < min_lines:
        return True
    if text_char_count < min_chars and table_row_count == 0:
        return True
    return False


def _extend_pdf_rows_with_ocr(file_path: Path, rows: list[ParsedRow], start_idx: int) -> list[ParsedRow]:
    ocr_rows: list[ParsedRow] = []
    row_idx = start_idx
    try:
        with pdfplumber.open(file_path) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                page_image = page.to_image(resolution=PDF_OCR_DPI).original
                text = pytesseract.image_to_string(page_image, lang="rus+eng")
                for line in text.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    payload = {"ocr_page": page_num, "ocr_line": line}
                    ocr_rows.append(_row_from_dict(file_path.name, row_idx, payload))
                    row_idx += 1
    except Exception:
        # OCR is best-effort fallback: keep baseline parser output if unavailable.
        return rows
    if not ocr_rows:
        return rows
    return rows + ocr_rows


def _dedupe_pdf_rows(rows: list[ParsedRow]) -> list[ParsedRow]:
    seen: set[str] = set()
    deduped: list[ParsedRow] = []
    for row in rows:
        key = re.sub(r"[^0-9A-Za-zА-Яа-яЁё]+", "", (row.raw_text or "").lower())
        if not key:
            continue
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped
