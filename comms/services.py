"""Chase engine (F4) + e-sign envelope creation (F5) + inbound processing.

Chase cadence (per-account config, default day 0 / +2 / +4, then flag for
a phone call) with account-local quiet hours and STOP opt-out respect.
run_chase_sweep() is the periodic entry point: a management command / ops
button locally, a procrastinate periodic task in deployment.
"""

import logging
import zoneinfo
from datetime import timedelta

from django.conf import settings as django_settings
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db.models import Max, Sum
from django.urls import reverse
from django.utils import timezone

from accounts.models import audit
from core import money
from draws.models import ChecklistItem
from subs.models import SubPayment, Waiver

from .models import Message
from .transports import get_transport

logger = logging.getLogger("drawday.chase")

DEFAULT_CHASE = {"days": [0, 2, 4], "quiet_start_hour": 8, "quiet_end_hour": 20}
SIGN_TOKEN_MAX_AGE = 14 * 24 * 3600  # links are short-lived and single-purpose
_signer = TimestampSigner(salt="drawday.waiver.sign")


def chase_config(account):
    return {**DEFAULT_CHASE, **account.settings.get("chase", {})}


def within_quiet_hours(account, now=None):
    """True when it's OK to text (i.e. we're inside the allowed window)."""
    config = chase_config(account)
    tz = zoneinfo.ZoneInfo(account.timezone or "America/New_York")
    local = (now or timezone.now()).astimezone(tz)
    return config["quiet_start_hour"] <= local.hour < config["quiet_end_hour"]


def sign_token(waiver):
    return _signer.sign(f"waiver:{waiver.pk}")


def resolve_sign_token(token):
    try:
        value = _signer.unsign(token, max_age=SIGN_TOKEN_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not value.startswith("waiver:"):
        return None
    return Waiver.objects_all_accounts.filter(pk=value.removeprefix("waiver:")).first()


def build_waiver(item, waiver_type):
    """Create (or retype) the waiver envelope for a checklist item,
    pre-filling the statutory fields from payment ground truth."""
    sub = item.subcontractor
    job = item.draw.job
    payments = SubPayment.objects_all_accounts.filter(
        job=job, subcontractor=sub, waivered_in_draw__isnull=True
    )
    totals = payments.aggregate(total=Sum("amount_cents"), through=Max("paid_date"))
    form_data = {
        "job_name": job.name,
        "job_address": job.address,
        "job_city": job.city,
        "entity_name": job.entity_name or job.account.name,
        "sub_name": sub.name,
        "sub_trade": sub.trade,
        "amount": money.cents_to_display(totals["total"] or 0),
        "through_date": str(totals["through"] or timezone.localdate()),
    }
    waiver, _created = Waiver.objects_all_accounts.update_or_create(
        checklist_item=item,
        defaults=dict(
            account=item.account,
            subcontractor=sub,
            type=waiver_type,
            form_data=form_data,
        ),
    )
    return waiver


def send_waiver_link(item, user=None, base_url=""):
    """Day-0 (or manual re-) send of the e-sign SMS. Returns the Message."""
    sub = item.subcontractor
    account = item.account
    if sub is None or not sub.phone:
        raise ValueError("This requirement has no subcontractor phone to text.")
    if sub.sms_opt_out:
        raise ValueError(f"{sub.name} has opted out of texts (STOP) — call instead.")
    if sub.funds_hold:
        raise ValueError(
            f"{sub.name} has a lien-upon-funds hold — resolve the notice with your "
            "attorney before requesting waivers or releasing payment (NC G.S. 44A-20)."
        )

    waiver = getattr(item, "waiver", None)
    if waiver is None:
        from draws.services import draw_is_final

        default_type = (
            Waiver.Type.CONDITIONAL_FINAL
            if draw_is_final(item.draw)
            else Waiver.Type.CONDITIONAL_PROGRESS
        )
        waiver = build_waiver(item, default_type)

    path = reverse("waiver_sign", kwargs={"token": sign_token(waiver)})
    url = f"{base_url or django_settings.PUBLIC_BASE_URL}{path}"
    body = (
        f"{account.name}: lien waiver for {item.draw.job.name} is ready to sign "
        f"({waiver.form_data.get('amount', '')}). Sign on your phone: {url}\n"
        "Reply STOP to opt out."
    )
    message = Message.objects_all_accounts.create(
        account=account,
        direction=Message.Direction.OUT,
        to_number=sub.phone,
        from_number=account.twilio_number or django_settings.DEFAULT_SMS_FROM,
        body=body,
        subcontractor=sub,
        checklist_item=item,
        draw=item.draw,
    )
    get_transport().send(message)

    if waiver.status == Waiver.Status.DRAFT:
        waiver.status = Waiver.Status.SENT
        waiver.save(update_fields=["status"])
    now = timezone.now()
    item.chase_attempts += 1
    item.chase_last_at = now
    if item.status == ChecklistItem.Status.MISSING:
        item.status = ChecklistItem.Status.REQUESTED
    item.save(update_fields=["chase_attempts", "chase_last_at", "status"])
    audit(
        "chase.sent",
        actor=user,
        target=item,
        detail={"attempt": item.chase_attempts, "to": sub.phone},
        account=account,
    )
    return message


def chaseable_items(account=None):
    queryset = ChecklistItem.objects_all_accounts.filter(
        type=ChecklistItem.Type.LIEN_WAIVER,
        status=ChecklistItem.Status.REQUESTED,
        subcontractor__isnull=False,
        subcontractor__sms_opt_out=False,
        subcontractor__funds_hold=False,
        chase_flagged=False,
        draw__status__in=["draft", "assembling"],
    ).select_related("subcontractor", "draw__job", "account")
    if account is not None:
        queryset = queryset.filter(account=account)
    return queryset


def run_chase_sweep(now=None):
    """Send every due follow-up; flag items that exhausted the cadence.

    Returns (sent, flagged, skipped_quiet) counts for the ops page.
    """
    now = now or timezone.now()
    sent = flagged = skipped_quiet = 0
    for item in chaseable_items():
        config = chase_config(item.account)
        days = config["days"]
        if item.chase_attempts >= len(days):
            item.chase_flagged = True
            item.save(update_fields=["chase_flagged"])
            audit("chase.flagged_for_call", target=item, account=item.account,
                  detail={"attempts": item.chase_attempts})
            flagged += 1
            continue
        if item.chase_attempts == 0:
            continue  # day-0 sends are user-initiated from the draw page
        gap_days = days[item.chase_attempts] - days[item.chase_attempts - 1]
        due_at = item.chase_last_at + timedelta(days=gap_days)
        if now < due_at:
            continue
        if not within_quiet_hours(item.account, now):
            skipped_quiet += 1
            continue
        try:
            send_waiver_link(item)
            sent += 1
        except ValueError as exc:
            logger.warning("chase skipped for item %s: %s", item.pk, exc)
    return sent, flagged, skipped_quiet


# ── inbound ──────────────────────────────────────────────────────────────

STOP_WORDS = {"stop", "stopall", "unsubscribe", "cancel", "end", "quit"}


def process_inbound(*, from_number, to_number, body, media, fetch=None):
    """Transport-agnostic inbound handler (Twilio webhook and the dev
    fake_inbound_sms command both call this).

    media: list of {"url": ..., "content_type": ...}
    fetch: callable(url) -> bytes (Twilio-authenticated in production).
    Returns the stored Message or None when no account matches.
    """
    from accounts.models import Account
    from documents.services import store_document
    from subs.models import Subcontractor

    account = Account.objects.filter(twilio_number=to_number).first()
    if account is None:
        logger.warning("inbound SMS to unknown number %s", to_number)
        return None

    sub = Subcontractor.objects_all_accounts.filter(
        account=account, phone=from_number
    ).first()

    message = Message.objects_all_accounts.create(
        account=account,
        direction=Message.Direction.IN,
        channel="mms" if media else "sms",
        to_number=to_number,
        from_number=from_number,
        body=body or "",
        status=Message.Status.RECEIVED,
        subcontractor=sub,
    )

    # STOP compliance: record the opt-out (Twilio also blocks at the carrier
    # level for standard STOP keywords — this keeps our own record + UI state).
    if (body or "").strip().lower() in STOP_WORDS:
        if sub:
            sub.sms_opt_out = True
            sub.sms_opt_out_at = timezone.now()
            sub.save(update_fields=["sms_opt_out", "sms_opt_out_at"])
            audit("sms.opt_out", target=sub, account=account, detail={"body": body})
        return message

    if not media:
        return message

    draw, item = _match_photo_target(account, sub, body or "")
    class _Incoming:
        def __init__(self, name, content_type, data):
            self.name = name
            self.content_type = content_type
            self._data = data

        def read(self):
            return self._data

    stored_refs = []
    for entry in media:
        data = fetch(entry["url"]) if fetch else None
        if data is None:
            logger.warning("no fetcher for inbound media %s", entry["url"])
            continue
        incoming = _Incoming(
            entry.get("name") or f"photo-from-{from_number[-4:]}.jpg",
            entry.get("content_type", ""),
            data,
        )
        try:
            document = store_document(
                uploaded_file=incoming,
                source="sms",
                account=account,
                draw=draw,
                checklist_item=item,
                job=draw.job if draw else None,
                caption=(body or "")[:200],
            )
        except Exception as exc:
            logger.error("inbound media rejected: %s", exc)
            continue
        stored_refs.append({"url": entry["url"], "document_id": document.pk})

    message.media = stored_refs
    message.draw = draw
    message.checklist_item = item
    message.needs_triage = bool(stored_refs) and draw is None
    message.save(update_fields=["media", "draw", "checklist_item", "needs_triage"])
    if item and stored_refs and item.status in (
        ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED
    ):
        item.status = ChecklistItem.Status.RECEIVED
        item.save(update_fields=["status"])
    return message


def _match_photo_target(account, sub, body):
    """Keyword ("JOB12") first, then reply-context: the one open draw where
    this sub has an outstanding item. Unmatched → triage, never lost."""
    import re

    from draws.models import Draw
    from jobs.models import Job

    open_statuses = [Draw.Status.DRAFT, Draw.Status.ASSEMBLING]
    match = re.search(r"\bjob\s*(\d+)\b", body, re.IGNORECASE)
    if match:
        job = Job.objects_all_accounts.filter(account=account, pk=match.group(1)).first()
        if job:
            draw = job.draws.filter(status__in=open_statuses).order_by("-number").first()
            if draw:
                return draw, _open_photo_item(draw)

    if sub is not None:
        draws = list(
            Draw.objects_all_accounts.filter(
                account=account,
                status__in=open_statuses,
                checklist_items__subcontractor=sub,
            ).distinct()
        )
        if len(draws) == 1:
            return draws[0], _open_photo_item(draws[0])

    open_draws = list(Draw.objects_all_accounts.filter(account=account, status__in=open_statuses))
    if len(open_draws) == 1:
        return open_draws[0], _open_photo_item(open_draws[0])
    return None, None


def _open_photo_item(draw):
    return (
        draw.checklist_items.filter(
            type=ChecklistItem.Type.PHOTO,
            status__in=[ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED],
        )
        .order_by("position")
        .first()
    )
