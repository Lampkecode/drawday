from django import forms

from core import money
from lenders.models import LenderProfile

from .models import Job


class DollarsField(forms.CharField):
    """Accepts "$425,000" / "425000" style input, stores integer cents."""

    def __init__(self, **kwargs):
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal"}))
        super().__init__(**kwargs)

    def to_python(self, value):
        value = super().to_python(value)
        if value in self.empty_values:
            return None
        try:
            return money.parse_dollars(value)
        except ValueError as exc:
            raise forms.ValidationError("Enter a dollar amount, e.g. 425,000.") from exc

    def prepare_value(self, value):
        if isinstance(value, int):
            return money.cents_to_display(value).lstrip("$")
        return value


class PercentRateField(forms.CharField):
    """Accepts "10.5" (percent), stores integer basis points."""

    def to_python(self, value):
        value = super().to_python(value)
        if value in self.empty_values:
            return None
        try:
            return money.parse_percent_bps(value)
        except ValueError as exc:
            raise forms.ValidationError("Enter a rate between 0 and 100, e.g. 10.5") from exc

    def prepare_value(self, value):
        if isinstance(value, int):
            return money.bps_to_display(value).rstrip("%")
        return value


class JobForm(forms.ModelForm):
    loan_amount_cents = DollarsField(label="Loan amount")
    interest_rate_bps = PercentRateField(label="Interest rate (%)")

    class Meta:
        model = Job
        fields = [
            "name",
            "address",
            "city",
            "state",
            "entity_name",
            "lender_profile",
            "loan_amount_cents",
            "interest_rate_bps",
            "lien_agent_name",
            "lien_agent_entry",
            "status",
        ]
        labels = {
            "lien_agent_name": "Lien agent (LiensNC)",
            "lien_agent_entry": "LiensNC entry # / link",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Tenant-scoped choices only — never show another builder's lender profiles.
        self.fields["lender_profile"].queryset = LenderProfile.objects.select_related("lender")
        self.fields["lender_profile"].label_from_instance = lambda p: p.lender.name
