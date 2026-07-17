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
    # NC lien-upon-funds hold (G.S. 44A-18/-20): once a Notice of Claim of
    # Lien upon Funds is received, the obligor must RETAIN payments to this
    # party or become personally liable. The hold flags every surface where
    # money or waivers would move.
    funds_hold = models.BooleanField(default=False)
    funds_hold_note = models.CharField(max_length=300, blank=True)
    funds_hold_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.trade})"


class Waiver(TenantModel):
    """One lien waiver request/e-sign envelope for one checklist item.

    All four NC statutory combinations are modeled (conditional/
    unconditional × progress/final). Form text lives in
    subs/waiver_forms.py with counsel-review flags — DrawDay presents the
    forms; it does not give legal advice.
    """

    class Type(models.TextChoices):
        CONDITIONAL_PROGRESS = "cond_progress", "Conditional — progress payment"
        UNCONDITIONAL_PROGRESS = "uncond_progress", "Unconditional — progress payment"
        CONDITIONAL_FINAL = "cond_final", "Conditional — final payment"
        UNCONDITIONAL_FINAL = "uncond_final", "Unconditional — final payment"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Link sent"
        VIEWED = "viewed", "Viewed"
        SIGNED = "signed", "Signed"
        VOID = "void", "Void"

    checklist_item = models.OneToOneField(
        "draws.ChecklistItem", on_delete=models.CASCADE, related_name="waiver"
    )
    subcontractor = models.ForeignKey(
        Subcontractor, on_delete=models.PROTECT, related_name="waivers"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    # Pre-filled statutory form fields (amount, through-date, project, names…)
    form_data = models.JSONField(default=dict)
    # ESIGN evidence: consent_at, signed_at, ip, phone, user_agent, form_sha256
    evidence = models.JSONField(default=dict, blank=True)
    signed_document = models.ForeignKey(
        "documents.Document", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    signer_name = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    signed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_type_display()} — {self.subcontractor}"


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
