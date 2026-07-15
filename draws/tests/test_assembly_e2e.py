"""Integration test: the full Phase 3 gate flow — create draw → checklist →
upload artifacts → assemble → bookmarked package with manifest."""

import io
from datetime import date

import pytest
from pypdf import PdfReader

from accounts.tenancy import tenant_context
from assembly.assemble import AssemblyError, assemble_draw_package
from conftest import make_job
from draws import services
from draws.models import ChecklistItem, Draw
from jobs.models import SOVLineItem
from lenders.models import Lender
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment


def _invoice_pdf_bytes(text="INVOICE #1042"):
    import weasyprint

    return weasyprint.HTML(string=f"<h1>{text}</h1><p>Amount due: $40,000.00</p>").write_pdf()


def _photo_png_bytes():
    from PIL import Image

    image = Image.new("RGB", (800, 600), (120, 140, 90))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def ready_draw(account_a, user_a, lender, settings):
    settings.TASKS_EAGER = True
    install_sample_templates()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_a):
        sov = job.sovs.first()
        SOVLineItem.objects.create(
            sov=sov, position=1, description="Framing", division="Structure",
            budget_cents=10_000_000, pct_complete_bps=6_000,
            previously_drawn_cents=2_000_000, current_request_cents=4_000_000,
        )
        framer = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        SubPayment.objects.create(subcontractor=framer, job=job, amount_cents=1_500_000, paid_date=date(2026, 6, 1))
        draw = services.create_draw(job, user_a)
    return draw


def _upload(client, item, name, data, content_type):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return client.post(
        f"/draws/items/{item.pk}/upload/",
        {"file": SimpleUploadedFile(name, data, content_type=content_type)},
    )


@pytest.mark.django_db
def test_full_draw_lifecycle(client, user_a, ready_draw):
    draw = ready_draw
    client.force_login(user_a)

    items = {i.type: i for i in draw.checklist_items.all()}
    assert set(items) == {
        ChecklistItem.Type.LIEN_WAIVER,
        ChecklistItem.Type.INVOICE,
        ChecklistItem.Type.PHOTO,
    }

    # incomplete checklist blocks assembly without an override
    with pytest.raises(AssemblyError, match="not satisfied"):
        assemble_draw_package(draw_id=draw.pk, user_id=user_a.pk)

    # upload artifacts through the real views
    assert _upload(client, items[ChecklistItem.Type.INVOICE], "invoice.pdf",
                   _invoice_pdf_bytes(), "application/pdf").status_code == 302
    assert _upload(client, items[ChecklistItem.Type.PHOTO], "framing.png",
                   _photo_png_bytes(), "image/png").status_code == 302
    assert _upload(client, items[ChecklistItem.Type.LIEN_WAIVER], "waiver.pdf",
                   _invoice_pdf_bytes("SIGNED LIEN WAIVER"), "application/pdf").status_code == 302

    for item in draw.checklist_items.all():
        item.refresh_from_db()
        assert item.status == ChecklistItem.Status.RECEIVED

    # assemble via the view (eager task)
    response = client.post(f"/draws/{draw.pk}/assemble/")
    assert response.status_code == 302

    draw.refresh_from_db()
    assert draw.status == Draw.Status.READY
    assert draw.amount_requested_cents == 4_000_000
    package = draw.current_package
    assert package is not None
    assert package.snapshot_sha256
    assert package.input_snapshot["lines"][0]["description"] == "Framing"

    # the merged PDF: bookmarked sections in the template's package order
    with package.document.file.open("rb") as fh:
        reader = PdfReader(io.BytesIO(fh.read()))
    titles = [o.title for o in reader.outline if not isinstance(o, list)]
    assert titles == [
        "Cover Sheet", "Schedule of Values", "Invoices", "Progress Photos",
        "Lien Waivers", "Package Manifest",
    ]
    text = " ".join(" ".join(p.extract_text().split()) for p in reader.pages)
    assert "INVOICE #1042" in text
    assert "SIGNED LIEN WAIVER" in text
    assert "Package Manifest" in text
    assert package.snapshot_sha256 in text  # reproducibility receipt

    # download route serves it privately
    download = client.get(f"/documents/{package.document_id}/download/")
    assert download.status_code == 200


@pytest.mark.django_db
def test_override_assembles_incomplete_and_records_reason(client, user_a, ready_draw):
    draw = ready_draw
    client.force_login(user_a)
    response = client.post(
        f"/draws/{draw.pk}/assemble/", {"override_reason": "bank OK'd missing waiver"}
    )
    assert response.status_code == 302
    package = draw.current_package
    assert package.override_reason == "bank OK'd missing waiver"
    with package.document.file.open("rb") as fh:
        reader = PdfReader(io.BytesIO(fh.read()))
    text = " ".join(" ".join(p.extract_text().split()) for p in reader.pages)
    assert "bank OK'd missing waiver" in text


@pytest.mark.django_db
def test_cross_tenant_draw_and_document_404(client, user_a, account_b, lender):
    install_sample_templates()
    job_b = make_job(account_b, lender)
    profile = job_b.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_b):
        from accounts.models import User

        SOVLineItem.objects.create(
            sov=job_b.sovs.first(), position=1, description="Framing",
            budget_cents=1_000_000, current_request_cents=500_000,
        )
        user_b = User.objects.create_user(email="b2@example.com", password="x", account=account_b)
        draw_b = services.create_draw(job_b, user_b)
    client.force_login(user_a)
    assert client.get(f"/draws/{draw_b.pk}/").status_code == 404
    item_b = draw_b.checklist_items.first()
    assert client.post(f"/draws/items/{item_b.pk}/transition/", {"status": "approved"}).status_code == 404


@pytest.mark.django_db
def test_upload_rejects_bad_types(client, user_a, ready_draw):
    draw = ready_draw
    client.force_login(user_a)
    item = draw.checklist_items.first()
    response = _upload(client, item, "malware.exe", b"MZ\x90\x00binary", "application/octet-stream")
    assert response.status_code == 302  # redirected back with an error flash
    item.refresh_from_db()
    assert item.documents.count() == 0
    assert item.status == ChecklistItem.Status.MISSING
