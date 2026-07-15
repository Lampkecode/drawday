from django.db import models

from accounts.tenancy import TenantModel


class Subcontractor(TenantModel):
    """A sub or supplier. Never logs in — all interaction is via SMS links,
    so the phone number is the identity that matters."""

    name = models.CharField(max_length=200)
    trade = models.CharField(max_length=100)
    phone = models.CharField(max_length=20)  # SMS-capable, E.164
    email = models.EmailField(blank=True)
    sms_opt_out = models.BooleanField(default=False)
    sms_opt_out_at = models.DateTimeField(null=True, blank=True)  # STOP compliance record
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.trade})"


class SubPayment(TenantModel):
    """Ground truth for waiver generation: who was paid what, on which job,
    since the last draw → who owes a waiver, for how much, through when.
    Hand-entered for MVP; importable when QuickBooks lands (V2)."""

    subcontractor = models.ForeignKey(
        Subcontractor, on_delete=models.PROTECT, related_name="payments"
    )
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="sub_payments")
    line_item = models.ForeignKey(
        "jobs.SOVLineItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="payments"
    )
    amount_cents = models.BigIntegerField()
    paid_date = models.DateField()
    # Set once the payment has been covered by a draw's waiver set.
    waivered_in_draw = models.ForeignKey(
        "draws.Draw", null=True, blank=True, on_delete=models.SET_NULL, related_name="waivered_payments"
    )
    memo = models.CharField(max_length=300, blank=True)

    class Meta(TenantModel.Meta):
        ordering = ["-paid_date"]

    def __str__(self):
        return f"{self.subcontractor} — {self.paid_date}"
