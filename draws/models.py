from django.db import models

from accounts.tenancy import TenantModel


class Draw(TenantModel):
    """One funding request against a job's construction loan.

    Lifecycle: draft → assembling → ready → submitted → funded,
    with `returned` (plus reason taxonomy) off the submitted state.
    ChecklistItem / Package / SubmissionLogEntry attach in Phase 3;
    the pinned template version FK arrives with templates in Phase 2.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ASSEMBLING = "assembling", "Assembling"
        READY = "ready", "Ready to submit"
        SUBMITTED = "submitted", "Submitted"
        RETURNED = "returned", "Returned"
        FUNDED = "funded", "Funded"

    class ReturnReason(models.TextChoices):
        MISSING_WAIVER = "missing_waiver", "Missing lien waiver"
        MATH_ERROR = "math_error", "Math / SOV error"
        INSPECTION_FAILED = "inspection_failed", "Inspection failed"
        OTHER = "other", "Other"

    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="draws")
    number = models.PositiveIntegerField()
    # Pinned at assembly time so a re-render years later matches what the
    # bank actually received, even after the template evolves.
    template_version = models.ForeignKey(
        "lenders.TemplateVersion", null=True, blank=True, on_delete=models.PROTECT, related_name="draws"
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    returned_reason = models.CharField(
        max_length=20, choices=ReturnReason.choices, blank=True
    )
    returned_note = models.CharField(max_length=300, blank=True)
    amount_requested_cents = models.BigIntegerField(default=0)
    submitted_at = models.DateTimeField(null=True, blank=True)
    funded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["job", "number"]
        constraints = [
            models.UniqueConstraint(fields=["job", "number"], name="uniq_draw_number_per_job")
        ]

    def __str__(self):
        return f"{self.job} — Draw {self.number}"

    @property
    def days_to_fund(self):
        if self.submitted_at and self.funded_at:
            return (self.funded_at - self.submitted_at).days
        return None

    @property
    def days_in_flight(self):
        from django.utils import timezone

        if self.submitted_at and not self.funded_at:
            return (timezone.now() - self.submitted_at).days
        return None
