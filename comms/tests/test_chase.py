"""Chase engine: cadence, quiet hours, opt-out, flagging."""

from datetime import date, timedelta

import pytest
from django.utils import timezone

from accounts.tenancy import tenant_context
from comms import services
from comms.models import Message
from conftest import make_job
from draws import services as draw_services
from draws.models import ChecklistItem
from lenders.models import Lender
from lenders.services import install_sample_templates
from subs.models import Subcontractor, SubPayment, Waiver


@pytest.fixture
def waiver_item(account_a, user_a, lender):
    install_sample_templates()
    account_a.twilio_number = "+15550109999"
    account_a.save()
    job = make_job(account_a, lender)
    profile = job.lender_profile
    profile.lender = Lender.objects.get(name="First Pine Bank")
    profile.save()
    with tenant_context(account_a):
        sub = Subcontractor.objects.create(name="Ramirez Framing", trade="Framing", phone="+19195550000")
        SubPayment.objects.create(subcontractor=sub, job=job, amount_cents=1_500_000, paid_date=date(2026, 6, 1))
        draw = draw_services.create_draw(job, user_a)
    return draw.checklist_items.get(type=ChecklistItem.Type.LIEN_WAIVER)


def _noon(account):  # inside quiet-hours window regardless of timezone details
    now = timezone.now()
    return now.replace(hour=16, minute=0)  # 16:00 UTC = 11am/12pm Eastern


@pytest.mark.django_db
def test_day0_send_creates_message_waiver_and_requested_state(waiver_item, user_a):
    message = services.send_waiver_link(waiver_item, user=user_a)

    assert message.status == Message.Status.SENT
    assert message.external_sid.startswith("FAKE-")
    assert "/sign/" in message.body
    assert "Reply STOP" in message.body

    waiver_item.refresh_from_db()
    assert waiver_item.status == ChecklistItem.Status.REQUESTED
    assert waiver_item.chase_attempts == 1

    waiver = waiver_item.waiver
    assert waiver.status == Waiver.Status.SENT
    assert waiver.form_data["amount"] == "$15,000.00"
    assert waiver.form_data["through_date"] == "2026-06-01"


@pytest.mark.django_db
def test_sweep_respects_cadence(waiver_item, user_a):
    services.send_waiver_link(waiver_item, user=user_a)
    waiver_item.refresh_from_db()

    # Anchor "now" and set last-chase relative to IT — otherwise the test
    # is time-of-day flaky (16:00-UTC anchor vs a real-clock timestamp).
    sweep_now = _noon(waiver_item.account)

    # Not due yet (day +2 not reached)
    sent, flagged, _ = services.run_chase_sweep(now=sweep_now)
    assert (sent, flagged) == (0, 0)

    # 2 days later → second send
    waiver_item.chase_last_at = sweep_now - timedelta(days=2, minutes=1)
    waiver_item.save()
    sent, flagged, _ = services.run_chase_sweep(now=sweep_now)
    assert sent == 1
    waiver_item.refresh_from_db()
    assert waiver_item.chase_attempts == 2

    # +2 more days → third (final) send
    waiver_item.chase_last_at = sweep_now - timedelta(days=2, minutes=1)
    waiver_item.save()
    sent, _, _ = services.run_chase_sweep(now=sweep_now)
    assert sent == 1
    waiver_item.refresh_from_db()
    assert waiver_item.chase_attempts == 3

    # cadence exhausted → flagged for a phone call, no more texts
    sent, flagged, _ = services.run_chase_sweep(now=_noon(waiver_item.account))
    assert (sent, flagged) == (0, 1)
    waiver_item.refresh_from_db()
    assert waiver_item.chase_flagged


@pytest.mark.django_db
def test_sweep_defers_outside_quiet_hours(waiver_item, user_a):
    services.send_waiver_link(waiver_item, user=user_a)
    ChecklistItem.objects_all_accounts.filter(pk=waiver_item.pk).update(
        chase_last_at=timezone.now() - timedelta(days=3)
    )
    night = timezone.now().replace(hour=7, minute=0)  # 07:00 UTC = 2-3am Eastern
    sent, _, skipped = services.run_chase_sweep(now=night)
    assert sent == 0
    assert skipped == 1


@pytest.mark.django_db
def test_opt_out_blocks_sends(waiver_item, user_a):
    sub = waiver_item.subcontractor
    sub.sms_opt_out = True
    sub.save()
    with pytest.raises(ValueError, match="opted out"):
        services.send_waiver_link(waiver_item, user=user_a)


@pytest.mark.django_db
def test_inbound_stop_records_opt_out(waiver_item):
    account = waiver_item.account
    message = services.process_inbound(
        from_number=waiver_item.subcontractor.phone,
        to_number=account.twilio_number,
        body="STOP",
        media=[],
    )
    assert message is not None
    waiver_item.subcontractor.refresh_from_db()
    assert waiver_item.subcontractor.sms_opt_out
    assert waiver_item.subcontractor.sms_opt_out_at is not None
