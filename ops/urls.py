from django.urls import path

from . import studio, views

urlpatterns = [
    path("health/", views.health, name="ops_health"),
    path("health/chase/", views.run_chase, name="ops_run_chase"),
    path("studio/", studio.studio_index, name="studio_index"),
    path("studio/<int:pk>/", studio.studio_edit, name="studio_edit"),
    path("studio/requests/<int:pk>/", studio.studio_request, name="studio_request"),
    path("studio/<int:pk>/preview/", studio.studio_preview, name="studio_preview"),
    path("studio/<int:pk>/pdf/", studio.studio_pdf, name="studio_pdf"),
    path("studio/<int:pk>/publish/", studio.studio_publish, name="studio_publish"),
]
