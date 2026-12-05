"""Document intake: validate the upload, keep the original file, extract plain text, scan it.

Uploads are hostile until proven otherwise:
- only .pdf / .txt / .md, checked by extension *and* content (PDF magic bytes; text must decode
  and contain no NUL bytes), within a size limit;
- the stored filename is generated (never the client's), so path tricks like '../../x' are inert;
- text is scanned for prompt-injection patterns before any AI sees it.
"""
import hashlib
import io
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.ai.safety import scan_for_injection
from app.core.config import get_settings

ALLOWED = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown"}
MAX_TEXT_CHARS = 200_000  # far beyond any real quotation/policy; protects the AI budget


@dataclass
class ParsedUpload:
    filename: str
    extension: str
    content_type: str
    data: bytes
    sha256: str
    text: str
    page_count: int | None
    injection_findings: list[dict]


def _reject(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def parse_upload(upload: UploadFile) -> ParsedUpload:
    settings = get_settings()
    name = Path(upload.filename or "").name  # drop any client-supplied directories
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise _reject("Upload a PDF, TXT or Markdown (.md) file.")

    limit = settings.max_upload_mb * 1024 * 1024
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise _reject(f"Files must be {settings.max_upload_mb} MB or smaller.")
    if not data:
        raise _reject("The file is empty.")

    page_count = None
    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise _reject("This file is not a valid PDF.")
        text, page_count = _pdf_text(data)
    else:
        if b"\x00" in data:
            raise _reject("This file contains binary data; upload plain text or Markdown.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise _reject("Text files must be UTF-8 encoded.") from None

    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise _reject("No readable text was found in this file. Scanned PDFs (images of text) "
                      "are not supported yet.")
    if len(text) > MAX_TEXT_CHARS:
        raise _reject("This document is too long to process.")

    return ParsedUpload(
        filename=name, extension=ext, content_type=ALLOWED[ext], data=data,
        sha256=hashlib.sha256(data).hexdigest(), text=text, page_count=page_count,
        injection_findings=[f.__dict__ for f in scan_for_injection(text)],
    )


def _pdf_text(data: bytes) -> tuple[str, int]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise _reject("Password-protected PDFs are not supported.")
        pages = [p.extract_text() or "" for p in reader.pages]
    except PdfReadError:
        raise _reject("This PDF could not be read.") from None
    return "\n\n".join(pages), len(pages)


def store_file(org_id: uuid.UUID, doc_id: uuid.UUID, parsed: ParsedUpload) -> str:
    """Saves the original under uploads/<org>/<document id><ext>. Returns the relative path."""
    root = Path(get_settings().upload_dir)
    folder = root / str(org_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{doc_id}{parsed.extension}"
    path.write_bytes(parsed.data)
    return str(path.relative_to(root))


def absolute_path(storage_path: str) -> Path:
    root = Path(get_settings().upload_dir).resolve()
    path = (root / storage_path).resolve()
    if root not in path.parents:  # defence in depth: never serve outside the upload root
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return path
