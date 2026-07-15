"""Bank-format request flow: builder uploads the bank's paperwork →
admin builds from it in the studio → requester gets notified."""

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import User
from lenders.models import LenderFormatTemplate, TemplateRequest
from lenders.services import install_sample_templates


def _pdf_file(name="old-draw-package.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 fake bank paperwork", content_type="application/pdf")


def _xlsx_file(name="budget-form.xlsx"):
    return SimpleUploadedFile(
        name, b"PK\x03\x04 fake spreadsheet bytes",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@pytest.fixture
def staff(db):
    return User.objects.create_superuser(email="staff@drawday.local", password="pw-for-tests-1")


@pytest.mark.django_db
def test_builder_submits_request_with_mixed_files(client, user_a, account_a):
    client.force_login(user_a)
    response = client.post(
        "/banks/requests/",
        {
            "lender_name": "Truist — builder division",
            "loan_officer_contact": "Pat Greer, pgreer@truist.example",
            "notes": "They want photos referenced by line number.",
            "files": [_pdf_file(), _xlsx_file()],
        },
    )
    assert response.status_code == 302
    request_row = TemplateRequest.objects_all_accounts.get()
    assert request_row.account == account_a
    assert request_row.status == TemplateRequest.Status.NEW
    docs = list(request_row.documents.all())
    assert {d.original_name for d in docs} == {"old-draw-package.pdf", "budget-form.xlsx"}
    assert docs[0].account == account_a

    # visible on the builder's own request list
    page = client.get("/banks/requests/")
    assert b"Truist" in page.content
    assert b"awaiting review" in page.content


@pytest.mark.django_db
def test_exe_rejected_even_for_template_sources(client, user_a):
    client.force_login(user_a)
    response = client.post(
        "/banks/requests/",
        {
            "lender_name": "Sketchy Bank",
            "files": [SimpleUploadedFile("form.exe", b"MZ\x90", content_type="application/octet-stream")],
        },
    )
    assert response.status_code == 200 or response.status_code == 302
    assert TemplateRequest.objects_all_accounts.count() == 0  # request rolled back


@pytest.mark.django_db
def test_cross_tenant_requests_invisible(client, user_a, user_b, account_b):
    from django.test import Client

    # separate browser sessions — flash messages must not cross either
    client_b = Client()
    client_b.force_login(user_b)
    client_b.post("/banks/requests/", {"lender_name": "B Secret Bank", "files": [_pdf_file()]})

    client.force_login(user_a)
    page = client.get("/banks/requests/")
    assert b"Secret Bank" not in page.content
    # and the row itself is tenant-scoped
    assert TemplateRequest.objects_all_accounts.get().account == account_b


@pytest.mark.django_db
def test_admin_flow_start_template_and_mark_ready(client, user_a, staff):
    install_sample_templates()
    client.force_login(user_a)
    client.post(
        "/banks/requests/",
        {"lender_name": "Pinnacle Financial", "files": [_pdf_file()]},
    )
    request_row = TemplateRequest.objects_all_accounts.get()

    client.force_login(staff)
    # queue shows it
    index = client.get("/ops/studio/")
    assert b"Pinnacle Financial" in index.content

    # staff can open the builder's uploaded source file (cross-tenant, staff-only path)
    doc = request_row.documents.first()
    assert client.get(f"/documents/{doc.pk}/download/").status_code == 200

    # start a template from the request (clones First Pine skeleton)
    response = client.post(
        f"/ops/studio/requests/{request_row.pk}/",
        {"action": "start", "template_name": "Residential Draw", "clone_from": ""},
    )
    assert response.status_code == 302
    request_row.refresh_from_db()
    assert request_row.status == TemplateRequest.Status.IN_PROGRESS
    template = request_row.template
    assert template.lender.name == "Pinnacle Financial"
    assert template.active_version is not None
    assert "Pinnacle Financial" in template.active_version.spec["meta"]["display_name"]

    # mark ready → requester emailed, status flips
    response = client.post(f"/ops/studio/requests/{request_row.pk}/", {"action": "ready"})
    assert response.status_code == 302
    request_row.refresh_from_db()
    assert request_row.status == TemplateRequest.Status.READY
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["a@example.com"]
    assert "Pinnacle Financial" in mail.outbox[0].subject

    # builder sees it ready, and the new lender appears in the PDF template list
    client.force_login(user_a)
    page = client.get("/banks/requests/")
    assert b"Ready to use" in page.content
    assert LenderFormatTemplate.objects.filter(lender__name="Pinnacle Financial").exists()


@pytest.mark.django_db
def test_mark_ready_requires_template(client, user_a, staff):
    client.force_login(user_a)
    client.post("/banks/requests/", {"lender_name": "No Template Bank", "files": [_pdf_file()]})
    request_row = TemplateRequest.objects_all_accounts.get()
    client.force_login(staff)
    client.post(f"/ops/studio/requests/{request_row.pk}/", {"action": "ready"})
    request_row.refresh_from_db()
    assert request_row.status == TemplateRequest.Status.NEW  # unchanged
    assert len(mail.outbox) == 0
