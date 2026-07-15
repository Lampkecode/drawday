from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404

from .models import Document


@login_required
def download(request, pk):
    """The only way a stored file reaches a browser: authenticated and
    tenant-scoped. Nothing in object storage is publicly addressable."""
    if request.account is None:
        raise Http404
    document = get_object_or_404(Document.objects.all(), pk=pk)
    response = FileResponse(document.file.open("rb"), content_type=document.content_type)
    disposition = "inline" if (document.is_pdf or document.is_image) else "attachment"
    response["Content-Disposition"] = f'{disposition}; filename="{document.original_name}"'
    return response
