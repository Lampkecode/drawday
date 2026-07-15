import logging

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from draws.models import ChecklistItem, Draw

from . import services
from .models import Message

logger = logging.getLogger("drawday.sms")


@csrf_exempt
@require_POST
def twilio_inbound(request):
    """Twilio Messaging webhook (POST). Validated by signature in
    production (see docs/twilio.md); the console transport never hits this.
    """
    from django.conf import settings

    if settings.SMS_TRANSPORT == "twilio" and settings.TWILIO_AUTH_TOKEN:
        from twilio.request_validator import RequestValidator

        validator = RequestValidator(settings.TWILIO_AUTH_TOKEN)
        signature = request.headers.get("X-Twilio-Signature", "")
        url = request.build_absolute_uri()
        if not validator.validate(url, request.POST, signature):
            logger.warning("rejected inbound webhook with bad Twilio signature")
            return HttpResponse(status=403)

    media = []
    for index in range(int(request.POST.get("NumMedia", 0) or 0)):
        media.append(
            {
                "url": request.POST.get(f"MediaUrl{index}", ""),
                "content_type": request.POST.get(f"MediaContentType{index}", ""),
            }
        )

    def fetch(url):
        import urllib.request

        from django.conf import settings as s

        request_obj = urllib.request.Request(url)
        if s.TWILIO_ACCOUNT_SID:
            import base64

            credentials = base64.b64encode(
                f"{s.TWILIO_ACCOUNT_SID}:{s.TWILIO_AUTH_TOKEN}".encode()
            ).decode()
            request_obj.add_header("Authorization", f"Basic {credentials}")
        return urllib.request.urlopen(request_obj, timeout=30).read()

    services.process_inbound(
        from_number=request.POST.get("From", ""),
        to_number=request.POST.get("To", ""),
        body=request.POST.get("Body", ""),
        media=media,
        fetch=fetch,
    )
    return HttpResponse("<Response></Response>", content_type="text/xml")


@login_required
def triage(request):
    """Texted-in photos that couldn't be auto-matched — never lost (spec F4)."""
    if request.account is None:
        raise Http404
    unmatched = Message.objects.filter(needs_triage=True).select_related("subcontractor")
    open_draws = Draw.objects.filter(
        status__in=[Draw.Status.DRAFT, Draw.Status.ASSEMBLING]
    ).select_related("job")
    return render(request, "comms/triage.html", {"unmatched": unmatched, "open_draws": open_draws})


@login_required
@require_POST
def triage_assign(request, pk):
    if request.account is None:
        raise Http404
    message = get_object_or_404(Message.objects.filter(needs_triage=True), pk=pk)
    draw = get_object_or_404(Draw.objects.all(), pk=request.POST.get("draw"))
    from documents.models import Document

    item = (
        draw.checklist_items.filter(type=ChecklistItem.Type.PHOTO)
        .order_by("position")
        .first()
    )
    moved = 0
    for ref in message.media:
        document = Document.objects.filter(pk=ref.get("document_id")).first()
        if document:
            document.draw = draw
            document.job = draw.job
            document.checklist_item = item
            document.save(update_fields=["draw", "job", "checklist_item"])
            moved += 1
    message.draw = draw
    message.checklist_item = item
    message.needs_triage = False
    message.save(update_fields=["draw", "checklist_item", "needs_triage"])
    if item and moved and item.status in (
        ChecklistItem.Status.MISSING, ChecklistItem.Status.REQUESTED
    ):
        item.status = ChecklistItem.Status.RECEIVED
        item.save(update_fields=["status"])
    flash.success(request, f"Assigned {moved} photo(s) to {draw}.")
    return redirect("comms_triage")
