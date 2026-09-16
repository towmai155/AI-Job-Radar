"""Structured cleaning, heading-aware chunking, and content hashing."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass

WHITESPACE = re.compile(r"[ \t]+")
FRONTMATTER_BOUNDARY = re.compile(r"^---\s*$")
PAGE_MARKER = re.compile(r"^\[\s*(?:page|第)?\s*(\d+)\s*(?:页)?\s*\]$", re.IGNORECASE)
MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
NUMBERED_HEADING = re.compile(
    r"^(?:(第[一二三四五六七八九十百千0-9]+[章节部分])|([一二三四五六七八九十]+、)|"
    r"(\d+(?:\.\d+){0,3}[、.)]))\s*(.+)$"
)
SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？!?；;。.])\s*")


@dataclass(frozen=True)
class TextChunk:
    """A searchable chunk plus extraction metadata derived from its structure."""

    content: str
    section_title: str | None = None
    section_path: tuple[str, ...] = ()
    page_number: int | None = None

    def metadata(self) -> dict[str, object]:
        metadata: dict[str, object] = {}
        if self.section_title:
            metadata["section_title"] = self.section_title
        if self.section_path:
            metadata["section_path"] = list(self.section_path)
        if self.page_number is not None:
            metadata["page_number"] = self.page_number
        return metadata


@dataclass(frozen=True)
class _Section:
    path: tuple[str, ...]
    page_number: int | None
    blocks: tuple[str, ...]


def clean_text(text: str) -> str:
    """Normalize text for hashing and display without losing meaningful lines."""
    return "\n".join(_clean_lines(text, preserve_paragraphs=False)).strip()


def text_hash(text: str) -> str:
    return hashlib.sha256(clean_text(text).encode("utf-8")).hexdigest()


def chunk_text(text: str, *, max_chars: int = 800, overlap: int = 100) -> list[str]:
    """Backward-compatible content-only view of :func:`chunk_document`."""
    return [chunk.content for chunk in chunk_document(text, max_chars=max_chars, overlap=overlap)]


def chunk_document(text: str, *, max_chars: int = 800, overlap: int = 100) -> list[TextChunk]:
    """Clean and split a document at headings, paragraphs, and list boundaries.

    Markdown headings and common Chinese/numbered section headings are retained as a
    section path. PDF page markers emitted by ``DocumentParser`` are converted into
    chunk metadata instead of becoming noise in the searchable text.
    """
    _validate_chunk_options(max_chars, overlap)
    sections = _sections(_clean_lines(text, preserve_paragraphs=True))
    chunks: list[TextChunk] = []
    for section in sections:
        if not section.blocks:
            continue
        title = " › ".join(section.path) or None
        for content in _pack_blocks(section.blocks, max_chars=max_chars, overlap=overlap):
            if content:
                chunks.append(
                    TextChunk(
                        content=content,
                        section_title=title,
                        section_path=section.path,
                        page_number=section.page_number,
                    )
                )
    return _deduplicate_chunks(chunks)


def _validate_chunk_options(max_chars: int, overlap: int) -> None:
    if max_chars < 100:
        raise ValueError("max_chars must be at least 100")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must be non-negative and smaller than max_chars")


def _clean_lines(text: str, *, preserve_paragraphs: bool) -> list[str]:
    raw_lines = text.replace("\ufeff", "").replace("\r", "").split("\n")
    raw_lines = _strip_frontmatter(raw_lines)
    lines: list[str] = []
    previous = ""
    for raw_line in raw_lines:
        line = WHITESPACE.sub(" ", raw_line).strip()
        if not line:
            if preserve_paragraphs and lines and lines[-1] != "":
                lines.append("")
            continue
        # Consecutive duplicated text is a frequent PDF extraction artefact.
        if line == previous:
            continue
        lines.append(line)
        previous = line
    while lines and lines[-1] == "":
        lines.pop()
    if not preserve_paragraphs:
        return [line for line in lines if line]
    return lines


def _strip_frontmatter(lines: list[str]) -> list[str]:
    if not lines or not FRONTMATTER_BOUNDARY.match(lines[0].strip()):
        return lines
    for index, line in enumerate(lines[1:80], start=1):
        if FRONTMATTER_BOUNDARY.match(line.strip()):
            return lines[index + 1 :]
    return lines


def _sections(lines: list[str]) -> list[_Section]:
    sections: list[_Section] = []
    heading_stack: list[tuple[int, str]] = []
    current_blocks: list[str] = []
    current_page: int | None = None

    def flush() -> None:
        nonlocal current_blocks
        blocks = tuple(_paragraph_blocks(current_blocks))
        if blocks:
            sections.append(
                _Section(tuple(title for _, title in heading_stack), current_page, blocks)
            )
        current_blocks = []

    for line in lines:
        page_match = PAGE_MARKER.match(line)
        if page_match:
            flush()
            current_page = int(page_match.group(1))
            continue
        heading = _heading(line)
        if heading:
            flush()
            level, title = heading
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            continue
        current_blocks.append(line)
    flush()
    return sections


def _heading(line: str) -> tuple[int, str] | None:
    markdown = MARKDOWN_HEADING.match(line)
    if markdown:
        return len(markdown.group(1)), markdown.group(2).strip()
    numbered = NUMBERED_HEADING.match(line)
    if numbered:
        marker = next(item for item in numbered.groups()[:3] if item is not None)
        title = numbered.group(4).strip()
        # A short numbered line is very likely a list item, not a document section.
        if marker.endswith(("、", ".", ")")) and len(title) > 120:
            return None
        return 1 + marker.count("."), f"{marker} {title}".strip()
    return None


def _paragraph_blocks(lines: Iterable[str]) -> list[str]:
    blocks: list[str] = []
    current: list[str] = []
    for line in lines:
        if not line:
            if current:
                blocks.append("\n".join(current))
                current = []
            continue
        if _is_list_item(line):
            if current and not _is_list_item(current[-1]):
                blocks.append("\n".join(current))
                current = []
            current.append(line)
        else:
            if current and _is_list_item(current[-1]):
                blocks.append("\n".join(current))
                current = []
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return blocks


def _is_list_item(line: str) -> bool:
    return bool(re.match(r"^(?:[-*+]\s+|\d+[.)、]\s+)", line))


def _pack_blocks(blocks: tuple[str, ...], *, max_chars: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current = ""
    for block in blocks:
        for piece in _split_oversized(block, max_chars):
            candidate = f"{current}\n\n{piece}".strip() if current else piece
            if current and len(candidate) > max_chars:
                chunks.append(current)
                prefix = current[-overlap:].strip() if overlap else ""
                current = f"{prefix}\n\n{piece}".strip() if prefix else piece
            else:
                current = candidate
    if current:
        chunks.append(current)
    return chunks


def _split_oversized(value: str, max_chars: int) -> list[str]:
    if len(value) <= max_chars:
        return [value]
    sentences = [item.strip() for item in SENTENCE_BOUNDARY.split(value) if item.strip()]
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(sentence[index : index + max_chars] for index in range(0, len(sentence), max_chars))
            continue
        candidate = f"{current} {sentence}".strip() if current else sentence
        if current and len(candidate) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def _deduplicate_chunks(chunks: list[TextChunk]) -> list[TextChunk]:
    """Drop exact and near-identical chunks while preserving stable first position."""
    unique: list[TextChunk] = []
    fingerprints: list[set[str]] = []
    for chunk in chunks:
        normalized = re.sub(r"\s+", "", chunk.content).lower()
        fingerprint = _shingles(normalized)
        if not normalized or any(
            _is_near_duplicate(normalized, fingerprint, saved.content, saved_fingerprint)
            for saved, saved_fingerprint in zip(unique, fingerprints, strict=True)
        ):
            continue
        unique.append(chunk)
        fingerprints.append(fingerprint)
    return unique


def _shingles(value: str) -> set[str]:
    if len(value) < 5:
        return {value}
    return {value[index : index + 5] for index in range(len(value) - 4)}


def _is_near_duplicate(
    candidate: str,
    candidate_fingerprint: set[str],
    existing: str,
    existing_fingerprint: set[str],
) -> bool:
    normalized_existing = re.sub(r"\s+", "", existing).lower()
    shorter, longer = sorted((len(candidate), len(normalized_existing)))
    if shorter / max(longer, 1) < 0.85:
        return False
    union = candidate_fingerprint | existing_fingerprint
    similarity = len(candidate_fingerprint & existing_fingerprint) / len(union) if union else 1.0
    return similarity >= 0.92
