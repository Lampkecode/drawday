from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render

from accounts.models import audit
from documents.services import IntakeError, store_document

from .models import TemplateRequest


@login_required
def bank_requests(request):
    """Builder-facing: 'my bank isn't in the list' — upload the bank's own
    paperwork (an old draw package, closing-packet forms, a spreadsheet)
    and track the request until the format is ready."""
    if request.account is None:
        raise Http404

    if request.method == "POST":
        lender_name = (request.POST.get("lender_name") or "").strip()
        files = request.FILES.getlist("files")
        if not lender_name:
            messages.error(request, "Tell us the bank's name.")
        elif not files:
            messages.error(request, "Attach at least one file — an old draw package is perfect.")
        else:
            template_request = TemplateRequest.objects.create(
                lender_name=lender_name[:200],
                loan_officer_contact=(request.POST.get("loan_officer_contact") or "")[:300],
                notes=(request.POST.get("notes") or "")[:2000],
                created_by=request.user,
            )
            stored, errors = 0, []
            for uploaded in files:
                try:
                    store_document(
                        uploaded_file=uploaded,
                        user=request.user,
                        template_request=template_request,
                        allow_office_docs=True,
                    )
                    stored += 1
                except IntakeError as exc:
                    errors.append(f"{uploaded.name}: {exc}")
            if stored == 0:
                template_request.delete()
                for error in errors[:3]:
                    messages.error(request, error)
            else:
                audit(
                    "template_request.created",
                    actor=request.user,
                    target=template_request,
                    detail={"lender": lender_name, "files": stored},
                )
                for error in errors[:3]:
                    messages.error(request, error)
                messages.success(
                    request,
                    f"Got it — {stored} file(s) received for “{lender_name}”. "
                    "We'll build the format and email you when it's ready "
                    "(usually within a business day).",
                )
                return redirect("bank_requests")

    return render(
        request,
        "lenders/bank_requests.html",
        {"requests": TemplateRequest.objects.select_related("template__lender").prefetch_related("documents")},
    )
