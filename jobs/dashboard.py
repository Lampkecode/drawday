"""Dashboard metrics (F8). All queries tenant-scoped via the request's
tenant context; scale is a builder's own jobs, so Python-side math is fine
and keeps the money arithmetic in one audited module (core.money)."""

from datetime import timedelta

from django.utils import timezone

from core import money
from draws.lifecycle import days_to_fund_by_lender
from draws.models import ChecklistItem, Draw
from jobs.models import Job

STALE_SOV_DAYS = 14


def owner_stats(account):
    jobs = list(
        Job.objects.filter(status=Job.Status.ACTIVE)
        .select_related("lender_profile__lender")
        .prefetch_related("sovs__line_items")
    )
    total_underbilling = sum(job.underbilling_cents() for job in jobs)
    daily_cost = sum(job.daily_carrying_cost_cents() for job in jobs)
    stale_cutoff = timezone.now() - timedelta(days=STALE_SOV_DAYS)
    stale_jobs = [
        job for job in jobs if job.sov and job.sov.updated_at < stale_cutoff
    ]
    return {
        "jobs": jobs,
        "total_underbilling": total_underbilling,
        "daily_cost": daily_cost,
        "monthly_cost": daily_cost * 30,
        "stale_jobs": stale_jobs,
        "stale_days": STALE_SOV_DAYS,
    }


def draws_in_flight():
    return (
        Draw.objects.filter(status__in=[Draw.Status.SUBMITTED, Draw.Status.RETURNED])
        .select_related("job")
        .order_by("submitted_at")
    )


def draws_nearest_completion():
    """Open draws ranked by how close the checklist is to done."""
    rows = []
    for draw in (
        Draw.objects.filter(status__in=[Draw.Status.DRAFT, Draw.Status.ASSEMBLING, Draw.Status.READY])
        .select_related("job")
        .prefetch_related("checklist_items")
    ):
        items = list(draw.checklist_items.all())
        satisfied = sum(1 for item in items if item.is_satisfied)
        rows.append(
            {
                "draw": draw,
                "satisfied": satisfied,
                "total": len(items),
                "missing": len(items) - satisfied,
            }
        )
    return sorted(rows, key=lambda row: (row["missing"], -row["total"]))


def chase_queue():
    """Today's chase work: flagged-for-call first, then never-chased
    waivers, then in-flight chases (most recent attempt last)."""
    items = (
        ChecklistItem.objects.filter(
            type=ChecklistItem.Type.LIEN_WAIVER,
            status__in=[ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED],
            draw__status__in=[Draw.Status.DRAFT, Draw.Status.ASSEMBLING],
        )
        .select_related("subcontractor", "draw__job")
        .order_by("chase_last_at")
    )
    return sorted(
        items,
        key=lambda item: (
            0 if item.chase_flagged else (1 if item.chase_attempts == 0 else 2),
            item.chase_last_at or timezone.now(),
        ),
    )


def slowest_subs(limit=5):
    """Waiver bottlenecks: who takes longest from first text to signature,
    and who has the most outstanding right now."""
    from subs.models import Waiver

    stats = {}
    signed = Waiver.objects.filter(status=Waiver.Status.SIGNED, signed_at__isnull=False).select_related(
        "subcontractor", "checklist_item"
    )
    for waiver in signed:
        started = waiver.checklist_item.chase_last_at or waiver.created_at
        days = max(0, (waiver.signed_at - started).days)
        entry = stats.setdefault(
            waiver.subcontractor,
            {"sub": waiver.subcontractor, "signed": 0, "total_days": 0, "outstanding": 0},
        )
        entry["signed"] += 1
        entry["total_days"] += days

    outstanding = ChecklistItem.objects.filter(
        type=ChecklistItem.Type.LIEN_WAIVER,
        status__in=[ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED],
        subcontractor__isnull=False,
    ).select_related("subcontractor")
    for item in outstanding:
        entry = stats.setdefault(
            item.subcontractor,
            {"sub": item.subcontractor, "signed": 0, "total_days": 0, "outstanding": 0},
        )
        entry["outstanding"] += 1

    rows = []
    for entry in stats.values():
        entry["avg_days"] = (
            round(entry["total_days"] / entry["signed"], 1) if entry["signed"] else None
        )
        rows.append(entry)
    rows.sort(key=lambda e: (-(e["avg_days"] or 0), -e["outstanding"]))
    return rows[:limit]


def build_context(account):
    stats = owner_stats(account)
    return {
        **stats,
        "total_underbilling_display": money.cents_to_display(stats["total_underbilling"], with_cents=False),
        "draws_in_flight": draws_in_flight(),
        "days_to_fund": days_to_fund_by_lender(account=account),
        "nearest": draws_nearest_completion(),
        "chase_queue": chase_queue(),
        "slowest_subs": slowest_subs(),
    }
