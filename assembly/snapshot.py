"""Draw snapshot builder.

A snapshot is the frozen, JSON-safe input to the rendering engine: same
snapshot + same template version ⇒ same PDF. Stored alongside the
assembled Package (Phase 3) for reproducibility.
"""

from django.utils import timezone


def build_snapshot(job, draw=None, generated_at=None):
    """Freeze job/SOV/draw state into a plain dict.

    `draw=None` renders the *current working state* of the SOV (used by the
    SOV-preview download); a real Draw pins its number and request data.
    """
    generated_at = generated_at or timezone.now()
    sov = job.sov
    lines = []
    if sov:
        for line in sov.line_items.all():
            lines.append(
                {
                    "position": line.position,
                    "description": line.description,
                    "division": line.division,
                    "budget_cents": line.budget_cents,
                    "pct_complete_bps": line.pct_complete_bps,
                    "previously_drawn_cents": line.previously_drawn_cents,
                    "current_request_cents": line.current_request_cents,
                    "external_adjustment_cents": line.external_adjustment_cents,
                }
            )

    profile = job.lender_profile
    if draw is not None:
        draw_number = draw.number
    else:
        last = job.draws.order_by("-number").values_list("number", flat=True).first()
        draw_number = (last or 0) + 1  # "next draw" for working previews

    local_date = timezone.localtime(generated_at).date()
    return {
        "generated_at": generated_at.isoformat(),
        "account": {"name": job.account.name},
        "job": {
            "name": job.name,
            "address": job.address,
            "city": job.city,
            "state": job.state,
            "entity_name": job.entity_name,
            "loan_amount_cents": job.loan_amount_cents,
            "interest_rate_bps": job.interest_rate_bps,
        },
        "lender": {
            "name": profile.lender.name,
            "loan_officer_name": profile.loan_officer_name,
        },
        "draw": {
            "number": draw_number,
            # portable "July 14, 2026" (no %-d on Windows strftime)
            "date": f"{local_date.strftime('%B')} {local_date.day}, {local_date.year}",
        },
        "lines": lines,
    }
