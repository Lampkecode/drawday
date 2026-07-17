from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import audit
from assembly.assemble import AssemblyError, assemble_draw_package
from core.tasks import defer
from documents.services import IntakeError, store_document
from jobs.models import Job

from . import services
from .models import ChecklistItem, Draw


def _get_draw(request, pk):
    if request.account is None:
        raise Http404
    return get_object_or_404(
        Draw.objects.select_related("job__lender_profile__lender", "template_version__template__lender"),
        pk=pk,
    )


@login_required
@require_POST
def draw_create(request, job_pk):
    if request.account is None:
        raise Http404
    job = get_object_or_404(Job.objects.all(), pk=job_pk)
    try:
        draw = services.create_draw(job, request.user)
    except services.DrawError as exc:
        messages.error(request, str(exc))
        return redirect("job_detail", pk=job.pk)
    messages.success(
        request,
        f"Draw {draw.number} started — checklist generated with "
        f"{draw.checklist_items.count()} requirements.",
    )
    return redirect("draw_detail", pk=draw.pk)


@login_required
def draw_detail(request, pk):
    draw = _get_draw(request, pk)
    items = list(
        draw.checklist_items.select_related("subcontractor", "line_item").prefetch_related("documents")
    )
    satisfied = sum(1 for i in items if i.is_satisfied)
    sov = draw.job.sov
    totals = sov.totals() if sov else None
    return render(
        request,
        "draws/draw_detail.html",
        {
            "draw": draw,
            "job": draw.job,
            "items": items,
            "satisfied": satisfied,
            "total_items": len(items),
            "missing_count": len(items) - satisfied,
            "checklist_complete": satisfied == len(items),
            "requested_total": (totals or {}).get("requested", 0),
            "packages": draw.packages.select_related("document"),
            "item_types": ChecklistItem.Type.choices,
            # texted-in photos that matched the draw but had no open photo item
            "loose_documents": draw.documents.filter(checklist_item__isnull=True, source="sms"),
            "photo_items": [i for i in items if i.type == ChecklistItem.Type.PHOTO],
            "submission_log": draw.submission_log.select_related("created_by"),
            "return_reasons": Draw.ReturnReason.choices,
            "submission_email": (
                draw.job.lender_profile.submission_email
                or draw.job.lender_profile.loan_officer_email
            ),
        },
    )


@login_required
@require_POST
def item_upload(request, pk):
    item = _get_item(request, pk)
    files = request.FILES.getlist("file")
    if not files:
        messages.error(request, "Choose a file first.")
        return redirect("draw_detail", pk=item.draw_id)
    stored = 0
    for uploaded in files:
        try:
            store_document(
                uploaded_file=uploaded,
                user=request.user,
                checklist_item=item,
                caption=request.POST.get("caption", ""),
            )
        except IntakeError as exc:
            messages.error(request, f"{uploaded.name}: {exc}")
        else:
            stored += 1
    if stored:
        if item.status in (ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED):
            services.transition_item(item, ChecklistItem.Status.RECEIVED, request.user)
        messages.success(request, f"Uploaded {stored} file(s) to “{item.title}”.")
    return redirect("draw_detail", pk=item.draw_id)


def _get_item(request, pk):
    if request.account is None:
        raise Http404
    return get_object_or_404(ChecklistItem.objects.select_related("draw"), pk=pk)


@login_required
@require_POST
def item_transition(request, pk):
    item = _get_item(request, pk)
    try:
        services.transition_item(
            item,
            request.POST.get("status", ""),
            request.user,
            reason=request.POST.get("reason", ""),
        )
    except services.DrawError as exc:
        messages.error(request, str(exc))
    return redirect("draw_detail", pk=item.draw_id)


@login_required
@require_POST
def item_add(request, pk):
    draw = _get_draw(request, pk)
    title = (request.POST.get("title") or "").strip()
    item_type = request.POST.get("type", ChecklistItem.Type.OTHER)
    if not title or item_type not in ChecklistItem.Type.values:
        messages.error(request, "Give the requirement a title.")
        return redirect("draw_detail", pk=draw.pk)
    position = (draw.checklist_items.order_by("-position").values_list("position", flat=True).first() or 0) + 10
    item = ChecklistItem.objects.create(
        draw=draw, type=item_type, title=title[:200], position=position
    )
    audit("checklist.manual_add", actor=request.user, target=item, detail={"draw": draw.pk})
    messages.success(request, f"Added “{item.title}”.")
    return redirect("draw_detail", pk=draw.pk)


@login_required
@require_POST
def checklist_regenerate(request, pk):
    draw = _get_draw(request, pk)
    created = services.generate_checklist(draw)
    if created:
        messages.success(request, f"Added {len(created)} new requirement(s) from current SOV/payment data.")
    else:
        messages.info(request, "Checklist already covers all current requirements.")
    return redirect("draw_detail", pk=draw.pk)


@login_required
@require_POST
def draw_submit(request, pk):
    from . import lifecycle

    draw = _get_draw(request, pk)
    try:
        entry = lifecycle.mark_submitted(
            draw,
            request.user,
            method=request.POST.get("method", "email"),
            note=request.POST.get("note", ""),
            email_package=request.POST.get("email_package") == "on",
        )
    except lifecycle.LifecycleError as exc:
        messages.error(request, str(exc))
    else:
        sent = f" — package emailed to {entry.recipient}" if entry.recipient else ""
        messages.success(request, f"Draw {draw.number} marked submitted{sent}. The clock is running.")
    return redirect("draw_detail", pk=draw.pk)


@login_required
@require_POST
def draw_return(request, pk):
    from . import lifecycle

    draw = _get_draw(request, pk)
    try:
        lifecycle.mark_returned(
            draw, request.user,
            reason=request.POST.get("reason", ""),
            note=request.POST.get("note", ""),
        )
    except lifecycle.LifecycleError as exc:
        messages.error(request, str(exc))
    else:
        messages.warning(request, "Recorded the return — fix the issue and resubmit.")
    return redirect("draw_detail", pk=draw.pk)


@login_required
@require_POST
def draw_fund(request, pk):
    from . import lifecycle

    draw = _get_draw(request, pk)
    try:
        lifecycle.mark_funded(draw, request.user, note=request.POST.get("note", ""))
    except lifecycle.LifecycleError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            f"Funded in {draw.days_to_fund} day(s). Covered payments are marked waivered "
            "for the next draw.",
        )
    return redirect("draw_detail", pk=draw.pk)


@login_required
@require_POST
def item_attach_doc(request, pk):
    """Attach a loose (texted-in) document to a checklist item."""
    from documents.models import Document

    if request.account is None:
        raise Http404
    document = get_object_or_404(Document.objects.all(), pk=pk)
    item = get_object_or_404(
        ChecklistItem.objects.filter(draw=document.draw), pk=request.POST.get("item")
    )
    document.checklist_item = item
    document.save(update_fields=["checklist_item"])
    if item.status in (ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED):
        item.status = ChecklistItem.Status.RECEIVED
        item.save(update_fields=["status"])
    messages.success(request, f"Attached {document.original_name} to “{item.title}”.")
    return redirect("draw_detail", pk=document.draw_id)


@login_required
@require_POST
def sub_funds_hold(request, pk):
    """Toggle the NC lien-upon-funds hold on a subcontractor. Receiving a
    Notice of Claim of Lien upon Funds obligates the builder to retain
    payments (G.S. 44A-20) — this flag makes that impossible to forget."""
    from subs.models import Subcontractor

    if request.account is None:
        raise Http404
    sub = get_object_or_404(Subcontractor.objects.all(), pk=pk)
    if sub.funds_hold:
        sub.funds_hold = False
        sub.funds_hold_note = ""
        sub.funds_hold_at = None
        flash_text = f"Funds hold released for {sub.name}."
    else:
        from django.utils import timezone

        sub.funds_hold = True
        sub.funds_hold_note = (request.POST.get("note") or "")[:300]
        sub.funds_hold_at = timezone.now()
        flash_text = (
            f"Funds hold set on {sub.name} — payments and waiver requests are blocked "
            "until released. Talk to your attorney about the notice."
        )
    sub.save(update_fields=["funds_hold", "funds_hold_note", "funds_hold_at"])
    audit(
        "sub.funds_hold" if sub.funds_hold else "sub.funds_hold_released",
        actor=request.user,
        target=sub,
        detail={"note": sub.funds_hold_note},
    )
    messages.warning(request, flash_text) if sub.funds_hold else messages.success(request, flash_text)
    return redirect(request.POST.get("next") or "home")


@login_required
@require_POST
def item_send_waiver(request, pk):
    """Create/refresh the waiver envelope and text the sub the sign link."""
    from comms.services import build_waiver, send_waiver_link
    from subs.models import Waiver

    item = _get_item(request, pk)
    # Final draws default to a FINAL waiver (field guide ch. 13); progress
    # otherwise. Explicit selection always wins.
    default_type = (
        Waiver.Type.CONDITIONAL_FINAL
        if services.draw_is_final(item.draw)
        else Waiver.Type.CONDITIONAL_PROGRESS
    )
    waiver_type = request.POST.get("waiver_type", default_type)
    if waiver_type not in Waiver.Type.values:
        waiver_type = default_type
    try:
        waiver = getattr(item, "waiver", None)
        if waiver is None or waiver.status in (Waiver.Status.DRAFT, Waiver.Status.SENT):
            build_waiver(item, waiver_type)
            item.refresh_from_db()
        send_waiver_link(item, user=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            f"E-sign link texted to {item.subcontractor.name} "
            f"({item.subcontractor.phone}). Follow-ups go out automatically.",
        )
    return redirect("draw_detail", pk=item.draw_id)


@login_required
@require_POST
def chase_all(request, pk):
    """Day-0 send for every missing waiver on this draw."""
    from comms.services import send_waiver_link

    draw = _get_draw(request, pk)
    sent, errors = 0, []
    for item in draw.checklist_items.filter(
        type=ChecklistItem.Type.LIEN_WAIVER, status=ChecklistItem.Status.MISSING
    ):
        try:
            send_waiver_link(item, user=request.user)
            sent += 1
        except ValueError as exc:
            errors.append(str(exc))
    if sent:
        messages.success(request, f"Texted {sent} sub(s) their e-sign links.")
    for error in errors[:3]:
        messages.error(request, error)
    return redirect("draw_detail", pk=draw.pk)


@login_required
@require_POST
def draw_assemble(request, pk):
    draw = _get_draw(request, pk)
    override_reason = (request.POST.get("override_reason") or "").strip()
    try:
        defer(
            assemble_draw_package,
            draw_id=draw.pk,
            user_id=request.user.pk,
            override_reason=override_reason,
        )
    except AssemblyError as exc:
        messages.error(request, str(exc))
        return redirect("draw_detail", pk=draw.pk)
    messages.success(request, "Package assembled — download it below.")
    return redirect("draw_detail", pk=draw.pk)
