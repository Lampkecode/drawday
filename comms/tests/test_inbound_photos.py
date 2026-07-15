"""MMS photo intake: keyword match, reply-context match, triage fallback."""

import io
from datetime import date

import pytest

from accounts.tenancy import tenant_context
from comms import services
from conftest import make_job
from draws import services as draw_services
from draws.models import ChecklistItem
from lenders.models import Lender
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment


def _png():
    from PIL import Image

    image = Image.new("RGB", (600, 400), (90, 110, 80))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def setup(account_a, user_a, lender):
    install_sample_templates()
    account_a.twilio_number = "+15550109999"
    account_a.save()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_a):
        from jobs.models import SOVLineItem

        SOVLineItem.objects.create(
            sov=job.sovs.first(), position=1, description="Framing", division="Structure",
            budget_cents=10_000_000, current_request_cents=4_000_000,
        )
        sub = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        SubPayment.objects.create(subcontractor=sub, job=job, amount_cents=1_500_000, paid_date=date(2026, 6, 1))
        draw = draw_services.create_draw(job, user_a)
    return job, draw, sub


@pytest.mark.django_db
def test_keyword_match_lands_on_photo_item(setup):
    job, draw, sub = setup
    png = _png()
    message = services.process_inbound(
        from_number=sub.phone,
        to_number="+15550109999",
        body=f"job {job.pk} framing done",
        media=[{"url": "fake://1.png", "content_type": "image/png"}],
        fetch=lambda url: png,
    )
    assert message.draw == draw
    assert not message.needs_triage
    item = message.checklist_item
    assert item.type == ChecklistItem.Type.PHOTO
    assert item.status == ChecklistItem.Status.RECEIVED
    assert item.documents.filter(source="sms").count() == 1


@pytest.mark.django_db
def test_reply_context_match_without_keyword(setup):
    job, draw, sub = setup
    png = _png()
    # sub has an outstanding item on exactly one open draw → matched
    message = services.process_inbound(
        from_number=sub.phone,
        to_number="+15550109999",
        body="here you go",
        media=[{"url": "fake://2.png", "content_type": "image/png"}],
        fetch=lambda url: png,
    )
    assert message.draw == draw
    assert not message.needs_triage


@pytest.mark.django_db
def test_unmatched_media_goes_to_triage_and_can_be_assigned(setup, client, user_a, account_a):
    job, draw, sub = setup
    # unknown sender + no keyword + (make a second open job/draw so context is ambiguous)
    with tenant_context(account_a):
        from jobs.models import SOV, Job, SOVLineItem

        job2 = Job.objects.create(
            name="Second Job", address="2 Oak St", city="Cary",
            lender_profile=job.lender_profile, loan_amount_cents=30_000_000,
            interest_rate_bps=1000,
        )
        sov2 = SOV.objects.create(job=job2)
        SOVLineItem.objects.create(
            sov=sov2, position=1, description="Roofing",
            budget_cents=1_000_000, current_request_cents=100_000,
        )
        draw_services.create_draw(job2, user_a)

    png = _png()
    message = services.process_inbound(
        from_number="+19999999999",  # not a known sub
        to_number="+15550109999",
        body="photos",
        media=[{"url": "fake://3.png", "content_type": "image/png"}],
        fetch=lambda url: png,
    )
    assert message.needs_triage
    assert message.draw is None

    client.force_login(user_a)
    page = client.get("/comms/triage/")
    assert page.status_code == 200
    assert b"photos" in page.content

    response = client.post(f"/comms/triage/{message.pk}/assign/", {"draw": draw.pk})
    assert response.status_code == 302
    message.refresh_from_db()
    assert not message.needs_triage
    assert message.draw == draw
    from documents.models import Document

    document = Document.objects_all_accounts.get(pk=message.media[0]["document_id"])
    assert document.draw == draw
    assert document.checklist_item.type == ChecklistItem.Type.PHOTO


@pytest.mark.django_db
def test_unknown_account_number_returns_none(db):
    assert (
        services.process_inbound(
            from_number="+19195550000", to_number="+10000000000", body="hi", media=[]
        )
        is None
    )
