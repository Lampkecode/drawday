from django.urls import path

from . import views

urlpatterns = [
    path("<str:token>/", views.waiver_sign, name="waiver_sign"),
]
