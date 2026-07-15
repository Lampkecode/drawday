from django.urls import path

from . import views

urlpatterns = [
    path("requests/", views.bank_requests, name="bank_requests"),
]
