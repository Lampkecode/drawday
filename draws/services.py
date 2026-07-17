"""Draw lifecycle + checklist generation rules (spec F3).

Rules, in checklist order:
  1. one lien waiver per subcontractor paid since the last draw
  2. one invoice requirement per SOV line with a current request
  3. one progress-photo requirement per division with a current request
  4. template-specific extras (spec checklist_extras)

generate_checklist() is idempotent by rule_key: regenerating after SOV or
payment changes adds newly-required items and never duplicates or touches
satisfied ones.
"""

from django.db import transaction
from django.db.models import Sum

from accounts.models import audit
from subs.models import SubPayment

from .models import ChecklistItem, Draw


class DrawError(ValueError):
    pass


def next_draw_number(job):
    last = job.draws.order_by("-number").values_list("number", flat=True).first()
    return (last or 0) + 1


def pick_template_version(job):
    """The lender's active format. Onboarding guarantees one template per
    lender for MVP; first-by-name if a bank ever has several."""
    template = job.lender_profile.lender.format_templates.order_by("name").first()
    return template.active_version if template else None


@transaction.atomic
def create_draw(job, user):
    open_statuses = [Draw.Status.DRAFT, Draw.Status.ASSEMBLING, Draw.Status.READY]
    if job.draws.filter(status__in=open_statuses).exists():
        raise DrawError("This job already has an open draw — finish or submit it first.")
    template_version = pick_template_version(job)
    if template_version is None:
        raise DrawError(
            f"No format template exists for {job.lender_profile.lender.name} yet — "
            "add one in the template studio."
        )
    draw = Draw.objects_all_accounts.create(
        account=job.account,
        job=job,
        number=next_draw_number(job),
        template_version=template_version,
    )
    generate_checklist(draw)
    audit("draw.created", actor=user, target=draw, detail={"number": draw.number})
    return draw


def draw_is_final(draw):
    """True when this draw's requests would complete the budget — i.e. the
    balance-to-finish across every line hits zero. Final draws carry extra
    closeout requirements (CO, unconditional final waivers) and default to
    final-type waivers."""
    sov = draw.job.sov
    if sov is None:
        return False
    lines = list(sov.line_items.all())
    if not lines or not any(line.current_request_cents for line in lines):
        return False
    return all(line.balance_to_finish_cents <= 0 for line in lines)


def _rules(draw):
    """Yield (rule_key, item kwargs) for everything this draw requires."""
    job = draw.job

    # 1. Waivers: every sub paid on this job whose payments aren't yet
    #    covered by a prior draw's waiver set.
    unwaivered = (
        SubPayment.objects_all_accounts.filter(job=job, waivered_in_draw__isnull=True)
        .values("subcontractor", "subcontractor__name", "subcontractor__trade")
        .annotate(total=Sum("amount_cents"))
        .order_by("subcontractor__name")
    )
    for row in unwaivered:
        yield (
            f"waiver:sub={row['subcontractor']}",
            dict(
                type=ChecklistItem.Type.LIEN_WAIVER,
                title=f"Lien waiver — {row['subcontractor__name']} ({row['subcontractor__trade']})",
                subcontractor_id=row["subcontractor"],
            ),
        )

    # 2. Invoices per requested line item.
    sov = job.sov
    lines = list(sov.line_items.filter(current_request_cents__gt=0)) if sov else []
    for line in lines:
        yield (
            f"invoice:line={line.pk}",
            dict(
                type=ChecklistItem.Type.INVOICE,
                title=f"Invoice — {line.description}",
                line_item=line,
            ),
        )

    # 3. Photos per division with requested work (falls back to one item
    #    when the SOV doesn't use divisions).
    divisions = sorted({line.division or "General" for line in lines})
    for division in divisions:
        yield (
            f"photo:division={division}",
            dict(
                type=ChecklistItem.Type.PHOTO,
                title=f"Progress photos — {division}",
            ),
        )

    # 4. Template-specific extras (e.g. Blue Ridge third-party inspection).
    spec = draw.template_version.spec if draw.template_version else {}
    for extra in spec.get("checklist_extras", []):
        yield (
            f"extra:{extra['type']}:{extra['label']}",
            dict(type=extra["type"], title=extra["label"]),
        )

    # 5. Closeout requirements when this draw completes the budget — the
    #    final 5-10% releases only against the CO and full unconditional
    #    finals (field guide ch. 13).
    if draw_is_final(draw):
        yield (
            "closeout:co",
            dict(
                type=ChecklistItem.Type.OTHER,
                title="Certificate of occupancy & final municipal inspections",
            ),
        )
        yield (
            "closeout:final_waivers",
            dict(
                type=ChecklistItem.Type.OTHER,
                title="Unconditional FINAL waivers — every sub & major supplier",
            ),
        )


@transaction.atomic
def generate_checklist(draw):
    """Create any missing required items. Returns list of new items."""
    existing_keys = set(draw.checklist_items.values_list("rule_key", flat=True))
    created = []
    position = (draw.checklist_items.order_by("-position").values_list("position", flat=True).first() or 0)
    for rule_key, kwargs in _rules(draw):
        if rule_key in existing_keys:
            continue
        position += 10
        created.append(
            ChecklistItem.objects_all_accounts.create(
                account=draw.account, draw=draw, rule_key=rule_key, position=position, **kwargs
            )
        )
    return created


VALID_TRANSITIONS = {
    ChecklistItem.Status.MISSING: {ChecklistItem.Status.REQUESTED, ChecklistItem.Status.RECEIVED,
                                   ChecklistItem.Status.APPROVED, ChecklistItem.Status.WAIVED},
    ChecklistItem.Status.REQUESTED: {ChecklistItem.Status.RECEIVED, ChecklistItem.Status.APPROVED,
                                     ChecklistItem.Status.WAIVED, ChecklistItem.Status.MISSING},
    ChecklistItem.Status.RECEIVED: {ChecklistItem.Status.APPROVED, ChecklistItem.Status.MISSING,
                                    ChecklistItem.Status.WAIVED},
    ChecklistItem.Status.APPROVED: {ChecklistItem.Status.MISSING},
    ChecklistItem.Status.WAIVED: {ChecklistItem.Status.MISSING},
}


def transition_item(item, new_status, user, reason=""):
    if new_status not in VALID_TRANSITIONS.get(item.status, set()):
        raise DrawError(f"Can't move a {item.get_status_display()} item to {new_status}.")
    if new_status == ChecklistItem.Status.WAIVED and not reason:
        raise DrawError("Waiving a requirement needs a reason (it goes in the audit trail).")
    old = item.status
    item.status = new_status
    if new_status == ChecklistItem.Status.WAIVED:
        item.waive_reason = reason[:300]
    item.save()
    audit(
        "checklist.transition",
        actor=user,
        target=item,
        detail={"from": old, "to": new_status, "reason": reason, "draw": item.draw_id},
    )
    return item
