"""Render a plain-text study document into a PDF with real headings.

Used to build the demo notes PDF and the test PDFs in sample_pdfs/. Headings get larger bold
fonts so the PDF ingestion path (font-size + text-pattern heading detection) has genuine signal:

* first line of the file               -> document title (18 pt bold)
* "Chapter 3: ..." / "Unit 2 ..."      -> chapter heading (16 pt bold)
* "3.2 Title" / "Section B: ..."       -> section heading (13 pt bold)
* everything else                      -> body text (10.5 pt), wrapped
"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path

_CHAPTER = re.compile(r"^(chapter|unit|module|part)\s+(\d+|[ivxlc]+)\b", re.I)
_SECTION = re.compile(r"^(\d+\.\d+(\.\d+)*\s+\S|section\s+[a-z0-9]+\s*[:.\-])", re.I)


def render_text_to_pdf(src_txt: Path, dest_pdf: Path) -> int:
    """Write dest_pdf from src_txt and return the number of pages."""
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page()
    y = 72
    left, bottom = 56, 790

    def new_page():
        nonlocal page, y
        page = doc.new_page()
        y = 72

    first = True
    for raw in src_txt.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            y += 8
            continue
        if first:
            size, font, gap, wrapped = 18, "hebo", 26, [line]
            first = False
        elif _CHAPTER.match(line):
            size, font, gap, wrapped = 16, "hebo", 23, [line]
        elif _SECTION.match(line) and len(line) < 100:
            size, font, gap, wrapped = 13, "hebo", 19, [line]
        else:
            size, font, gap = 10.5, "helv", 14.5
            wrapped = textwrap.wrap(line, width=98) or [line]
        if y + gap * len(wrapped) > bottom:
            new_page()
        elif font == "hebo" and y > 72:
            y += 6
        for w in wrapped:
            page.insert_text((left, y), w, fontsize=size, fontname=font)
            y += gap
    dest_pdf.parent.mkdir(parents=True, exist_ok=True)
    count = len(doc)
    doc.save(str(dest_pdf))
    doc.close()
    return count
