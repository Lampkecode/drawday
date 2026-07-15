from django.urls import path

from . import views

urlpatterns = [
    path("", views.JobListView.as_view(), name="job_list"),
    path("new/", views.JobCreateView.as_view(), name="job_create"),
    path("<int:pk>/", views.JobDetailView.as_view(), name="job_detail"),
    path("<int:pk>/edit/", views.JobUpdateView.as_view(), name="job_edit"),
    path("<int:pk>/delete/", views.job_delete, name="job_delete"),
    path("<int:pk>/sov/", views.sov_edit, name="sov_edit"),
    path("<int:pk>/sov/import/", views.sov_import, name="sov_import"),
    path("<int:pk>/package.pdf", views.package_pdf, name="package_pdf"),
]
