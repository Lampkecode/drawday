from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import Lender, LenderProfile, TemplateRequest


@admin.register(TemplateRequest)
class TemplateRequestAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["lender_name", "account", "status", "created_by", "created_at", "template"]
    list_filter = ["status", "account"]


@admin.register(Lender)
class LenderAdmin(admin.ModelAdmin):
    list_display = ["name", "region"]
    search_fields = ["name"]


@admin.register(LenderProfile)
class LenderProfileAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["lender", "account", "submission_method", "loan_officer_name"]
    list_filter = ["account", "lender"]
