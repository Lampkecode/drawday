from django.contrib.admin.views.decorators import staff_member_required
from django.db import connection
from django.shortcuts import render


@staff_member_required
def health(request):
    """Internal ops health page. Queue depth / Twilio delivery failures get
    real numbers when procrastinate (Phase 3) and Twilio (Phase 4) land."""

    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        db_ok = False

    return render(
        request,
        "ops/health.html",
        {
            "db_ok": db_ok,
            "db_vendor": connection.vendor,
            "queue_depth": None,  # procrastinate lands in Phase 3
            "sms_failures": None,  # Twilio lands in Phase 4
        },
    )
