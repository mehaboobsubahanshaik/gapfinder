"""Document ingestion: text extraction, heading detection, chunking and citation metadata.

Every chunk stored in ChromaDB carries: filename, doc_type, page, chapter, section, chunk_index,
document_id, user_id, subject. That metadata is what makes "Notes.pdf, Chapter 3 > Section 2,
Page 14" citations possible later. No LLM is involved in ingestion.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from .config import settings
from .embeddings import get_embedder
from . import vector_store

log = logging.getLogger("gapfinder.ingestion")

DOC_TYPES = {"syllabus", "notes", "past_paper"}
DOC_TYPE_LABELS = {"syllabus": "Syllabus", "notes": "Study Material", "past_paper": "Past Papers"}

_CHAPTER_RE = re.compile(r"^(chapter|unit|module|part)\s+(\d+|[IVXLC]+)\b[\s:.\-–]*(.*)$", re.I)
_SECTION_WORD_RE = re.compile(r"^(section|topic|lesson)\s+(\d+(?:\.\d+)*)\b[\s:.\-–]*(.*)$", re.I)
_DOTTED_RE = re.compile(r"^(\d+(?:\.\d+)+)[\s.:)\-–]+(.{2,90})$")
_NUMBERED_RE = re.compile(r"^(\d{1,2})[.)]\s+([A-Z][^.?!]{2,80})$")


@dataclass
class Line:
    text: str
    size: float = 0.0
    bold: bool = False


@dataclass
class Segment:
    page: int
    chapter: str
    section: str
    text: str

    @property
    def label(self) -> str:
        if self.chapter and self.section:
            return f"{self.chapter} > {self.section}"
        return self.chapter or self.section


# ---------------------------------------------------------------------------
# Heading detection
# ---------------------------------------------------------------------------


def classify_heading_text(text: str) -> Optional[tuple[str, str]]:
    """Return (level, label) when the line looks like a heading based on its text alone."""
    t = text.strip()
    if not t or len(t) > 100 or t.endswith((".", ",", ";")) and not _CHAPTER_RE.match(t):
        return None
    m = _CHAPTER_RE.match(t)
    if m:
        word, num, title = m.group(1).capitalize(), m.group(2), m.group(3).strip(" :-–")
        return "chapter", f"{word} {num}" + (f": {title}" if title else "")
    m = _SECTION_WORD_RE.match(t)
    if m:
        title = m.group(3).strip(" :-–")
        return "section", f"Section {m.group(2)}" + (f": {title}" if title else "")
    m = _DOTTED_RE.match(t)
    if m:
        return "section", f"Section {m.group(1)}: {m.group(2).strip()}"
    m = _NUMBERED_RE.match(t)
    if m:
        return "section", f"Section {m.group(1)}: {m.group(2).strip()}"
    words = t.split()
    if t.isupper() and 2 <= len(words) <= 10 and 4 <= len(t) <= 70 and any(c.isalpha() for c in t):
        return "section", t.title()
    return None


def _classify_line(line: Line, body_size: float) -> Optional[tuple[str, str]]:
    by_text = classify_heading_text(line.text)
    if by_text:
        return by_text
    t = line.text.strip()
    if not t or len(t) > 90 or t.endswith((".", ",", ";", ":")) or len(t.split()) > 12:
        return None
    if body_size and line.size >= body_size * 1.6:
        return "chapter", t
    if body_size and line.size >= body_size * 1.3:
        return "section", t
    if line.bold and body_size and line.size >= body_size * 1.05 and len(t.split()) <= 10:
        return "section", t
    return None


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def extract_pdf_pages(path: Path) -> list[list[Line]]:
    import pymupdf as fitz  # PyMuPDF

    pages: list[list[Line]] = []
    size_counter: Counter[float] = Counter()
    with fitz.open(str(path)) as doc:
        if len(doc) > settings.MAX_PDF_PAGES:
            raise ValueError(f"PDF has {len(doc)} pages; the limit is {settings.MAX_PDF_PAGES}.")
        for page in doc:
            lines: list[Line] = []
            data = page.get_text("dict")
            for block in data.get("blocks", []):
                for ln in block.get("lines", []):
                    spans = [s for s in ln.get("spans", []) if s.get("text", "").strip()]
                    if not spans:
                        continue
                    text = " ".join(s["text"].strip() for s in spans)
                    size = max(round(float(s.get("size", 0)), 1) for s in spans)
                    bold = any((int(s.get("flags", 0)) & 16) or "bold" in str(s.get("font", "")).lower() for s in spans)
                    lines.append(Line(text=text, size=size, bold=bold))
                    size_counter[size] += len(text)
            pages.append(lines)
    body = size_counter.most_common(1)[0][0] if size_counter else 0.0
    for lines in pages:
        for ln in lines:
            ln.size = ln.size / body if body else 0.0  # store as ratio to body size
    return pages


def extract_txt_pages(path: Path, chars_per_page: int = 3000) -> list[list[Line]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    paragraphs = re.split(r"\n\s*\n", text)
    pages: list[list[Line]] = []
    current: list[Line] = []
    count = 0
    for para in paragraphs:
        para_lines = [Line(text=l.rstrip()) for l in para.splitlines() if l.strip()]
        if not para_lines:
            continue
        plen = sum(len(l.text) for l in para_lines)
        if current and count + plen > chars_per_page:
            pages.append(current)
            current, count = [], 0
        current.extend(para_lines)
        current.append(Line(text=""))  # paragraph break marker
        count += plen
    if current:
        pages.append(current)
    return pages or [[]]


def extract_pages(path: Path) -> list[list[Line]]:
    if path.suffix.lower() == ".pdf":
        return extract_pdf_pages(path)
    return extract_txt_pages(path)


def pages_as_text(path: Path) -> list[dict[str, Any]]:
    """[{page, text}] - used for syllabus and past-paper parsing where chunk overlap would hurt."""
    out = []
    for i, lines in enumerate(extract_pages(path), start=1):
        out.append({"page": i, "text": "\n".join(l.text for l in lines)})
    return out


# ---------------------------------------------------------------------------
# Segmentation + chunking
# ---------------------------------------------------------------------------


def build_segments(pages: list[list[Line]]) -> list[Segment]:
    segments: list[Segment] = []
    chapter, section = "", ""
    for page_no, lines in enumerate(pages, start=1):
        buf: list[str] = []

        def flush() -> None:
            text = "\n".join(buf).strip()
            if text:
                segments.append(Segment(page=page_no, chapter=chapter, section=section, text=text))
            buf.clear()

        # body size is normalised to 1.0 for PDFs; txt lines have size 0 -> text rules only
        body = 1.0 if any(l.size for l in lines) else 0.0
        for ln in lines:
            heading = _classify_line(ln, body)
            if heading:
                flush()
                level, label = heading
                if level == "chapter":
                    chapter, section = label, ""
                else:
                    section = label
                buf.append(label)
            else:
                buf.append(ln.text)
        flush()
    return segments


def chunk_text(text: str, size: Optional[int] = None, overlap: Optional[int] = None) -> list[str]:
    size = size or settings.CHUNK_SIZE
    overlap = overlap if overlap is not None else settings.CHUNK_OVERLAP
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= size:
        return [text] if text else []
    step = max(1, size - overlap)
    chunks: list[str] = []
    i = 0
    while i < len(text):
        end = min(len(text), i + size)
        if end < len(text):
            # soft break on whitespace so words are not cut in half
            sp = text.rfind(" ", i + int(size * 0.7), end)
            if sp != -1:
                end = sp
        piece = text[i:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        i = max(end - overlap, i + 1)
    return chunks


def extract_chunks_with_metadata(
    file_path: Path,
    filename: str,
    doc_type: str,
    document_id: int,
    user_id: int,
    subject: str = "General",
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Return (chunks, page_count, detected_sections). Each chunk: {id, text, metadata}."""
    pages = extract_pages(file_path)
    segments = build_segments(pages)
    chunks: list[dict[str, Any]] = []
    sections: list[str] = []
    idx = 0
    for seg in segments:
        label = seg.label
        if label and label not in sections:
            sections.append(label)
        for piece in chunk_text(seg.text):
            if len(piece) < 40 and len(chunks) > 0:
                continue
            chunks.append(
                {
                    "id": f"d{document_id}_p{seg.page}_c{idx}",
                    "text": piece,
                    "metadata": {
                        "document_id": document_id,
                        "user_id": user_id,
                        "filename": filename,
                        "doc_type": doc_type,
                        "subject": subject,
                        "page": seg.page,
                        "chapter": seg.chapter,
                        "section": label,
                        "chunk_index": idx,
                    },
                }
            )
            idx += 1
    return chunks, len(pages), sections


async def index_document(
    file_path: Path, filename: str, doc_type: str, document_id: int, user_id: int, subject: str = "General"
) -> tuple[int, int, list[str]]:
    """Extract -> chunk -> embed -> store. Returns (chunk_count, page_count, sections)."""
    chunks, page_count, sections = extract_chunks_with_metadata(
        file_path, filename, doc_type, document_id, user_id, subject
    )
    if not chunks:
        return 0, page_count, sections
    embedder = get_embedder()
    vectors = await embedder.embed_documents([c["text"] for c in chunks])
    vector_store.add_chunks(
        user_id,
        ids=[c["id"] for c in chunks],
        texts=[c["text"] for c in chunks],
        metadatas=[c["metadata"] for c in chunks],
        embeddings=vectors,
    )
    log.info("Indexed %s: %d chunks over %d pages (%s)", filename, len(chunks), page_count, doc_type)
    return len(chunks), page_count, sections


def sections_to_json(sections: list[str]) -> str:
    return json.dumps(sections[:200])
