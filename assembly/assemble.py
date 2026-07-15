"""Full package assembly (F6): checklist artifacts + generated pages →
one merged, bookmarked PDF with a manifest, stored with its frozen inputs.

Runs through core.tasks.defer (inline in dev, worker in prod) — signature
is id-based so it serializes cleanly onto a queue.
"""

import hashlib
import io
import json

from django.core.files.base import ContentFile
from django.template.loader import render_to_string
from pypdf import PdfReader, PdfWriter

from accounts.models import audit
from core.tasks import task
from draws.models import ChecklistItem, Draw, Package

from .render import build_cover_context, html_to_pdf, render_section_html
from .snapshot import build_snapshot

SECTION_TITLES = {
    "cover_sheet": "Cover Sheet",
    "sov": "Schedule of Values",
    "invoices": "Invoices",
    "photos": "Progress Photos",
    "waivers": "Lien Waivers",
    "inspection_report": "Inspection Report",
}

SECTION_ITEM_TYPES = {
    "invoices": ChecklistItem.Type.INVOICE,
    "photos": ChecklistItem.Type.PHOTO,
    "waivers": ChecklistItem.Type.LIEN_WAIVER,
    "inspection_report": ChecklistItem.Type.INSPECTION_REPORT,
}


class AssemblyError(ValueError):
    pass


def _image_to_pdf_bytes(data):
    from PIL import Image

    image = Image.open(io.BytesIO(data)).convert("RGB")
    image.thumbnail((2200, 2200))
    out = io.BytesIO()
    image.save(out, format="PDF")
    return out.getvalue()


def _document_pdf_bytes(document):
    with document.file.open("rb") as fh:
        data = fh.read()
    if document.is_pdf:
        return data
    if document.is_image:
        return _image_to_pdf_bytes(data)
    raise AssemblyError(f"Can't include {document.original_name} ({document.content_type}).")


def _compressed_data_uri(document, max_px=1200):
    """Photos are embedded compressed (spec cross-cutting requirement) as
    data URIs so contact sheets work identically on S3 and local storage."""
    import base64

    from PIL import Image

    with document.file.open("rb") as fh:
        image = Image.open(fh)
        image = image.convert("RGB")
        image.thumbnail((max_px, max_px))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def _photo_contact_sheet_pdf(items, snapshot, spec):
    config = spec.get("photos", {}).get("contact_sheet", {})
    per_page = config.get("per_page", 6)
    captions = config.get("captions", True)
    photos = []
    for item in items:
        for document in item.documents.all():
            if document.is_image:
                photos.append(
                    {
                        "src": _compressed_data_uri(document),
                        "caption": document.caption or f"{item.title} — {document.original_name}",
                    }
                )
    if not photos:
        return None, 0
    pages = [photos[i : i + per_page] for i in range(0, len(photos), per_page)]
    html = render_to_string(
        "assembly/photos.html",
        {
            "pages": pages,
            "captions": captions,
            "columns": 2 if per_page <= 6 else 3,
            "snapshot": snapshot,
            "page": build_cover_context(snapshot, spec)["page"],
            "meta": spec["meta"],
        },
    )
    return html_to_pdf(html), len(photos)


def _sorted_items(draw, item_type):
    items = draw.checklist_items.filter(
        type=item_type, status__in=ChecklistItem.SATISFIED_STATUSES
    ).prefetch_related("documents")
    if item_type == ChecklistItem.Type.INVOICE:
        # invoices in SOV line-item order (spec F6)
        return sorted(items, key=lambda i: (i.line_item.position if i.line_item else 9999, i.pk))
    return list(items)


@task
def assemble_draw_package(*, draw_id, user_id=None, override_reason=""):
    from accounts.models import User
    from documents.models import Document

    draw = (
        Draw.objects_all_accounts.select_related(
            "job__lender_profile__lender", "template_version", "account"
        ).get(pk=draw_id)
    )
    user = User.objects.filter(pk=user_id).first() if user_id else None
    spec = draw.template_version.spec

    unsatisfied = [i for i in draw.checklist_items.all() if not i.is_satisfied]
    if unsatisfied and not override_reason:
        raise AssemblyError(
            f"{len(unsatisfied)} checklist item(s) not satisfied — resolve them or assemble "
            "with an override reason."
        )

    draw.status = Draw.Status.ASSEMBLING
    draw.save(update_fields=["status"])

    snapshot = build_snapshot(draw.job, draw=draw)
    writer = PdfWriter()
    manifest_sections = []

    def append_pdf(pdf_bytes, title, parent=None):
        reader = PdfReader(io.BytesIO(pdf_bytes))
        first_page = len(writer.pages)
        writer.append(reader, import_outline=False)
        bookmark = writer.add_outline_item(title, first_page, parent=parent)
        return bookmark, first_page, len(reader.pages)

    for section in spec["package_order"]:
        if section == "cover_sheet":
            if not spec.get("cover_sheet", {}).get("enabled"):
                continue
            _, first, count = append_pdf(
                html_to_pdf(render_section_html(section, snapshot, spec)), SECTION_TITLES[section]
            )
            manifest_sections.append({"title": SECTION_TITLES[section], "page": first + 1, "pages": count})
        elif section == "sov":
            _, first, count = append_pdf(
                html_to_pdf(render_section_html(section, snapshot, spec)), SECTION_TITLES[section]
            )
            manifest_sections.append({"title": SECTION_TITLES[section], "page": first + 1, "pages": count})
        elif section == "photos":
            items = _sorted_items(draw, ChecklistItem.Type.PHOTO)
            pdf_bytes, photo_count = _photo_contact_sheet_pdf(items, snapshot, spec)
            if pdf_bytes:
                _, first, count = append_pdf(pdf_bytes, SECTION_TITLES[section])
                manifest_sections.append(
                    {"title": SECTION_TITLES[section], "page": first + 1, "pages": count,
                     "detail": f"{photo_count} photos"}
                )
        elif section in SECTION_ITEM_TYPES:
            items = _sorted_items(draw, SECTION_ITEM_TYPES[section])
            docs = [(item, doc) for item in items for doc in item.documents.all()]
            if not docs:
                continue
            section_entry = {"title": SECTION_TITLES[section], "items": []}
            parent = None
            for index, (item, document) in enumerate(docs):
                pdf_bytes = _document_pdf_bytes(document)
                if index == 0:
                    parent, first, count = append_pdf(pdf_bytes, SECTION_TITLES[section])
                    writer.add_outline_item(item.title, first, parent=parent)
                    section_entry["page"] = first + 1
                else:
                    _, first, count = append_pdf(pdf_bytes, item.title, parent=parent)
                section_entry["items"].append(
                    {"title": item.title, "file": document.original_name, "page": first + 1}
                )
            manifest_sections.append(section_entry)

    snapshot_json = json.dumps(snapshot, sort_keys=True)
    snapshot_sha = hashlib.sha256(snapshot_json.encode()).hexdigest()

    checklist_summary = [
        {"title": i.title, "type": i.type, "status": i.status,
         **({"waive_reason": i.waive_reason} if i.waive_reason else {})}
        for i in draw.checklist_items.all()
    ]
    manifest_html = render_to_string(
        "assembly/manifest.html",
        {
            "sections": manifest_sections,
            "checklist": checklist_summary,
            "snapshot": snapshot,
            "snapshot_sha": snapshot_sha,
            "override_reason": override_reason,
            "template_label": draw.template_version.display_name,
            "page": build_cover_context(snapshot, spec)["page"],
            "meta": spec["meta"],
        },
    )
    append_pdf(html_to_pdf(manifest_html), "Package Manifest")

    out = io.BytesIO()
    writer.write(out)
    pdf_bytes = out.getvalue()

    filename = f"draw-{draw.number}-package.pdf"
    document = Document(
        account=draw.account,
        original_name=filename,
        content_type="application/pdf",
        size=len(pdf_bytes),
        sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        source=Document.Source.SYSTEM,
        uploaded_by=user,
        job=draw.job,
        draw=draw,
    )
    document.file.save(filename, ContentFile(pdf_bytes), save=False)
    document.save()

    package = Package.objects_all_accounts.create(
        account=draw.account,
        draw=draw,
        document=document,
        input_snapshot=snapshot,
        snapshot_sha256=snapshot_sha,
        manifest={"sections": manifest_sections, "checklist": checklist_summary},
        override_reason=override_reason[:300],
        created_by=user,
    )

    sov = draw.job.sov
    totals = sov.totals() if sov else {"requested": 0}
    draw.amount_requested_cents = totals["requested"] or 0
    draw.status = Draw.Status.READY
    draw.save(update_fields=["status", "amount_requested_cents"])
    audit(
        "draw.assembled",
        actor=user,
        target=draw,
        detail={"package": package.pk, "override": bool(override_reason)},
        account=draw.account,
    )
    return package.pk
