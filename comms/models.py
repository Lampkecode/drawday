from django.db import models

from accounts.tenancy import TenantModel


class Message(TenantModel):
    """Every SMS/MMS in or out, logged against the checklist item it serves.
    One table for chases, STOP confirmations, and photo texts — the office
    manager and support both read this trail."""

    class Direction(models.TextChoices):
        OUT = "out", "Outbound"
        IN = "in", "Inbound"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"
        RECEIVED = "received", "Received"

    direction = models.CharField(max_length=3, choices=Direction.choices)
    channel = models.CharField(max_length=5, default="sms")  # sms | mms
    to_number = models.CharField(max_length=20)
    from_number = models.CharField(max_length=20)
    body = models.TextField(blank=True)
    media = models.JSONField(default=list, blank=True)  # inbound: [{url, content_type, document_id}]
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    external_sid = models.CharField(max_length=64, blank=True)  # Twilio SID
    error = models.CharField(max_length=300, blank=True)
    subcontractor = models.ForeignKey(
        "subs.Subcontractor", null=True, blank=True, on_delete=models.SET_NULL, related_name="messages"
    )
    checklist_item = models.ForeignKey(
        "draws.ChecklistItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="messages"
    )
    draw = models.ForeignKey(
        "draws.Draw", null=True, blank=True, on_delete=models.SET_NULL, related_name="messages"
    )
    needs_triage = models.BooleanField(default=False)  # inbound media we couldn't auto-match
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["account", "-created_at"])]

    def __str__(self):
        return f"{self.get_direction_display()} {self.channel} {self.to_number if self.direction == 'out' else self.from_number}"
