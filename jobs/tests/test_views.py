import pytest

from accounts.tenancy import tenant_context
from conftest import make_job
from jobs.models import Job
from lenders.models import LenderProfile


@pytest.mark.django_db
def test_login_required_everywhere(client):
    for url in ["/", "/jobs/", "/jobs/new/", "/company/"]:
        response = client.get(url)
        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]


@pytest.mark.django_db
def test_job_list_and_detail(client, user_a, account_a, lender):
    job = make_job(account_a, lender, name="Lot 1 – Test Ridge")
    client.force_login(user_a)

    assert b"Lot 1" in client.get("/jobs/").content
    detail = client.get(f"/jobs/{job.pk}/")
    assert detail.status_code == 200
    assert b"Test Bank" in detail.content


@pytest.mark.django_db
def test_job_create_stamps_tenant_and_creates_sov(client, user_a, account_a, lender):
    with tenant_context(account_a):
        profile = LenderProfile.objects_all_accounts.create(account=account_a, lender=lender)
    client.force_login(user_a)

    response = client.post(
        "/jobs/new/",
        {
            "name": "Lot 5 – Creekside",
            "address": "9 Creekside Ln",
            "city": "Durham",
            "state": "NC",
            "entity_name": "Creekside 5 LLC",
            "lender_profile": profile.pk,
            "loan_amount_cents": "$385,000",
            "interest_rate_bps": "10.5",
            "status": "active",
        },
    )
    assert response.status_code == 302
    job = Job.objects_all_accounts.get(name="Lot 5 – Creekside")
    assert job.account == account_a
    assert job.loan_amount_cents == 38_500_000
    assert job.interest_rate_bps == 1050
    assert job.sovs.count() == 1


@pytest.mark.django_db
def test_lender_profile_choices_are_tenant_scoped(client, user_a, account_a, account_b, lender):
    """The other builder's lender profile must not even appear as a choice."""
    with tenant_context(account_b):
        other_profile = LenderProfile.objects_all_accounts.create(account=account_b, lender=lender)
    client.force_login(user_a)

    response = client.post(
        "/jobs/new/",
        {
            "name": "Sneaky", "address": "1 X St", "city": "Cary", "state": "NC",
            "entity_name": "", "lender_profile": other_profile.pk,
            "loan_amount_cents": "100000", "interest_rate_bps": "10", "status": "active",
        },
    )
    assert response.status_code == 200  # form redisplayed with error
    assert not Job.objects_all_accounts.filter(name="Sneaky").exists()


@pytest.mark.django_db
def test_underbilling_math(account_a, lender):
    from core.money import apply_bps
    from jobs.models import SOVLineItem

    job = make_job(account_a, lender)
    with tenant_context(account_a):
        sov = job.sovs.first()
        SOVLineItem.objects.create(
            sov=sov, position=1, description="Framing",
            budget_cents=10_000_000, pct_complete_bps=8_000, previously_drawn_cents=5_000_000,
        )
        SOVLineItem.objects.create(
            sov=sov, position=2, description="Roofing",
            budget_cents=4_000_000, pct_complete_bps=5_000, previously_drawn_cents=2_000_000,
        )
        # (10M×80% − 5M) + (4M×50% − 2M) = 3M + 0
        assert job.underbilling_cents() == 3_000_000
        # daily carry = 3M × 10% / 365
        assert job.daily_carrying_cost_cents() == apply_bps(3_000_000, 1000) // 365
