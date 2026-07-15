from django.contrib import admin
from django.urls import include, path

from jobs import views as job_views

urlpatterns = [
    path("", job_views.home, name="home"),
    path("jobs/", include("jobs.urls")),
    path("draws/", include("draws.urls")),
    path("documents/", include("documents.urls")),
    path("company/", include("accounts.urls")),
    path("banks/", include("lenders.urls")),
    path("sign/", include("subs.urls")),
    path("comms/", include("comms.urls")),
    path("ops/", include("ops.urls")),
    path("accounts/", include("allauth.urls")),
    path("hijack/", include("hijack.urls")),
    path("django-admin/", admin.site.urls),
]
