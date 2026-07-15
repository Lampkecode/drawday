"""Submission lifecycle (F7): submit/email, return taxonomy, resubmit,
fund + waivered-payment side effects, days-to-fund rollups."""

from datetime import date, timedelta

import pytest
from django.core import mail
from django.utils import timezone

from accounts.tenancy import tenant_context
from conftest import make_job
from draws import lifecycle, services
from draws.models import ChecklistItem, Draw, SubmissionLogEntry
from jobs.models import SOVLineItem
from lenders.models import Lender
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment


@pytest.fixture
def ready_draw(account_a, user_a, lender, settings):
    """A draw with a complete (waived) checklist and an assembled package."""
    settings.TASKS_EAGER = True
    install_sample_templates()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.submission_email = "draws@firstpine.example"
    profile.loan_officer_email = "officer@firstpine.example"
    profile.save()
    with tenant_context(account_a):
        SOVLineItem.objects.create(
            sov=job.sovs.first(), position=1, description="Framing", division="Structure",
            budget_cents=10_000_000, pct_complete_bps=6_000, current_request_cents=4_000_000,
        )
        sub = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        SubPayment.objects.create(subcontractor=sub, job=job, amount_cents=1_500_000, paid_date=date(2026, 6, 1))
        draw = services.create_draw(job, user_a)
        for item in draw.checklist_items.all():
            services.transition_item(item, ChecklistItem.Status.WAIVED, user_a, reason="test setup")
        from assembly.assemble import assemble_draw_package

        assemble_draw_package(draw_id=draw.pk, user_id=user_a.pk)
    draw.refresh_from_db()
    assert draw.status == Draw.Status.READY
    return draw


@pytest.mark.django_db
def test_submit_with_email_attaches_package(ready_draw, user_a):
    entry = lifecycle.mark_submitted(
        ready_draw, user_a, method="email", email_package=True
    )
    ready_draw.refresh_from_db()
    assert ready_draw.status == Draw.Status.SUBMITTED
    assert ready_draw.submitted_at is not None
    assert entry.event == SubmissionLogEntry.Event.SUBMITTED
    assert entry.recipient == "draws@firstpine.example"

    assert len(mail.outbox) == 1
    sent = mail.outbox[0]
    assert sent.to == ["draws@firstpine.example"]
    assert sent.cc == ["officer@firstpine.example"]
    assert "Draw 1" in sent.subject  # from the template's subject_template
    name, content, mimetype = sent.attachments[0]
    assert name.endswith(".pdf")
    assert content[:5] == b"%PDF-"


@pytest.mark.django_db
def test_submit_requires_ready_and_package(account_a, user_a, lender):
    install_sample_templates()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_a):
        SOVLineItem.objects.create(
            sov=job.sovs.first(), position=1, description="X",
            budget_cents=1_000_000, current_request_cents=100_000,
        )
        draw = services.create_draw(job, user_a)
    with pytest.raises(lifecycle.LifecycleError, match="Ready"):
        lifecycle.mark_submitted(draw, user_a, method="email")


@pytest.mark.django_db
def test_return_then_resubmit(ready_draw, user_a):
    lifecycle.mark_submitted(ready_draw, user_a, method="portal")
    first_submitted_at = ready_draw.submitted_at

    lifecycle.mark_returned(
        ready_draw, user_a, reason=Draw.ReturnReason.MISSING_WAIVER, note="need Bunn waiver"
    )
    ready_draw.refresh_from_db()
    assert ready_draw.status == Draw.Status.RETURNED
    assert ready_draw.returned_reason == "missing_waiver"

    entry = lifecycle.mark_submitted(ready_draw, user_a, method="portal")
    ready_draw.refresh_from_db()
    assert entry.event == SubmissionLogEntry.Event.RESUBMITTED
    assert ready_draw.status == Draw.Status.SUBMITTED
    assert ready_draw.submitted_at == first_submitted_at  # clock keeps original start
    assert ready_draw.returned_reason == ""

    events = list(ready_draw.submission_log.values_list("event", flat=True))
    assert sorted(events) == ["resubmitted", "returned", "submitted"]


@pytest.mark.django_db
def test_fund_computes_days_and_marks_payments_waivered(ready_draw, user_a):
    lifecycle.mark_submitted(ready_draw, user_a, method="email")
    Draw.objects_all_accounts.filter(pk=ready_draw.pk).update(
        submitted_at=timezone.now() - timedelta(days=6)
    )
    ready_draw.refresh_from_db()

    lifecycle.mark_funded(ready_draw, user_a)
    ready_draw.refresh_from_db()
    assert ready_draw.status == Draw.Status.FUNDED
    assert ready_draw.days_to_fund == 6

    # the waived waiver covered the sub's payment → next draw won't re-chase
    payment = SubPayment.objects_all_accounts.get(job=ready_draw.job)
    assert payment.waivered_in_draw == ready_draw

    rollup = lifecycle.days_to_fund_by_lender(account=ready_draw.account)
    assert rollup == [
        {"lender": "First Pine Bank", "average": 6.0, "count": 1, "best": 6, "worst": 6}
    ]


@pytest.mark.django_db
def test_fund_requires_submitted(ready_draw, user_a):
    with pytest.raises(lifecycle.LifecycleError):
        lifecycle.mark_funded(ready_draw, user_a)


@pytest.mark.django_db
def test_email_method_without_address_fails_cleanly(ready_draw, user_a):
    profile = ready_draw.job.lender_profile
    profile.submission_email = ""
    profile.loan_officer_email = ""
    profile.save()
    with pytest.raises(lifecycle.LifecycleError, match="No submission email"):
        lifecycle.mark_submitted(ready_draw, user_a, method="email", email_package=True)
    ready_draw.refresh_from_db()
    assert ready_draw.status == Draw.Status.READY  # atomic: nothing changed
