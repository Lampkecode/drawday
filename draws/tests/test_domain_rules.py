"""Domain rules from the draws research: funds-lien holds, lien agent
compliance, retainage rendering, and final-draw closeout requirements."""

from datetime import date

import pytest

from accounts.tenancy import tenant_context
from comms import services as comms
from conftest import make_job
from draws import services
from draws.models import ChecklistItem
from jobs.models import SOVLineItem
from lenders.models import Lender
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment, Waiver


@pytest.fixture
def first_pine_job(account_a, lender):
    install_sample_templates()
    account_a.twilio_number = "+15550109999"
    account_a.save()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    return job


# ── funds-lien hold (NC G.S. 44A-18/-20) ────────────────────────────────


@pytest.mark.django_db
def test_funds_hold_blocks_waiver_send_and_chase(first_pine_job, account_a, user_a):
    job = first_pine_job
    with tenant_context(account_a):
        sub = Subcontractor.objects.create(
            name="Ramirez Framing", trade="Framing", phone="+19195550000",
            funds_hold=True, funds_hold_note="NTLA from their lumber supplier",
        )
        SubPayment.objects.create(subcontractor=sub, job=job, amount_cents=1_000_000, paid_date=date(2026, 6, 1))
        draw = services.create_draw(job, user_a)
        item = draw.checklist_items.get(type=ChecklistItem.Type.LIEN_WAIVER)

        with pytest.raises(ValueError, match="lien-upon-funds hold"):
            comms.send_waiver_link(item, user=user_a)

        # the sweep never picks held subs either
        assert item.pk not in [i.pk for i in comms.chaseable_items()]


@pytest.mark.django_db
def test_funds_hold_toggle_endpoint(client, user_a, account_a, first_pine_job):
    with tenant_context(account_a):
        sub = Subcontractor.objects.create(name="Bunn Plumbing", trade="Plumbing", phone="+19195550001")
    client.force_login(user_a)

    response = client.post(f"/draws/subs/{sub.pk}/funds-hold/", {"note": "notice received 7/15"})
    assert response.status_code == 302
    sub.refresh_from_db()
    assert sub.funds_hold and sub.funds_hold_at is not None
    assert sub.funds_hold_note == "notice received 7/15"

    client.post(f"/draws/subs/{sub.pk}/funds-hold/", {})
    sub.refresh_from_db()
    assert not sub.funds_hold and sub.funds_hold_at is None


@pytest.mark.django_db
def test_funds_hold_cross_tenant_404(client, user_a, account_b):
    with tenant_context(account_b):
        sub_b = Subcontractor.objects.create(name="B Sub", trade="X", phone="+19990000000")
    client.force_login(user_a)
    assert client.post(f"/draws/subs/{sub_b.pk}/funds-hold/", {}).status_code == 404


# ── lien agent (NC G.S. 44A-11.1) ───────────────────────────────────────


@pytest.mark.django_db
def test_lien_agent_warning_logic(account_a, lender):
    from jobs.models import Job

    big = make_job(account_a, lender, name="Big Job", loan=45_000_000)  # $450k
    assert big.lien_agent_missing

    big.lien_agent_name = "Investors Title (LiensNC)"
    big.save()
    assert not big.lien_agent_missing

    with tenant_context(account_a):
        small = Job.objects.create(
            name="Small Job", address="2 Elm St", city="Cary",
            lender_profile=big.lender_profile, loan_amount_cents=3_000_000,
            interest_rate_bps=1000,
        )
    assert not small.lien_agent_missing  # $30k — under the $40k threshold


@pytest.mark.django_db
def test_lien_agent_banner_on_job_page(client, user_a, account_a, lender):
    job = make_job(account_a, lender, loan=50_000_000)
    client.force_login(user_a)
    page = client.get(f"/jobs/{job.pk}/").content.decode()
    assert "No lien agent on file" in page
    with tenant_context(account_a):
        job.lien_agent_name = "Chicago Title"
        job.save()
    page = client.get(f"/jobs/{job.pk}/").content.decode()
    assert "No lien agent on file" not in page


# ── retainage in the template engine ────────────────────────────────────


@pytest.mark.django_db
def test_retainage_fields_render():
    import copy
    import io

    from pypdf import PdfReader

    from assembly.render import render_package_pdf
    from assembly.samples import CAROLINA_REGIONAL_SPEC, build_sample_snapshot
    from assembly.schema import validate_spec

    spec = copy.deepcopy(CAROLINA_REGIONAL_SPEC)
    validate_spec(spec)  # retainage_bps + new computed fields are schema-legal

    snapshot = build_sample_snapshot()
    reader = PdfReader(io.BytesIO(render_package_pdf(snapshot, spec)))
    text = " ".join(" ".join(p.extract_text().split()) for p in reader.pages)

    assert "Less 5% Retainage" in text
    assert "Net Payable" in text
    # framing labor requests $20,250 → retainage $1,012.50, net $19,237.50
    assert "$1,012.50" in text
    assert "$19,237.50" in text
    # totals: requests $72,900 → retainage $3,645, net $69,255
    assert "$3,645.00" in text
    assert "$69,255.00" in text


# ── final-draw closeout ─────────────────────────────────────────────────


def _final_draw_setup(job, account):
    with tenant_context(account):
        sov = job.sovs.first()
        SOVLineItem.objects.create(
            sov=sov, position=1, description="Framing",
            budget_cents=10_000_000, pct_complete_bps=10_000,
            previously_drawn_cents=8_000_000, current_request_cents=2_000_000,
        )
        SOVLineItem.objects.create(
            sov=sov, position=2, description="Punch & final",
            budget_cents=2_000_000, pct_complete_bps=10_000,
            previously_drawn_cents=0, current_request_cents=2_000_000,
        )


@pytest.mark.django_db
def test_final_draw_generates_closeout_items(first_pine_job, account_a, user_a):
    _final_draw_setup(first_pine_job, account_a)
    with tenant_context(account_a):
        draw = services.create_draw(first_pine_job, user_a)
    assert services.draw_is_final(draw)
    titles = set(draw.checklist_items.values_list("title", flat=True))
    assert "Certificate of occupancy & final municipal inspections" in titles
    assert "Unconditional FINAL waivers — every sub & major supplier" in titles


@pytest.mark.django_db
def test_final_draw_defaults_to_final_waiver_type(first_pine_job, account_a, user_a):
    _final_draw_setup(first_pine_job, account_a)
    with tenant_context(account_a):
        sub = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        SubPayment.objects.create(subcontractor=sub, job=first_pine_job, amount_cents=500_000, paid_date=date(2026, 7, 1))
        draw = services.create_draw(first_pine_job, user_a)
        item = draw.checklist_items.get(type=ChecklistItem.Type.LIEN_WAIVER)
        comms.send_waiver_link(item, user=user_a)
    item.refresh_from_db()
    assert item.waiver.type == Waiver.Type.CONDITIONAL_FINAL


@pytest.mark.django_db
def test_partial_draw_is_not_final(first_pine_job, account_a, user_a):
    with tenant_context(account_a):
        SOVLineItem.objects.create(
            sov=first_pine_job.sovs.first(), position=1, description="Framing",
            budget_cents=10_000_000, pct_complete_bps=5_000, current_request_cents=5_000_000,
        )
        draw = services.create_draw(first_pine_job, user_a)
    assert not services.draw_is_final(draw)
    titles = set(draw.checklist_items.values_list("title", flat=True))
    assert not any("occupancy" in t.lower() for t in titles)
