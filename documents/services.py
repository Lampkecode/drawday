"""Document intake: type checks, HEIC conversion, hashing, virus-scan hook."""

import hashlib
import io

from django.core.files.base import ContentFile

from .models import Document

ACCEPTED_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/heic": ".jpg",  # converted on intake
    "image/heif": ".jpg",
}
# Bank paperwork arrives as spreadsheets/Word too — allowed only for
# template-request uploads (never for draw artifacts, which must render
# into the package PDF).
OFFICE_DOC_TYPES = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
}
MAX_SIZE = 25 * 1024 * 1024


class IntakeError(ValueError):
    pass


def virus_scan(data: bytes) -> None:
    """Hook point for a real scanner (ClamAV sidecar / cloud API) before
    production exposure. Deliberately a no-op stub for MVP — do not remove
    the call sites."""


def _sniff_content_type(name, declared, data):
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) > 12 and data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"heif"):
        return "image/heic"
    return declared or ""


def _convert_heic(data):
    from PIL import Image
    from pillow_heif import register_heif_opener

    register_heif_opener()
    image = Image.open(io.BytesIO(data))
    out = io.BytesIO()
    image.convert("RGB").save(out, format="JPEG", quality=88)
    return out.getvalue()


def store_document(*, uploaded_file, user=None, source=Document.Source.UPLOAD,
                   job=None, draw=None, checklist_item=None, caption="", account=None,
                   template_request=None, allow_office_docs=False):
    """Validate + normalize an incoming file and persist a Document."""
    data = uploaded_file.read()
    if len(data) > MAX_SIZE:
        raise IntakeError("File is larger than 25 MB.")
    if not data:
        raise IntakeError("File is empty.")

    content_type = _sniff_content_type(
        uploaded_file.name, getattr(uploaded_file, "content_type", ""), data
    )
    if content_type not in ACCEPTED_TYPES:
        extension = ("." + uploaded_file.name.rsplit(".", 1)[-1].lower()) if "." in uploaded_file.name else ""
        if allow_office_docs and extension in OFFICE_DOC_TYPES:
            content_type = OFFICE_DOC_TYPES[extension]
        else:
            allowed = "PDF, JPG, PNG, HEIC" + (
                ", XLSX, XLS, CSV, DOCX" if allow_office_docs else ""
            )
            raise IntakeError(f"Accepted file types: {allowed}.")

    virus_scan(data)

    name = uploaded_file.name
    if content_type in ("image/heic", "image/heif"):
        data = _convert_heic(data)
        content_type = "image/jpeg"
        name = name.rsplit(".", 1)[0] + ".jpg"

    anchor = job or draw or checklist_item or template_request
    if account is None and anchor is None:
        raise IntakeError("A document needs an account or a job/draw/item to attach to.")
    document = Document(
        account=account or anchor.account,
        template_request=template_request,
        original_name=name[:200],
        content_type=content_type,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        source=source,
        uploaded_by=user,
        job=job or (draw.job if draw else None) or (checklist_item.draw.job if checklist_item else None),
        draw=draw or (checklist_item.draw if checklist_item else None),
        checklist_item=checklist_item,
        caption=caption[:200],
    )
    document.file.save(name, ContentFile(data), save=False)
    document.save()
    return document
