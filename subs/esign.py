"""Waiver e-sign (F5): mobile no-login signing pages + signed-PDF generation.

The sub opens a tokenized SMS link → ESIGN consent → pre-filled NC
statutory waiver → draws or types a signature → we generate the signed
PDF with an evidence block, store it, and flip the checklist item to
received. Tokens are single-purpose, expiring, and dead once signed.
"""

import base64
import hashlib

from django.core.files.base import ContentFile
from django.template.loader import render_to_string
from django.utils import timezone

from accounts.models import audit
from documents.models import Document
from draws.models import ChecklistItem

from .models import Waiver
from .waiver_forms import ESIGN_CONSENT_VERSION, render_form_text


class SignError(ValueError):
    pass


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")


def sign_waiver(waiver, *, signature_png_b64, typed_name, consent, request):
    """Finalize the signature. Either a drawn signature (data-URL PNG) or a
    typed name is acceptable; both are recorded."""
    if waiver.status == Waiver.Status.SIGNED:
        raise SignError("This waiver has already been signed.")
    if waiver.status == Waiver.Status.VOID:
        raise SignError("This waiver is no longer active — contact the builder.")
    if not consent:
        raise SignError("You must agree to sign electronically first.")
    if not signature_png_b64 and not (typed_name or "").strip():
        raise SignError("Draw your signature or type your name.")

    title, body = render_form_text(waiver)
    signed_at = timezone.now()
    evidence = {
        "signed_at": signed_at.isoformat(),
        "ip": client_ip(request),
        "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300],
        "phone": waiver.subcontractor.phone,
        "consent_version": ESIGN_CONSENT_VERSION,
        "consent_at": signed_at.isoformat(),
        "form_sha256": hashlib.sha256((title + body).encode()).hexdigest(),
        "signature_mode": "drawn" if signature_png_b64 else "typed",
    }

    signature_data_uri = ""
    if signature_png_b64:
        try:
            raw = base64.b64decode(signature_png_b64.split(",", 1)[-1])
        except Exception as exc:
            raise SignError("Signature image could not be read — try again.") from exc
        if len(raw) > 500_000:
            raise SignError("Signature image too large.")
        signature_data_uri = "data:image/png;base64," + base64.b64encode(raw).decode()

    from assembly.render import html_to_pdf

    html = render_to_string(
        "subs/waiver_signed_pdf.html",
        {
            "title": title,
            "body": body,
            "waiver": waiver,
            "signature_data_uri": signature_data_uri,
            "typed_name": (typed_name or "").strip(),
            "evidence": evidence,
            "signed_at": signed_at,
        },
    )
    pdf_bytes = html_to_pdf(html)

    filename = f"waiver-{waiver.pk}-{waiver.subcontractor.name.replace(' ', '-').lower()}.pdf"
    document = Document(
        account=waiver.account,
        original_name=filename[:200],
        content_type="application/pdf",
        size=len(pdf_bytes),
        sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        source=Document.Source.SYSTEM,
        job=waiver.checklist_item.draw.job,
        draw=waiver.checklist_item.draw,
        checklist_item=waiver.checklist_item,
    )
    document.file.save(filename, ContentFile(pdf_bytes), save=False)
    document.save()

    waiver.status = Waiver.Status.SIGNED
    waiver.signed_at = signed_at
    waiver.signer_name = (typed_name or waiver.subcontractor.name)[:200]
    waiver.evidence = evidence
    waiver.signed_document = document
    waiver.save()

    item = waiver.checklist_item
    if item.status in (ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED):
        item.status = ChecklistItem.Status.RECEIVED
        item.save(update_fields=["status"])

    audit(
        "waiver.signed",
        target=waiver,
        account=waiver.account,
        detail={"item": item.pk, "mode": evidence["signature_mode"], "ip": evidence["ip"]},
    )
    return waiver
