from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import Lender, LenderProfile


@admin.register(Lender)
class LenderAdmin(admin.ModelAdmin):
    list_display = ["name", "region"]
    search_fields = ["name"]


@admin.register(LenderProfile)
class LenderProfileAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["lender", "account", "submission_method", "loan_officer_name"]
    list_filter = ["account", "lender"]
