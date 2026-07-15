from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import Draw


@admin.register(Draw)
class DrawAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["job", "number", "status", "amount_requested_cents", "submitted_at", "funded_at"]
    list_filter = ["account", "status"]
