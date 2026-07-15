from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db import connection
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from comms.models import Message


@staff_member_required
def health(request):
    """Internal ops health page: DB, SMS delivery failures, chase state.
    Queue depth gets real numbers when procrastinate lands (deploy phase)."""

    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        db_ok = False

    from draws.models import ChecklistItem

    return render(
        request,
        "ops/health.html",
        {
            "db_ok": db_ok,
            "db_vendor": connection.vendor,
            "queue_depth": None,  # procrastinate lands with deployment
            "sms_failures": Message.objects_all_accounts.filter(
                status=Message.Status.FAILED
            ).count(),
            "chase_flagged": ChecklistItem.objects_all_accounts.filter(
                chase_flagged=True
            ).count(),
            "triage_count": Message.objects_all_accounts.filter(needs_triage=True).count(),
        },
    )


@staff_member_required
@require_POST
def run_chase(request):
    from comms.services import run_chase_sweep

    sent, flagged, skipped_quiet = run_chase_sweep()
    messages.success(
        request,
        f"Chase sweep: {sent} sent, {flagged} flagged for call, {skipped_quiet} deferred (quiet hours).",
    )
    return redirect("ops_health")
