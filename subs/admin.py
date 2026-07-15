from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import Subcontractor, SubPayment


@admin.register(Subcontractor)
class SubcontractorAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["name", "trade", "phone", "account", "sms_opt_out"]
    list_filter = ["account", "trade"]
    search_fields = ["name"]


@admin.register(SubPayment)
class SubPaymentAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["subcontractor", "job", "amount_cents", "paid_date", "waivered_in_draw"]
    list_filter = ["account"]
