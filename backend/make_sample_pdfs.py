"""Generate test PDFs from the sample materials so the upload flow can be tried with real PDFs.

    python -m backend.make_sample_pdfs

Writes three files into sample_pdfs/ at the project root: a syllabus, a study-material chapter set
and a past paper. Upload them (in that order) from the Materials page of a fresh account, click
"Build topic map", and take the quiz.
"""
from __future__ import annotations

from pathlib import Path

from .config import PROJECT_ROOT
from .pdf_render import render_text_to_pdf

SAMPLE_DIR = Path(__file__).resolve().parent / "sample_data"
OUT_DIR = PROJECT_ROOT / "sample_pdfs"

FILES = [
    ("syllabus.txt", "Life_Processes_Syllabus.pdf", "Syllabus"),
    ("notes.txt", "Life_Processes_Study_Material.pdf", "Study Material"),
    ("past_paper.txt", "Life_Processes_Past_Paper_2024.pdf", "Past Papers"),
]


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    for src, dest, label in FILES:
        pages = render_text_to_pdf(SAMPLE_DIR / src, OUT_DIR / dest)
        print(f"{dest:40} {pages} page(s)  -> upload as '{label}'")
    print(f"\nPDFs written to {OUT_DIR}")


if __name__ == "__main__":
    main()
