"""E-sign flow: token security, consent, signing, evidence, checklist flip."""

import base64
import io
from datetime import date

import pytest
from pypdf import PdfReader

from accounts.tenancy import tenant_context
from comms import services
from conftest import make_job
from draws import services as draw_services
from draws.models import ChecklistItem
from lenders.models import Lender
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment, Waiver


@pytest.fixture
def sent_waiver(account_a, user_a, lender):
    install_sample_templates()
    account_a.twilio_number = "+15550109999"
    account_a.save()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_a):
        sub = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        SubPayment.objects.create(subcontractor=sub, job=job, amount_cents=1_500_000, paid_date=date(2026, 6, 1))
        draw = draw_services.create_draw(job, user_a)
        item = draw.checklist_items.get(type=ChecklistItem.Type.LIEN_WAIVER)
        services.send_waiver_link(item, user=user_a)
    return item.waiver


def _tiny_png_data_url():
    from PIL import Image

    image = Image.new("RGBA", (200, 60), (0, 0, 0, 0))
    for x in range(20, 180):
        image.putpixel((x, 30), (20, 30, 60, 255))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


@pytest.mark.django_db
def test_sign_page_via_token_no_login(client, sent_waiver):
    token = services.sign_token(sent_waiver)
    response = client.get(f"/sign/{token}/")
    assert response.status_code == 200
    assert b"Conditional Waiver" in response.content
    assert b"$15,000.00" in response.content
    sent_waiver.refresh_from_db()
    assert sent_waiver.status == Waiver.Status.VIEWED


@pytest.mark.django_db
def test_bad_or_tampered_token_404(client, sent_waiver):
    token = services.sign_token(sent_waiver)
    assert client.get("/sign/garbage-token/").status_code == 404
    assert client.get(f"/sign/{token}x/").status_code == 404


@pytest.mark.django_db
def test_expired_token_404(client, sent_waiver, monkeypatch):
    token = services.sign_token(sent_waiver)
    monkeypatch.setattr(services, "SIGN_TOKEN_MAX_AGE", -1)
    assert client.get(f"/sign/{token}/").status_code == 404


@pytest.mark.django_db
def test_consent_required(client, sent_waiver):
    token = services.sign_token(sent_waiver)
    response = client.post(f"/sign/{token}/", {"typed_name": "R. Ramirez"})
    assert response.status_code == 200
    assert b"agree to sign electronically" in response.content
    sent_waiver.refresh_from_db()
    assert sent_waiver.status != Waiver.Status.SIGNED


@pytest.mark.django_db
def test_drawn_signature_signs_and_flips_checklist(client, sent_waiver):
    token = services.sign_token(sent_waiver)
    response = client.post(
        f"/sign/{token}/",
        {"consent": "on", "signature": _tiny_png_data_url()},
        HTTP_USER_AGENT="pytest-mobile",
    )
    assert response.status_code == 200
    assert b"waiver signed" in response.content.lower()

    sent_waiver.refresh_from_db()
    assert sent_waiver.status == Waiver.Status.SIGNED
    assert sent_waiver.evidence["signature_mode"] == "drawn"
    assert sent_waiver.evidence["phone"] == "+19195550000"
    assert sent_waiver.evidence["user_agent"] == "pytest-mobile"
    assert sent_waiver.evidence["form_sha256"]

    item = sent_waiver.checklist_item
    assert item.status == ChecklistItem.Status.RECEIVED
    assert item.documents.count() == 1

    # signed PDF carries the statutory text + evidence block
    with sent_waiver.signed_document.file.open("rb") as fh:
        reader = PdfReader(io.BytesIO(fh.read()))
    text = " ".join(" ".join(p.extract_text().split()) for p in reader.pages)
    assert "Conditional Waiver and Release of Lien Upon Progress Payment" in text
    assert "Electronic signature evidence" in text
    assert "+19195550000" in text


@pytest.mark.django_db
def test_typed_signature_and_double_sign_blocked(client, sent_waiver):
    token = services.sign_token(sent_waiver)
    response = client.post(f"/sign/{token}/", {"consent": "on", "typed_name": "Rafael Ramirez"})
    assert response.status_code == 200
    sent_waiver.refresh_from_db()
    assert sent_waiver.status == Waiver.Status.SIGNED
    assert sent_waiver.signer_name == "Rafael Ramirez"
    assert sent_waiver.evidence["signature_mode"] == "typed"

    # revisiting shows already-signed; re-posting doesn't create a second doc
    response = client.get(f"/sign/{token}/")
    assert b"already signed" in response.content
    docs_before = sent_waiver.checklist_item.documents.count()
    client.post(f"/sign/{token}/", {"consent": "on", "typed_name": "Someone Else"})
    assert sent_waiver.checklist_item.documents.count() == docs_before
