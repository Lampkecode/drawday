from django.contrib import admin
from django.urls import include, path

from jobs import views as job_views

urlpatterns = [
    path("", job_views.home, name="home"),
    path("jobs/", include("jobs.urls")),
    path("company/", include("accounts.urls")),
    path("ops/", include("ops.urls")),
    path("accounts/", include("allauth.urls")),
    path("django-admin/", admin.site.urls),
]
