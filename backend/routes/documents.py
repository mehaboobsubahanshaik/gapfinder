import json
import logging
import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..config import resolve_stored_path, settings, to_stored_path
from ..database import Document, User, get_db
from ..ingestion import DOC_TYPES, index_document, sections_to_json
from ..limits import consume
from ..models import DocumentOut
from .. import vector_store

log = logging.getLogger("gapfinder.routes.documents")
router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_EXT = {".pdf", ".txt", ".md"}


def _out(d: Document) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        filename=d.filename,
        doc_type=d.doc_type,
        subject=d.subject,
        page_count=d.page_count,
        chunk_count=d.chunk_count,
        sections=json.loads(d.sections_json or "[]"),
        uploaded_at=d.uploaded_at,
    )


@router.get("/subjects")
def list_subjects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..topic_map import user_subjects

    return {"subjects": user_subjects(db, user.id) or ["General"]}


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = db.query(Document).filter(Document.user_id == user.id).order_by(Document.uploaded_at.desc()).all()
    return [_out(d) for d in docs]


@router.post("/upload", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    doc_type: str = Form(...),
    subject: str = Form("General"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc_type = doc_type.strip().lower()
    if doc_type not in DOC_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"doc_type must be one of {sorted(DOC_TYPES)}")
    filename = Path(file.filename or "upload").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only PDF and text (.txt/.md) files are supported.")
    if not settings.embeddings_ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Embeddings are not configured on the server (GEMINI_API_KEY missing).")

    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File is larger than {settings.MAX_UPLOAD_MB} MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")

    consume(db, user.id, "upload")

    doc = Document(user_id=user.id, filename=filename, stored_path="", doc_type=doc_type, subject=(subject or "General")[:120])
    db.add(doc)
    db.flush()
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)[:120]
    folder = settings.UPLOAD_DIR / str(user.id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{doc.id}_{safe}"
    path.write_bytes(data)
    doc.stored_path = to_stored_path(path)

    try:
        chunk_count, page_count, sections = await index_document(path, filename, doc_type, doc.id, user.id, doc.subject)
    except ValueError as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    except Exception as exc:  # noqa: BLE001
        log.exception("Indexing failed for %s", filename)
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Could not index the file: {exc}")
    if chunk_count == 0:
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No readable text was found in the file (scanned PDFs are not supported).")

    doc.chunk_count = chunk_count
    doc.page_count = page_count
    doc.sections_json = sections_to_json(sections)
    db.commit()
    db.refresh(doc)
    return _out(doc)


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id, Document.user_id == user.id).first()
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    vector_store.delete_document(user.id, doc.id)
    try:
        resolve_stored_path(doc.stored_path).unlink(missing_ok=True)
    except OSError:
        pass
    db.delete(doc)
    db.commit()
    return None
