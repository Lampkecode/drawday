"""Dashboard (F8): the numbers on screen must match the money math."""

import pytest

from accounts.tenancy import tenant_context
from conftest import make_job
from jobs.models import SOVLineItem


@pytest.fixture
def dashboard_data(account_a, user_a, lender):
    from lenders.services import install_sample_templates

    install_sample_templates()
    job = make_job(account_a, lender, name="Dash Job", loan=50_000_000)
    with tenant_context(account_a):
        sov = job.sovs.first()
        # completed value 8M×80%=6.4M minus drawn 2M → underbilling 4.4M cents
        SOVLineItem.objects.create(
            sov=sov, position=1, description="Framing",
            budget_cents=8_000_000, pct_complete_bps=8_000, previously_drawn_cents=2_000_000,
        )
    return job


@pytest.mark.django_db
def test_dashboard_shows_underbilling_and_carry(client, user_a, dashboard_data):
    client.force_login(user_a)
    response = client.get("/")
    content = response.content.decode()
    assert "$44,000" in content  # underbilling, whole dollars
    # daily carry = 4.4M cents × 10% / 365 = 1205 cents → $12
    assert "$12/day" in content


@pytest.mark.django_db
def test_dashboard_days_to_fund_and_queue_sections(client, user_a, account_a, dashboard_data, lender):
    from datetime import date, timedelta

    from django.utils import timezone

    from draws import services
    from draws.models import Draw
    from lenders.models import Lender
    from subs.models import Subcontractor, SubPayment

    job = dashboard_data
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_a):
        SOVLineItem.objects.create(
            sov=job.sovs.first(), position=2, description="Roofing",
            budget_cents=4_000_000, current_request_cents=1_000_000,
        )
        sub = Subcontractor.objects.create(name="Slowpoke Plumbing", trade="Plumbing", phone="+19195550002")
        SubPayment.objects.create(subcontractor=sub, job=job, amount_cents=900_000, paid_date=date(2026, 6, 10))
        draw = services.create_draw(job, user_a)
        # simulate a funded history directly for the rollup
        Draw.objects.create(
            job=job, number=99, status=Draw.Status.FUNDED,
            submitted_at=timezone.now() - timedelta(days=30),
            funded_at=timezone.now() - timedelta(days=23),
            template_version=draw.template_version,
        )

    client.force_login(user_a)
    content = client.get("/").content.decode()

    # days-to-fund table
    assert "First Pine Bank" in content
    assert "7.0" in content
    # chase queue lists the un-chased waiver with the sub's phone
    assert "Slowpoke Plumbing" in content
    assert "Not chased yet" in content
    # nearest-completion shows the open draw's checklist fraction
    assert "Dash Job #1" in content


@pytest.mark.django_db
def test_stale_sov_warning(client, user_a, dashboard_data):
    from datetime import timedelta

    from django.utils import timezone

    from jobs.models import SOV

    SOV.objects_all_accounts.filter(job=dashboard_data).update(
        updated_at=timezone.now() - timedelta(days=20)
    )
    client.force_login(user_a)
    content = client.get("/").content.decode()
    assert "untouched for 14+ days" in content
