"""Phase 6 security pass: RLS (Postgres only — runs in CI), impersonation
audit, document isolation, and header hardening."""

import pytest
from django.db import connection

from accounts.models import AuditLog, User
from accounts.tenancy import tenant_context
from conftest import make_job
from jobs.models import Job

postgres_only = pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="RLS is a Postgres feature; exercised in CI/deploy environments",
)


@postgres_only
@pytest.mark.django_db
def test_rls_blocks_cross_tenant_even_with_unscoped_manager(account_a, account_b, lender):
    # Policies were installed by the post_migrate hook at test-DB creation;
    # re-running ensure_rls() here would ALTER TABLE mid-transaction after
    # inserts, which Postgres rejects (pending trigger events).
    from accounts.rls import set_connection_account

    job_a = make_job(account_a, lender, name="A House")
    make_job(account_b, lender, name="B House")

    set_connection_account(account_a.pk)
    try:
        # Even the deliberate cross-tenant manager can't see B while the
        # connection is bound to A — the database itself filters.
        names = set(Job.objects_all_accounts.values_list("name", flat=True))
        assert names == {"A House"}
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM jobs_job")
            assert cursor.fetchone()[0] == 1
    finally:
        set_connection_account(None)

    # unbound connection (admin/ops/migrations): everything visible again
    assert Job.objects_all_accounts.count() == 2
    assert job_a in Job.objects_all_accounts.all()


@postgres_only
@pytest.mark.django_db
def test_rls_policies_exist_for_every_tenant_table(db):
    from accounts.rls import POLICY, ensure_rls, tenant_tables

    ensure_rls()
    with connection.cursor() as cursor:
        cursor.execute("SELECT tablename FROM pg_policies WHERE policyname = %s", [POLICY])
        covered = {row[0] for row in cursor.fetchall()}
    assert set(tenant_tables()) <= covered


@pytest.mark.django_db
def test_impersonation_is_audited(client, account_a, user_a):
    staff = User.objects.create_superuser(email="root@drawday.local", password="pw-for-tests-1")
    client.force_login(staff)

    response = client.post("/hijack/acquire/", {"user_pk": user_a.pk})
    assert response.status_code in (302, 200)
    entry = AuditLog.objects_all_accounts.get(verb="impersonation.started")
    assert entry.account == account_a
    assert entry.detail["hijacked_email"] == "a@example.com"

    # while impersonating, tenant pages work as the hijacked user
    assert client.get("/jobs/").status_code == 200

    response = client.post("/hijack/release/")
    assert AuditLog.objects_all_accounts.filter(verb="impersonation.ended").exists()


@pytest.mark.django_db
def test_document_download_cross_tenant_404(client, user_a, account_b, lender):
    from django.core.files.base import ContentFile

    from documents.models import Document

    job_b = make_job(account_b, lender)
    with tenant_context(account_b):
        document = Document(
            account=account_b, original_name="secret.pdf",
            content_type="application/pdf", size=4, sha256="x", job=job_b,
        )
        document.file.save("secret.pdf", ContentFile(b"%PDF"), save=False)
        document.save()

    client.force_login(user_a)
    assert client.get(f"/documents/{document.pk}/download/").status_code == 404


@pytest.mark.django_db
def test_anonymous_gets_nothing(client, account_a, lender):
    job = make_job(account_a, lender)
    for url in [f"/jobs/{job.pk}/", "/jobs/", "/", "/comms/triage/", "/documents/1/download/"]:
        response = client.get(url)
        assert response.status_code in (301, 302), url
        assert "/login/" in response["Location"]


@pytest.mark.django_db
def test_ops_pages_staff_only(client, user_a):
    client.force_login(user_a)  # tenant user, not staff
    for url in ["/ops/health/", "/ops/studio/"]:
        response = client.get(url)
        assert response.status_code in (302, 403), url
