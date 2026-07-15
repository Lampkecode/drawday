"""Tenant isolation — the explicit quality-bar tests: a query for account A
must NEVER return account B's rows, and unscoped queries must fail closed."""

import pytest

from accounts.tenancy import TenantScopeError, tenant_context
from conftest import make_job
from jobs.models import Job


@pytest.mark.django_db
def test_tenant_manager_returns_only_current_accounts_rows(account_a, account_b, lender):
    job_a = make_job(account_a, lender, name="A House")
    job_b = make_job(account_b, lender, name="B House")

    with tenant_context(account_a):
        assert list(Job.objects.all()) == [job_a]
        assert not Job.objects.filter(pk=job_b.pk).exists()

    with tenant_context(account_b):
        assert list(Job.objects.all()) == [job_b]
        assert not Job.objects.filter(pk=job_a.pk).exists()


@pytest.mark.django_db
def test_scoped_manager_fails_closed_outside_tenant_context(account_a, lender):
    make_job(account_a, lender)
    with pytest.raises(TenantScopeError):
        list(Job.objects.all())


@pytest.mark.django_db
def test_explicit_cross_tenant_manager_sees_everything(account_a, account_b, lender):
    make_job(account_a, lender)
    make_job(account_b, lender)
    assert Job.objects_all_accounts.count() == 2


@pytest.mark.django_db
def test_save_auto_stamps_current_account(account_a, lender):
    job = make_job(account_a, lender)
    assert job.account == account_a


@pytest.mark.django_db
def test_save_without_context_or_account_raises(lender):
    from lenders.models import LenderProfile

    with pytest.raises(TenantScopeError):
        LenderProfile(lender=lender).save()


@pytest.mark.django_db
def test_view_layer_cross_tenant_404(client, user_a, user_b, account_b, lender):
    """User A must get a 404 (not a leak, not a 500) for account B's job."""
    job_b = make_job(account_b, lender, name="B House")
    client.force_login(user_a)

    assert client.get(f"/jobs/{job_b.pk}/").status_code == 404
    assert client.get(f"/jobs/{job_b.pk}/edit/").status_code == 404

    # And the list never contains the other tenant's data.
    response = client.get("/jobs/")
    assert b"B House" not in response.content
