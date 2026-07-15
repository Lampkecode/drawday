"""Template studio — internal tool for onboarding a bank's format in
under an hour: edit the JSON spec with a live preview (instant HTML,
one-click true PDF), then publish an immutable version.
"""

import json

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from assembly import registry
from assembly.render import html_to_pdf, render_section_html
from assembly.samples import FIRST_PINE_SPEC, build_sample_snapshot
from assembly.schema import SpecValidationError, validate_spec
from lenders.models import Lender, LenderFormatTemplate, TemplateRequest, TemplateVersion
from lenders.services import publish_version


@staff_member_required
def studio_index(request):
    if request.method == "POST":
        lender = get_object_or_404(Lender, pk=request.POST.get("lender"))
        name = (request.POST.get("name") or "").strip()
        if not name:
            messages.error(request, "Template name is required.")
            return redirect("studio_index")
        template, created = LenderFormatTemplate.objects.get_or_create(lender=lender, name=name)
        if created:
            clone_from = request.POST.get("clone_from")
            spec = FIRST_PINE_SPEC
            if clone_from:
                source = TemplateVersion.objects.filter(pk=clone_from).first()
                if source:
                    spec = source.spec
            spec = {**spec, "meta": {**spec["meta"], "display_name": f"{lender.name} — {name}"}}
            publish_version(template, spec, notes="initial (studio)")
            messages.success(request, f"Created “{template}”.")
        return redirect("studio_edit", pk=template.pk)

    templates = LenderFormatTemplate.objects.select_related("lender").prefetch_related("versions")
    open_requests = (
        TemplateRequest.objects_all_accounts.exclude(status=TemplateRequest.Status.READY)
        .select_related("account", "created_by")
        .prefetch_related("documents")
    )
    return render(
        request,
        "ops/studio_index.html",
        {
            "templates": templates,
            "lenders": Lender.objects.order_by("name"),
            "versions": TemplateVersion.objects.filter(is_active=True).select_related(
                "template__lender"
            ),
            "open_requests": open_requests,
        },
    )


@staff_member_required
def studio_request(request, pk):
    """One builder's uploaded bank paperwork + the actions to turn it into
    a published format."""
    template_request = get_object_or_404(
        TemplateRequest.objects_all_accounts.select_related(
            "account", "created_by", "template__lender"
        ).prefetch_related("documents"),
        pk=pk,
    )

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "start":
            lender, _ = Lender.objects.get_or_create(name=template_request.lender_name.strip())
            template, created = LenderFormatTemplate.objects.get_or_create(
                lender=lender, name=request.POST.get("template_name", "Construction Draw")[:200] or "Construction Draw"
            )
            if created:
                clone_pk = request.POST.get("clone_from") or None
                source = TemplateVersion.objects.filter(pk=clone_pk).first() if clone_pk else None
                spec = source.spec if source else FIRST_PINE_SPEC
                spec = {**spec, "meta": {**spec["meta"], "display_name": f"{lender.name} — {template.name}"}}
                publish_version(template, spec, notes=f"from builder request #{template_request.pk}")
            template_request.template = template
            template_request.status = TemplateRequest.Status.IN_PROGRESS
            template_request.save(update_fields=["template", "status", "updated_at"])
            messages.success(request, "Template started — transcribe the uploaded paperwork, then publish.")
            return redirect("studio_edit", pk=template.pk)

        if action == "ready":
            if template_request.template is None or template_request.template.active_version is None:
                messages.error(request, "Attach and publish a template before marking ready.")
                return redirect("studio_request", pk=pk)
            template_request.status = TemplateRequest.Status.READY
            template_request.save(update_fields=["status", "updated_at"])
            _notify_requester(template_request)
            messages.success(
                request,
                f"Marked ready — {template_request.created_by or 'the requester'} has been emailed.",
            )
            return redirect("studio_index")

    return render(
        request,
        "ops/studio_request.html",
        {
            "req": template_request,
            "versions": TemplateVersion.objects.filter(is_active=True).select_related(
                "template__lender"
            ),
        },
    )


def _notify_requester(template_request):
    from django.core.mail import send_mail

    user = template_request.created_by
    if user is None or not user.email:
        return
    lender_name = template_request.template.lender.name
    send_mail(
        subject=f"{lender_name} draw format is ready in DrawDay",
        message=(
            f"Good news — the draw package format for {lender_name} is built and live.\n\n"
            f"It now appears in the template list on your job pages, and draws for jobs "
            f"financed by {lender_name} will assemble in their required layout "
            f"automatically.\n\n— DrawDay"
        ),
        from_email=None,
        recipient_list=[user.email],
        fail_silently=True,
    )


@staff_member_required
def studio_edit(request, pk):
    template = get_object_or_404(
        LenderFormatTemplate.objects.select_related("lender"), pk=pk
    )
    active = template.active_version
    spec_json = json.dumps(active.spec if active else FIRST_PINE_SPEC, indent=2)
    return render(
        request,
        "ops/studio_edit.html",
        {
            "template": template,
            "active": active,
            "versions": template.versions.all(),
            "spec_json": spec_json,
            "line_fields": sorted(registry.LINE_FIELDS),
            "scalar_fields": sorted(registry.SCALAR_FIELDS),
        },
    )


def _spec_from_request(request):
    try:
        spec = json.loads(request.POST.get("spec", ""))
    except json.JSONDecodeError as exc:
        raise SpecValidationError([f"JSON syntax: {exc}"]) from exc
    validate_spec(spec)
    return spec


@staff_member_required
@require_POST
def studio_preview(request, pk):
    """Live HTML preview (fast path — same markup WeasyPrint prints)."""
    get_object_or_404(LenderFormatTemplate, pk=pk)
    try:
        spec = _spec_from_request(request)
    except SpecValidationError as exc:
        return JsonResponse({"ok": False, "errors": exc.errors})
    snapshot = build_sample_snapshot()
    section = request.POST.get("section", "sov")
    if section == "cover_sheet" and not spec.get("cover_sheet", {}).get("enabled"):
        return JsonResponse({"ok": False, "errors": ["Cover sheet is disabled in this spec."]})
    html = render_section_html(section, snapshot, spec)
    return JsonResponse({"ok": True, "html": html})


@staff_member_required
@require_POST
def studio_pdf(request, pk):
    """True WeasyPrint output of one section, inline in a new tab."""
    get_object_or_404(LenderFormatTemplate, pk=pk)
    try:
        spec = _spec_from_request(request)
    except SpecValidationError as exc:
        return HttpResponse(
            "Spec invalid:\n" + "\n".join(exc.errors), content_type="text/plain", status=400
        )
    snapshot = build_sample_snapshot()
    section = request.POST.get("section", "sov")
    pdf = html_to_pdf(render_section_html(section, snapshot, spec))
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="preview-{section}.pdf"'
    return response


@staff_member_required
@require_POST
def studio_publish(request, pk):
    template = get_object_or_404(LenderFormatTemplate, pk=pk)
    try:
        spec = _spec_from_request(request)
    except SpecValidationError as exc:
        messages.error(request, "Not published — spec invalid: " + " · ".join(exc.errors[:3]))
        return redirect("studio_edit", pk=pk)
    version = publish_version(template, spec, notes=request.POST.get("notes", "")[:300])
    messages.success(request, f"Published v{version.version} — now the active version.")
    return redirect("studio_edit", pk=pk)
