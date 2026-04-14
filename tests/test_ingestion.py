from app.ingestion import _dedupe_pdf_rows, _should_use_pdf_ocr
from app.models import ParsedRow


def test_pdf_ocr_enabled_when_too_few_lines():
    assert _should_use_pdf_ocr(page_count=2, text_line_count=1, text_char_count=500, table_row_count=3)


def test_pdf_ocr_enabled_when_too_few_chars_without_tables():
    assert _should_use_pdf_ocr(page_count=2, text_line_count=8, text_char_count=100, table_row_count=0)


def test_pdf_ocr_disabled_when_text_quality_is_good():
    assert not _should_use_pdf_ocr(page_count=2, text_line_count=10, text_char_count=500, table_row_count=1)


def test_dedupe_pdf_rows_by_raw_text():
    rows = [
        ParsedRow(source_file="a.pdf", row_id="a:1", raw_data={"line": "Оплата 100,00"}, raw_text="Оплата 100,00"),
        ParsedRow(source_file="a.pdf", row_id="a:2", raw_data={"line": "Оплата 100,00"}, raw_text="  Оплата   100,00 "),
        ParsedRow(source_file="a.pdf", row_id="a:3", raw_data={"line": "Оплата 200,00"}, raw_text="Оплата 200,00"),
    ]
    deduped = _dedupe_pdf_rows(rows)
    assert len(deduped) == 2
