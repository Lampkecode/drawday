"""Sub-facing e-sign pages: NO login — access is the tokenized link itself
(single-purpose, expiring, dead after signing)."""

from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from comms.services import resolve_sign_token

from . import esign
from .models import Waiver
from .waiver_forms import ESIGN_CONSENT_TEXT, render_form_text


def _waiver_from_token(token):
    waiver = resolve_sign_token(token)
    if waiver is None:
        raise Http404
    return waiver


@require_http_methods(["GET", "POST"])
def waiver_sign(request, token):
    waiver = _waiver_from_token(token)
    title, body = render_form_text(waiver)

    if waiver.status == Waiver.Status.SIGNED:
        return render(request, "subs/sign_done.html", {"waiver": waiver, "already": True})

    if waiver.status == Waiver.Status.SENT:
        waiver.status = Waiver.Status.VIEWED
        waiver.save(update_fields=["status"])

    error = None
    if request.method == "POST":
        try:
            esign.sign_waiver(
                waiver,
                signature_png_b64=request.POST.get("signature", ""),
                typed_name=request.POST.get("typed_name", ""),
                consent=request.POST.get("consent") == "on",
                request=request,
            )
        except esign.SignError as exc:
            error = str(exc)
        else:
            return render(request, "subs/sign_done.html", {"waiver": waiver, "already": False})

    return render(
        request,
        "subs/sign.html",
        {
            "waiver": waiver,
            "title": title,
            "body": body,
            "consent_text": ESIGN_CONSENT_TEXT,
            "error": error,
        },
    )
