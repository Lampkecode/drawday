"""Draw submission lifecycle (F7): submit → returned/funded, with the
submission log that powers days-to-fund.

Kept separate from services.py (checklist engine) — this file is about
what happens after the package is assembled.
"""

from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from accounts.models import audit
from subs.models import SubPayment

from .models import ChecklistItem, Draw, SubmissionLogEntry


class LifecycleError(ValueError):
    pass


def _log(draw, event, *, user=None, method="", recipient="", package=None,
         reason="", note="", occurred_at=None):
    return SubmissionLogEntry.objects_all_accounts.create(
        account=draw.account,
        draw=draw,
        event=event,
        method=method,
        recipient=recipient,
        package=package,
        reason=reason,
        note=note[:300],
        occurred_at=occurred_at or timezone.now(),
        created_by=user,
    )


def _format_subject(template, draw):
    """Tiny, safe placeholder expansion for delivery.subject_template."""
    job = draw.job
    replacements = {
        "{draw.number}": str(draw.number),
        "{job.name}": job.name,
        "{job.address}": job.address,
    }
    subject = template or "Draw {draw.number} — {job.address}"
    for key, value in replacements.items():
        subject = subject.replace(key, value)
    return subject


def send_submission_email(draw, package, user=None):
    """Email the package PDF to the lender's submissions address."""
    profile = draw.job.lender_profile
    recipient = profile.submission_email or profile.loan_officer_email
    if not recipient:
        raise LifecycleError(
            "No submission email on the lender profile — add one or submit by portal/print."
        )
    spec = draw.template_version.spec if draw.template_version else {}
    subject = _format_subject(spec.get("delivery", {}).get("subject_template", ""), draw)
    body = (
        f"Please find attached the draw package for {draw.job.name}, "
        f"{draw.job.address}, {draw.job.city}, {draw.job.state} — Draw {draw.number}.\n\n"
        f"Submitted by {draw.account.name} via DrawDay."
    )
    email = EmailMessage(
        subject=subject,
        body=body,
        to=[recipient],
        cc=[profile.loan_officer_email] if (
            profile.loan_officer_email and profile.loan_officer_email != recipient
        ) else [],
    )
    with package.document.file.open("rb") as fh:
        email.attach(package.document.original_name, fh.read(), "application/pdf")
    email.send()
    return recipient


@transaction.atomic
def mark_submitted(draw, user, *, method, note="", email_package=False):
    if draw.status not in (Draw.Status.READY, Draw.Status.RETURNED):
        raise LifecycleError("Assemble the package before submitting (status must be Ready).")
    package = draw.current_package
    if package is None:
        raise LifecycleError("No assembled package on this draw yet.")

    recipient = ""
    if method == "email" and email_package:
        recipient = send_submission_email(draw, package, user=user)

    resubmission = draw.status == Draw.Status.RETURNED
    draw.status = Draw.Status.SUBMITTED
    if not resubmission or draw.submitted_at is None:
        draw.submitted_at = timezone.now()
    draw.returned_reason = ""
    draw.returned_note = ""
    draw.save(update_fields=["status", "submitted_at", "returned_reason", "returned_note"])

    entry = _log(
        draw,
        SubmissionLogEntry.Event.RESUBMITTED if resubmission else SubmissionLogEntry.Event.SUBMITTED,
        user=user, method=method, recipient=recipient, package=package, note=note,
    )
    audit("draw.submitted", actor=user, target=draw,
          detail={"method": method, "resubmission": resubmission}, account=draw.account)
    return entry


@transaction.atomic
def mark_returned(draw, user, *, reason, note=""):
    if draw.status != Draw.Status.SUBMITTED:
        raise LifecycleError("Only a submitted draw can be returned.")
    if reason not in Draw.ReturnReason.values:
        raise LifecycleError("Pick a return reason.")
    draw.status = Draw.Status.RETURNED
    draw.returned_reason = reason
    draw.returned_note = note[:300]
    draw.save(update_fields=["status", "returned_reason", "returned_note"])
    entry = _log(draw, SubmissionLogEntry.Event.RETURNED, user=user, reason=reason, note=note)
    audit("draw.returned", actor=user, target=draw,
          detail={"reason": reason, "note": note}, account=draw.account)
    return entry


@transaction.atomic
def mark_funded(draw, user, *, funded_at=None, note=""):
    if draw.status != Draw.Status.SUBMITTED:
        raise LifecycleError("Only a submitted draw can be funded.")
    draw.status = Draw.Status.FUNDED
    draw.funded_at = funded_at or timezone.now()
    draw.save(update_fields=["status", "funded_at"])

    # The waivers collected in this draw cover the payments they were
    # generated from — mark them so the NEXT draw's checklist only chases
    # genuinely new payments.
    covered_subs = draw.checklist_items.filter(
        type=ChecklistItem.Type.LIEN_WAIVER,
        status__in=ChecklistItem.SATISFIED_STATUSES,
        subcontractor__isnull=False,
    ).values_list("subcontractor_id", flat=True)
    covered = SubPayment.objects_all_accounts.filter(
        job=draw.job,
        subcontractor_id__in=list(covered_subs),
        waivered_in_draw__isnull=True,
        paid_date__lte=draw.funded_at.date(),
    ).update(waivered_in_draw=draw)

    entry = _log(draw, SubmissionLogEntry.Event.FUNDED, user=user, note=note,
                 occurred_at=draw.funded_at)
    audit("draw.funded", actor=user, target=draw,
          detail={"days_to_fund": draw.days_to_fund, "payments_waivered": covered},
          account=draw.account)
    return entry


def days_to_fund_by_lender(account=None):
    """[{lender, average, count, best, worst}] across funded draws."""
    draws = Draw.objects_all_accounts.filter(
        status=Draw.Status.FUNDED, submitted_at__isnull=False, funded_at__isnull=False
    ).select_related("job__lender_profile__lender")
    if account is not None:
        draws = draws.filter(account=account)
    buckets = {}
    for draw in draws:
        buckets.setdefault(draw.job.lender_profile.lender.name, []).append(draw.days_to_fund)
    rows = [
        {
            "lender": lender,
            "average": round(sum(days) / len(days), 1),
            "count": len(days),
            "best": min(days),
            "worst": max(days),
        }
        for lender, days in buckets.items()
    ]
    return sorted(rows, key=lambda row: row["average"])
