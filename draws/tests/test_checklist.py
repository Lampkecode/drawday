"""Checklist generation rules — the F3 quality-bar tests."""

from datetime import date

import pytest

from accounts.tenancy import tenant_context
from conftest import make_job
from draws import services
from draws.models import ChecklistItem
from jobs.models import SOVLineItem
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment


@pytest.fixture
def job(account_a, lender):
    install_sample_templates()
    job = make_job(account_a, lender)
    # attach the job's lender to a template: point the job's lender_profile
    # lender at First Pine (which has a template installed)
    from lenders.models import Lender

    first_pine = Lender.objects.get(name="First Pine Bank")
    profile = job.lender_profile
    profile.lender = first_pine
    profile.save()
    return job


def _sov_lines(job, account):
    with tenant_context(account):
        sov = job.sovs.first()
        framing = SOVLineItem.objects.create(
            sov=sov, position=1, description="Framing", division="Structure",
            budget_cents=10_000_000, pct_complete_bps=6_000,
            previously_drawn_cents=2_000_000, current_request_cents=4_000_000,
        )
        roofing = SOVLineItem.objects.create(
            sov=sov, position=2, description="Roofing", division="Exterior",
            budget_cents=5_000_000, pct_complete_bps=0,
        )
        return framing, roofing


@pytest.mark.django_db
def test_checklist_rules(job, account_a, user_a):
    framing, roofing = _sov_lines(job, account_a)
    with tenant_context(account_a):
        framer = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        # plumber exists but has no unwaivered payments → no waiver item
        Subcontractor.objects.create(name="Bunn Plumbing", trade="Plumbing", phone="+19195550001")
        SubPayment.objects.create(subcontractor=framer, job=job, amount_cents=1_500_000, paid_date=date(2026, 6, 1))
        old_draw = services.create_draw(job, user_a)

    items = list(old_draw.checklist_items.all())
    by_type = {}
    for item in items:
        by_type.setdefault(item.type, []).append(item)

    # 1 waiver for the framer (unwaivered payment), none for the plumber (no payment)
    assert len(by_type[ChecklistItem.Type.LIEN_WAIVER]) == 1
    assert by_type[ChecklistItem.Type.LIEN_WAIVER][0].subcontractor == framer
    # 1 invoice for the framing line (request > 0), none for roofing (no request)
    assert len(by_type[ChecklistItem.Type.INVOICE]) == 1
    assert by_type[ChecklistItem.Type.INVOICE][0].line_item == framing
    # photos per requested division: only Structure has a request
    assert [i.title for i in by_type[ChecklistItem.Type.PHOTO]] == ["Progress photos — Structure"]


@pytest.mark.django_db
def test_regenerate_adds_without_duplicating(job, account_a, user_a):
    framing, roofing = _sov_lines(job, account_a)
    with tenant_context(account_a):
        draw = services.create_draw(job, user_a)
        count_before = draw.checklist_items.count()

        # nothing changed → nothing added
        assert services.generate_checklist(draw) == []
        assert draw.checklist_items.count() == count_before

        # new requested line → exactly one new invoice item + one photo division
        roofing.current_request_cents = 1_000_000
        roofing.save()
        created = services.generate_checklist(draw)
        assert {c.title for c in created} == {"Invoice — Roofing", "Progress photos — Exterior"}


@pytest.mark.django_db
def test_template_extras_generate_items(account_a, user_a, lender):
    install_sample_templates()
    job = make_job(account_a, lender)
    from lenders.models import Lender

    blue_ridge = Lender.objects.get(name="Blue Ridge Savings")
    profile = job.lender_profile
    profile.lender = blue_ridge
    profile.save()
    with tenant_context(account_a):
        draw = services.create_draw(job, user_a)
    inspections = draw.checklist_items.filter(type=ChecklistItem.Type.INSPECTION_REPORT)
    assert inspections.count() == 1
    assert inspections.first().title == "Third-party inspection report"


@pytest.mark.django_db
def test_one_open_draw_per_job(job, account_a, user_a):
    with tenant_context(account_a):
        services.create_draw(job, user_a)
        with pytest.raises(services.DrawError, match="open draw"):
            services.create_draw(job, user_a)


@pytest.mark.django_db
def test_waive_requires_reason_and_logs(job, account_a, user_a):
    _sov_lines(job, account_a)
    with tenant_context(account_a):
        draw = services.create_draw(job, user_a)
        item = draw.checklist_items.first()
        with pytest.raises(services.DrawError, match="reason"):
            services.transition_item(item, ChecklistItem.Status.WAIVED, user_a)
        services.transition_item(item, ChecklistItem.Status.WAIVED, user_a, reason="bank confirmed n/a")
        item.refresh_from_db()
        assert item.status == ChecklistItem.Status.WAIVED
        assert item.waive_reason == "bank confirmed n/a"

        from accounts.models import AuditLog

        assert AuditLog.objects.filter(verb="checklist.transition").exists()


@pytest.mark.django_db
def test_invalid_transition_rejected(job, account_a, user_a):
    _sov_lines(job, account_a)
    with tenant_context(account_a):
        draw = services.create_draw(job, user_a)
        item = draw.checklist_items.first()
        services.transition_item(item, ChecklistItem.Status.APPROVED, user_a)
        with pytest.raises(services.DrawError):
            services.transition_item(item, ChecklistItem.Status.RECEIVED, user_a)
