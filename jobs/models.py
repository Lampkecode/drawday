from django.db import models
from django.db.models import F, Q, Sum

from accounts.tenancy import TenantModel
from core import money


class Job(TenantModel):
    """One house / project, financed by one construction loan."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        COMPLETE = "complete", "Complete"
        ON_HOLD = "on_hold", "On hold"

    name = models.CharField(max_length=200)  # e.g. "Lot 14 – Holly Glen"
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2, default="NC")
    # Freeform for now; becomes an Entity FK when multi-entity lands (V2).
    entity_name = models.CharField(max_length=200, blank=True)
    lender_profile = models.ForeignKey(
        "lenders.LenderProfile", on_delete=models.PROTECT, related_name="jobs"
    )
    loan_amount_cents = models.BigIntegerField()
    interest_rate_bps = models.IntegerField(help_text="Annual rate in basis points, e.g. 1050 = 10.50%")
    # NC lien agent (G.S. 44A-11.1): required for improvements ≥ $40,000,
    # designated via LiensNC at permit time. Blank on a qualifying job
    # triggers a compliance warning in the UI.
    lien_agent_name = models.CharField(max_length=200, blank=True)
    lien_agent_entry = models.CharField(
        max_length=100, blank=True, help_text="LiensNC entry number / link"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def sov(self):
        return getattr(self, "_sov_cache", None) or self.sovs.first()

    def underbilling_cents(self):
        """Completed-work value minus drawn-to-date — the headline number."""
        sov = self.sov
        return sov.underbilling_cents() if sov else 0

    def daily_carrying_cost_cents(self):
        """underbilling × annual rate / 365 — 'this gap costs ~$X/day'."""
        yearly = money.apply_bps(self.underbilling_cents(), self.interest_rate_bps)
        return yearly // 365

    LIEN_AGENT_THRESHOLD_CENTS = 40_000 * 100  # NC G.S. 44A-11.1 (as of Oct 2023)

    @property
    def lien_agent_missing(self):
        return (
            self.state == "NC"
            and self.loan_amount_cents >= self.LIEN_AGENT_THRESHOLD_CENTS
            and not (self.lien_agent_name or self.lien_agent_entry)
        )


class SOV(TenantModel):
    """Schedule of Values. One active SOV per job (enforced); modeled as its
    own table so imports/rebaselines stay possible without touching Job."""

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="sovs")
    updated_at = models.DateTimeField(auto_now=True)  # drives the staleness indicator

    class Meta(TenantModel.Meta):
        constraints = [models.UniqueConstraint(fields=["job"], name="one_sov_per_job")]

    def __str__(self):
        return f"SOV for {self.job}"

    def totals(self):
        return self.line_items.aggregate(
            budget=Sum("budget_cents", default=0),
            drawn=Sum("previously_drawn_cents", default=0),
            requested=Sum("current_request_cents", default=0),
        )

    def underbilling_cents(self):
        total = 0
        for line in self.line_items.all():
            completed_value = money.apply_bps(line.budget_cents, line.pct_complete_bps)
            total += completed_value - line.previously_drawn_cents
        return total


class SOVLineItem(TenantModel):
    """One budget line. Money in cents, % complete in basis points.

    external_adjustment_cents is the change-order extension point (product
    #01 plugs in here) — draws may never exceed budget + adjustment.
    """

    sov = models.ForeignKey(SOV, on_delete=models.CASCADE, related_name="line_items")
    position = models.PositiveIntegerField()
    description = models.CharField(max_length=200)
    division = models.CharField(max_length=100, blank=True)  # CSI-style grouping, template-optional
    budget_cents = models.BigIntegerField(default=0)
    pct_complete_bps = models.IntegerField(default=0)  # 0–10000
    previously_drawn_cents = models.BigIntegerField(default=0)
    current_request_cents = models.BigIntegerField(default=0)
    external_adjustment_cents = models.BigIntegerField(default=0)
    adjustment_note = models.CharField(max_length=300, blank=True)

    class Meta(TenantModel.Meta):
        ordering = ["position"]
        constraints = [
            models.CheckConstraint(
                name="pct_complete_in_range",
                condition=Q(pct_complete_bps__gte=0) & Q(pct_complete_bps__lte=10_000),
            ),
            models.CheckConstraint(
                name="draws_never_exceed_budget",
                condition=Q(
                    previously_drawn_cents__lte=F("budget_cents")
                    + F("external_adjustment_cents")
                    - F("current_request_cents")
                ),
            ),
            models.CheckConstraint(
                name="money_non_negative",
                condition=Q(budget_cents__gte=0)
                & Q(previously_drawn_cents__gte=0)
                & Q(current_request_cents__gte=0),
            ),
        ]

    def __str__(self):
        return self.description

    @property
    def effective_budget_cents(self):
        return self.budget_cents + self.external_adjustment_cents

    @property
    def balance_to_finish_cents(self):
        return (
            self.effective_budget_cents
            - self.previously_drawn_cents
            - self.current_request_cents
        )


class SOVLineItemChange(TenantModel):
    """Audit trail for edits/reallocations on SOV lines (spec F1)."""

    line_item = models.ForeignKey(SOVLineItem, on_delete=models.CASCADE, related_name="changes")
    changed_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    field = models.CharField(max_length=50)
    old_value = models.CharField(max_length=100)
    new_value = models.CharField(max_length=100)
    reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        ordering = ["-created_at"]
