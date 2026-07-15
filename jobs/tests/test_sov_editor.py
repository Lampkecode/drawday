import pytest

from accounts.tenancy import tenant_context
from conftest import make_job
from jobs.models import SOVLineItem, SOVLineItemChange


def _line(job, account, **overrides):
    with tenant_context(account):
        sov = job.sovs.first()
        defaults = dict(
            sov=sov,
            position=1,
            description="Framing",
            budget_cents=10_000_000,
            pct_complete_bps=0,
            previously_drawn_cents=0,
            current_request_cents=0,
        )
        defaults.update(overrides)
        return SOVLineItem.objects.create(**defaults)


@pytest.mark.django_db
def test_editor_saves_edits_and_audits(client, user_a, account_a, lender):
    job = make_job(account_a, lender)
    line = _line(job, account_a)
    client.force_login(user_a)

    response = client.post(
        f"/jobs/{job.pk}/sov/",
        {
            f"line-{line.pk}-description": "Framing labor",
            f"line-{line.pk}-division": "Wood",
            f"line-{line.pk}-budget": "105,000",
            f"line-{line.pk}-pct": "40",
            f"line-{line.pk}-drawn": "0",
            f"line-{line.pk}-request": "42,000",
            "new-0-description": "Roofing",
            "new-0-budget": "38,500",
            "reason": "initial buildout",
        },
    )
    assert response.status_code == 302
    line.refresh_from_db()
    assert line.description == "Framing labor"
    assert line.budget_cents == 10_500_000
    assert line.pct_complete_bps == 4_000
    assert line.current_request_cents == 4_200_000

    roofing = SOVLineItem.objects_all_accounts.get(description="Roofing")
    assert roofing.budget_cents == 3_850_000
    assert roofing.account == account_a
    assert roofing.position == 2

    changes = SOVLineItemChange.objects_all_accounts.filter(account=account_a)
    assert changes.filter(field="budget", reason="initial buildout").exists()
    assert changes.filter(field="created").exists()


@pytest.mark.django_db
def test_editor_rejects_overdraw(client, user_a, account_a, lender):
    job = make_job(account_a, lender)
    line = _line(job, account_a, previously_drawn_cents=6_000_000)
    client.force_login(user_a)

    response = client.post(
        f"/jobs/{job.pk}/sov/",
        {
            f"line-{line.pk}-description": "Framing",
            f"line-{line.pk}-budget": "100,000",
            f"line-{line.pk}-pct": "60",
            f"line-{line.pk}-drawn": "60,000",
            f"line-{line.pk}-request": "50,000",  # 60k + 50k > 100k
        },
    )
    assert response.status_code == 200  # redisplayed with errors
    assert b"exceeds budget" in response.content
    line.refresh_from_db()
    assert line.current_request_cents == 0  # nothing saved


@pytest.mark.django_db
def test_editor_delete_row(client, user_a, account_a, lender):
    job = make_job(account_a, lender)
    line = _line(job, account_a)
    client.force_login(user_a)

    response = client.post(
        f"/jobs/{job.pk}/sov/",
        {f"line-{line.pk}-delete": "on"},
    )
    assert response.status_code == 302
    assert not SOVLineItem.objects_all_accounts.filter(pk=line.pk).exists()


@pytest.mark.django_db
def test_editor_cross_tenant_404(client, user_a, account_b, lender):
    job_b = make_job(account_b, lender)
    client.force_login(user_a)
    assert client.get(f"/jobs/{job_b.pk}/sov/").status_code == 404


@pytest.mark.django_db
def test_csv_import_and_guard(client, user_a, account_a, lender):
    job = make_job(account_a, lender)
    client.force_login(user_a)

    csv_body = (
        "Description,Division,Budget\n"
        'Permits & fees,General,"$9,500"\n'
        "Site work,Sitework,14200\n"
    )
    from io import BytesIO

    response = client.post(
        f"/jobs/{job.pk}/sov/import/",
        {"file": BytesIO(csv_body.encode())},
    )
    assert response.status_code == 302
    with tenant_context(account_a):
        lines = list(job.sovs.first().line_items.all())
    assert [(line.description, line.budget_cents) for line in lines] == [
        ("Permits & fees", 950_000),
        ("Site work", 1_420_000),
    ]

    # Now add draw activity and confirm re-import is blocked
    with tenant_context(account_a):
        line = lines[0]
        line.previously_drawn_cents = 100_000
        line.save()
    response = client.post(
        f"/jobs/{job.pk}/sov/import/",
        {"file": BytesIO(csv_body.encode())},
    )
    assert response.status_code == 200
    assert b"draw activity" in response.content


@pytest.mark.django_db
def test_package_pdf_download(client, user_a, account_a, lender):
    from lenders.services import install_sample_templates

    install_sample_templates()
    from lenders.models import TemplateVersion

    job = make_job(account_a, lender)
    _line(job, account_a, pct_complete_bps=5_000, current_request_cents=5_000_000)
    client.force_login(user_a)

    for tv in TemplateVersion.objects.filter(is_active=True):
        response = client.get(f"/jobs/{job.pk}/package.pdf?tv={tv.pk}")
        assert response.status_code == 200
        content = b"".join(response.streaming_content)
        assert content.startswith(b"%PDF")


@pytest.mark.django_db
def test_package_pdf_cross_tenant_404(client, user_a, account_b, lender):
    from lenders.services import install_sample_templates

    versions = install_sample_templates()
    job_b = make_job(account_b, lender)
    client.force_login(user_a)
    response = client.get(f"/jobs/{job_b.pk}/package.pdf?tv={versions[0].pk}")
    assert response.status_code == 404
