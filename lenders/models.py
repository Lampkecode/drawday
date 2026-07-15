from django.db import models

from accounts.tenancy import TenantModel


class Lender(models.Model):
    """A bank. Deliberately GLOBAL (no account_id): the per-lender format
    template library is DrawDay's moat and compounds across builders."""

    name = models.CharField(max_length=200, unique=True)
    region = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class LenderProfile(TenantModel):
    """Account ↔ Lender join with the builder's own details for that bank."""

    class SubmissionMethod(models.TextChoices):
        EMAIL = "email", "Email"
        PORTAL = "portal", "Lender portal"
        PRINT = "print", "Print / physical"

    lender = models.ForeignKey(Lender, on_delete=models.PROTECT, related_name="profiles")
    loan_officer_name = models.CharField(max_length=200, blank=True)
    loan_officer_email = models.EmailField(blank=True)
    loan_officer_phone = models.CharField(max_length=20, blank=True)
    submission_method = models.CharField(
        max_length=10, choices=SubmissionMethod.choices, default=SubmissionMethod.EMAIL
    )
    submission_email = models.EmailField(blank=True)
    quirks_notes = models.TextField(blank=True)

    class Meta(TenantModel.Meta):
        constraints = [
            models.UniqueConstraint(fields=["account", "lender"], name="uniq_account_lender")
        ]

    def __str__(self):
        return f"{self.lender.name}"


# LenderFormatTemplate / TemplateVersion (the format library) land in Phase 2
# alongside the rendering engine — see the approved Phase 0 plan §4.
