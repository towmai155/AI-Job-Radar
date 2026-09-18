"""Ephemeral, local OCR for a small user-visible job-page field crop."""

from __future__ import annotations

import base64
import binascii
import io
import re
from threading import Lock
from typing import Any, Literal

import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

OcrField = Literal["salary", "company"]
_MAX_IMAGE_BYTES = 900_000
_MAX_IMAGE_PIXELS = 1_500_000
_PRIVATE_USE = re.compile(r"[\uE000-\uF8FF\u25A1\u200B-\u200D\uFEFF]")
_SALARY = re.compile(
    r"(?:\d+(?:\.\d+)?\s*[-~—至]\s*\d+(?:\.\d+)?\s*[kKwW]"
    r"(?:\s*(?:/|·)?\s*\d+(?:\.\d+)?\s*(?:薪|个月))?"
    r"|\d+(?:\.\d+)?\s*[-~—至]\s*\d+(?:\.\d+)?\s*元\s*/\s*(?:天|月)"
    r"|面议)",
    re.IGNORECASE,
)


class FieldOcrError(ValueError):
    """The supplied field crop is unsafe or does not contain a valid value."""


class JobFieldOcr:
    """Run RapidOCR locally without retaining a screenshot or OCR output."""

    def __init__(self) -> None:
        self._ocr: RapidOCR | None = None
        self._lock = Lock()

    def extract(self, *, field: OcrField, image_base64: str) -> str:
        image = self._decode_image(image_base64)
        with self._lock:
            if self._ocr is None:
                self._ocr = RapidOCR()
            raw: Any = self._ocr(np.asarray(image.convert("RGB")))
        rows = raw[0] if isinstance(raw, tuple) else raw
        text = " ".join(
            str(row[1]).strip()
            for row in (rows or [])
            if _confident_text_row(row)
        )
        return validate_ocr_field(field, text)

    @staticmethod
    def _decode_image(image_base64: str) -> Image.Image:
        raw_value = image_base64.split(",", 1)[-1]
        try:
            data = base64.b64decode(raw_value, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise FieldOcrError("OCR 图片编码无效。") from exc
        if not data or len(data) > _MAX_IMAGE_BYTES:
            raise FieldOcrError("OCR 图片大小无效。")
        try:
            with Image.open(io.BytesIO(data)) as opened:
                width, height = opened.size
                if width < 20 or height < 12 or width * height > _MAX_IMAGE_PIXELS:
                    raise FieldOcrError("OCR 裁剪区域尺寸无效。")
                return opened.copy()
        except FieldOcrError:
            raise
        except Exception as exc:
            raise FieldOcrError("OCR 图片无法读取。") from exc


def validate_ocr_field(field: OcrField, text: str) -> str:
    """Accept only a narrow, user-facing salary or company value."""
    cleaned = re.sub(r"\s+", " ", _PRIVATE_USE.sub("", text or "")).strip()
    if field == "salary":
        match = _SALARY.search(cleaned)
        if not match:
            raise FieldOcrError("未识别到有效薪资。")
        return match.group(0).replace(" ", "")
    if field == "company":
        candidate = cleaned.split("·", 1)[0].strip(" -|：:")
        invalid = {"", "公司", "BOSS直聘", "kanzhun"}
        if candidate in invalid or not 2 <= len(candidate) <= 80:
            raise FieldOcrError("未识别到有效公司名。")
        if not re.fullmatch(r"[\w\u4e00-\u9fff&（）()·.\- ]+", candidate):
            raise FieldOcrError("公司名包含无效字符。")
        return candidate
    raise FieldOcrError("不支持的 OCR 字段。")


def _confident_text_row(row: Any) -> bool:
    if len(row) <= 1 or not str(row[1]).strip():
        return False
    if len(row) <= 2:
        return True
    try:
        return float(row[2]) >= 0.55
    except (TypeError, ValueError):
        return False
