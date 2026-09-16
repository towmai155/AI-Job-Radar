"""Local text and PDF parsing with OCR fallback for knowledge ingestion."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np
import pypdf
import pypdfium2 as pdfium
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

SUPPORTED_EXTENSIONS = frozenset({".md", ".markdown", ".txt", ".pdf"})


class DocumentParseError(ValueError):
    """The uploaded file cannot be safely converted to knowledge text."""


@dataclass(frozen=True)
class ParsedFile:
    content: str
    file_name: str
    media_type: str
    page_count: int
    ocr_pages: tuple[int, ...]
    ocr_image_count: int

    @property
    def extraction_method(self) -> str:
        return "text+ocr" if self.ocr_pages or self.ocr_image_count else "text"


class DocumentParser:
    """Parse supported local files; initialize the OCR model only when needed."""

    def __init__(self, *, max_pdf_pages: int = 100) -> None:
        self._max_pdf_pages = max_pdf_pages
        self._ocr: RapidOCR | None = None
        self._ocr_lock = Lock()

    def parse(self, file_name: str, data: bytes, *, enable_ocr: bool = True) -> ParsedFile:
        safe_name = Path(file_name or "knowledge.txt").name
        extension = Path(safe_name).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise DocumentParseError(f"不支持 {extension or '无扩展名'} 文件，仅支持：{supported}")
        if not data:
            raise DocumentParseError("上传文件为空。")
        if extension == ".pdf":
            return self._parse_pdf(safe_name, data, enable_ocr=enable_ocr)
        content = self._decode_text(data)
        if len(content.strip()) < 10:
            raise DocumentParseError("文件中可提取的文字少于 10 个字符。")
        return ParsedFile(
            content=content,
            file_name=safe_name,
            media_type="text/markdown" if extension in {".md", ".markdown"} else "text/plain",
            page_count=1,
            ocr_pages=(),
            ocr_image_count=0,
        )

    def _parse_pdf(self, file_name: str, data: bytes, *, enable_ocr: bool) -> ParsedFile:
        try:
            reader = pypdf.PdfReader(io.BytesIO(data))
            renderer = pdfium.PdfDocument(data)
        except Exception as exc:
            raise DocumentParseError("PDF 文件损坏或无法读取。") from exc
        page_count = len(reader.pages)
        try:
            if page_count > self._max_pdf_pages:
                raise DocumentParseError(
                    f"PDF 共 {page_count} 页，超过 {self._max_pdf_pages} 页限制。"
                )
            pages: list[str] = []
            ocr_pages: list[int] = []
            ocr_image_count = 0
            for index, page in enumerate(reader.pages):
                page_number = index + 1
                direct_text = (page.extract_text() or "").strip()
                additions: list[str] = []
                if enable_ocr and len(_compact(direct_text)) < 40:
                    rendered = renderer[index].render(scale=2).to_pil()
                    ocr_text = self._ocr_pixels(np.asarray(rendered.convert("RGB")))
                    if ocr_text:
                        additions.append(ocr_text)
                        ocr_pages.append(page_number)
                elif enable_ocr:
                    for image in list(page.images)[:20]:
                        try:
                            ocr_text = self._ocr_image(image.data)
                        except Exception:
                            continue
                        if ocr_text and _compact(ocr_text) not in _compact(direct_text):
                            additions.append(ocr_text)
                            ocr_image_count += 1
                merged = _merge_text(direct_text, additions)
                if merged:
                    pages.append(f"[第 {page_number} 页]\n{merged}")
            content = "\n\n".join(pages).strip()
        finally:
            renderer.close()
        if len(content) < 10:
            hint = "，可以开启 OCR 后重试" if not enable_ocr else ""
            raise DocumentParseError(f"PDF 中没有提取到足够文字{hint}。")
        return ParsedFile(
            content=content,
            file_name=file_name,
            media_type="application/pdf",
            page_count=page_count,
            ocr_pages=tuple(ocr_pages),
            ocr_image_count=ocr_image_count,
        )

    def _ocr_image(self, image_bytes: bytes) -> str:
        try:
            with Image.open(io.BytesIO(image_bytes)) as image:
                pixels = np.asarray(image.convert("RGB"))
        except Exception:
            return ""
        return self._ocr_pixels(pixels)

    def _ocr_pixels(self, pixels: np.ndarray[Any, Any]) -> str:
        with self._ocr_lock:
            if self._ocr is None:
                self._ocr = RapidOCR()
            raw: Any = self._ocr(pixels)
        rows = raw[0] if isinstance(raw, tuple) else raw
        if not rows:
            return ""
        lines = [str(row[1]).strip() for row in rows if len(row) > 1 and str(row[1]).strip()]
        return "\n".join(lines)

    @staticmethod
    def _decode_text(data: bytes) -> str:
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                return data.decode(encoding).replace("\x00", "").strip()
            except UnicodeDecodeError:
                continue
        raise DocumentParseError("文本文件编码无法识别，请使用 UTF-8。")


def _merge_text(direct_text: str, additions: list[str]) -> str:
    merged = direct_text.strip()
    compact = _compact(merged)
    for addition in additions:
        unique_lines = [
            line.strip()
            for line in addition.splitlines()
            if line.strip() and _compact(line) not in compact
        ]
        if unique_lines:
            merged = "\n".join(filter(None, (merged, "\n".join(unique_lines))))
            compact = _compact(merged)
    return merged.strip()


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()
