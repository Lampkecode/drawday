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


class LenderFormatTemplate(models.Model):
    """A bank's draw-package format. GLOBAL like Lender — the library
    compounds across builders. The actual layout lives in versioned,
    immutable TemplateVersion specs."""

    lender = models.ForeignKey(Lender, on_delete=models.CASCADE, related_name="format_templates")
    name = models.CharField(max_length=200)  # e.g. "Residential Construction Draw"
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lender", "name"], name="uniq_template_name_per_lender")
        ]

    def __str__(self):
        return f"{self.lender.name} — {self.name}"

    @property
    def active_version(self):
        return self.versions.filter(is_active=True).order_by("-version").first()


class TemplateVersion(models.Model):
    """One immutable published revision of a template spec (banks change
    requirements; draws pin the version they were assembled with)."""

    template = models.ForeignKey(
        LenderFormatTemplate, on_delete=models.CASCADE, related_name="versions"
    )
    version = models.PositiveIntegerField()
    spec = models.JSONField()  # validated against assembly.schema.TEMPLATE_SPEC_SCHEMA
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["template", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["template", "version"], name="uniq_template_version")
        ]

    def __str__(self):
        return f"{self.template} v{self.version}"

    @property
    def display_name(self):
        return f"{self.template.lender.name} — {self.template.name} (v{self.version})"
