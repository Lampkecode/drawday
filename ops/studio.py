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
from lenders.models import Lender, LenderFormatTemplate, TemplateVersion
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
    return render(
        request,
        "ops/studio_index.html",
        {
            "templates": templates,
            "lenders": Lender.objects.order_by("name"),
            "versions": TemplateVersion.objects.filter(is_active=True).select_related(
                "template__lender"
            ),
        },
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
