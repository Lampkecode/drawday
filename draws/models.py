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

    @property
    def current_package(self):
        return self.packages.order_by("-created_at").first()


class ChecklistItem(TenantModel):
    """One required artifact for one draw — the office manager's unit of
    work. Generated from rules (draws.services), manually addable, and
    waivable with a recorded reason."""

    class Type(models.TextChoices):
        INVOICE = "invoice", "Invoice"
        LIEN_WAIVER = "lien_waiver", "Lien waiver"
        PHOTO = "photo", "Progress photos"
        INSPECTION_REPORT = "inspection_report", "Inspection report"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        MISSING = "missing", "Missing"
        REQUESTED = "requested", "Requested"
        RECEIVED = "received", "Received"
        APPROVED = "approved", "Approved"
        WAIVED = "waived", "Waived"

    draw = models.ForeignKey(Draw, on_delete=models.CASCADE, related_name="checklist_items")
    type = models.CharField(max_length=20, choices=Type.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.MISSING)
    title = models.CharField(max_length=200)
    subcontractor = models.ForeignKey(
        "subs.Subcontractor", null=True, blank=True, on_delete=models.CASCADE, related_name="checklist_items"
    )
    line_item = models.ForeignKey(
        "jobs.SOVLineItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="checklist_items"
    )
    # Which generation rule produced this item — lets "regenerate" add new
    # requirements idempotently and distinguishes manual additions.
    rule_key = models.CharField(max_length=120, blank=True)
    waive_reason = models.CharField(max_length=300, blank=True)
    # Chase engine state (F4): attempts made, last send, exhausted-cadence flag
    chase_attempts = models.PositiveIntegerField(default=0)
    chase_last_at = models.DateTimeField(null=True, blank=True)
    chase_flagged = models.BooleanField(default=False)  # "call them" flag
    notes = models.CharField(max_length=300, blank=True)
    position = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        ordering = ["position", "id"]

    def __str__(self):
        return self.title

    SATISFIED_STATUSES = (Status.RECEIVED, Status.APPROVED, Status.WAIVED)

    @property
    def is_satisfied(self):
        return self.status in self.SATISFIED_STATUSES


class SubmissionLogEntry(TenantModel):
    """What went to the bank, when, how — plus returns and funding events.
    Days-to-fund per lender rolls up from these + Draw timestamps (F7)."""

    class Event(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        RESUBMITTED = "resubmitted", "Resubmitted"
        RETURNED = "returned", "Returned"
        FUNDED = "funded", "Funded"

    draw = models.ForeignKey(Draw, on_delete=models.CASCADE, related_name="submission_log")
    event = models.CharField(max_length=12, choices=Event.choices)
    method = models.CharField(max_length=10, blank=True)  # email | portal | print
    recipient = models.CharField(max_length=200, blank=True)
    package = models.ForeignKey(
        "draws.Package", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reason = models.CharField(max_length=30, blank=True)  # returned-reason taxonomy
    note = models.CharField(max_length=300, blank=True)
    occurred_at = models.DateTimeField()
    created_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"{self.draw} {self.event} {self.occurred_at:%Y-%m-%d}"


class Package(TenantModel):
    """An assembled draw package: the merged, bookmarked PDF plus the frozen
    inputs that produced it (same snapshot + template version ⇒ same PDF)."""

    draw = models.ForeignKey(Draw, on_delete=models.CASCADE, related_name="packages")
    document = models.ForeignKey(
        "documents.Document", on_delete=models.PROTECT, related_name="packages"
    )
    input_snapshot = models.JSONField()
    snapshot_sha256 = models.CharField(max_length=64)
    manifest = models.JSONField(default=dict)  # sections, page counts, artifact list
    override_reason = models.CharField(max_length=300, blank=True)  # assembled while incomplete
    created_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["-created_at"]

    def __str__(self):
        return f"Package for {self.draw} ({self.created_at:%Y-%m-%d %H:%M})"
