from django.views.generic import TemplateView

from .tenancy import TenantRequiredMixin


class CompanyView(TenantRequiredMixin, TemplateView):
    """Company settings: team list now; lender profiles & chase settings later."""

    template_name = "accounts/company.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["team"] = self.request.account.users.order_by("role", "email")
        return ctx
