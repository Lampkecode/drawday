import pytest

from accounts.models import Account, User


@pytest.fixture(autouse=True)
def _test_friendly_settings(settings):
    """Neutralize prod-only behaviors under CI's DEBUG=false: the HTTPS
    redirect would turn every expected 302-to-login into a 301-to-https,
    and manifest static storage requires a collectstatic run."""
    settings.SECURE_SSL_REDIRECT = False
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
from accounts.tenancy import tenant_context
from jobs.models import SOV, Job
from lenders.models import Lender, LenderProfile


@pytest.fixture
def account_a(db):
    return Account.objects.create(name="Builder A")


@pytest.fixture
def account_b(db):
    return Account.objects.create(name="Builder B")


@pytest.fixture
def lender(db):
    return Lender.objects.create(name="Test Bank", region="Test")


def make_job(account, lender, name="Test Job", loan=50_000_000):
    """Create a job (with profile + empty SOV) inside the account's tenant context."""
    with tenant_context(account):
        profile = LenderProfile.objects_all_accounts.create(account=account, lender=lender)
        job = Job.objects.create(
            name=name,
            address="123 Main St",
            city="Raleigh",
            lender_profile=profile,
            loan_amount_cents=loan,
            interest_rate_bps=1000,
        )
        SOV.objects.create(job=job)
        return job


@pytest.fixture
def user_a(account_a):
    return User.objects.create_user(
        email="a@example.com", password="pw-for-tests-1", account=account_a, name="User A"
    )


@pytest.fixture
def user_b(account_b):
    return User.objects.create_user(
        email="b@example.com", password="pw-for-tests-1", account=account_b, name="User B"
    )
