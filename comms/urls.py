from django.urls import path

from . import views

urlpatterns = [
    path("inbound/twilio/", views.twilio_inbound, name="twilio_inbound"),
    path("triage/", views.triage, name="comms_triage"),
    path("triage/<int:pk>/assign/", views.triage_assign, name="comms_triage_assign"),
]
