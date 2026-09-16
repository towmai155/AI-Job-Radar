"""Local knowledge file parsing and OCR routing tests."""

from __future__ import annotations

import pypdf
import pytest

from job_radar.rag.parsing import DocumentParseError, DocumentParser


def test_markdown_and_gb18030_text_are_decoded() -> None:
    parser = DocumentParser()

    markdown = parser.parse("RAG-notes.md", "# RAG\n混合检索与重排".encode())
    chinese_text = parser.parse("简历.txt", "Python 后端开发实习经历".encode("gb18030"))

    assert markdown.media_type == "text/markdown"
    assert "混合检索" in markdown.content
    assert chinese_text.media_type == "text/plain"
    assert "Python 后端" in chinese_text.content


def test_scanned_pdf_routes_blank_text_page_through_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    output = __import__("io").BytesIO()
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.write(output)
    parser = DocumentParser()
    monkeypatch.setattr(parser, "_ocr_pixels", lambda _: "Python FastAPI 扫描版简历")

    parsed = parser.parse("resume.pdf", output.getvalue(), enable_ocr=True)

    assert "扫描版简历" in parsed.content
    assert parsed.ocr_pages == (1,)
    assert parsed.extraction_method == "text+ocr"


def test_unsupported_file_type_is_rejected() -> None:
    with pytest.raises(DocumentParseError, match="仅支持"):
        DocumentParser().parse("resume.docx", b"not supported")
