from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import SOV, Job, SOVLineItem, SOVLineItemChange


class SOVLineItemInline(admin.TabularInline):
    model = SOVLineItem
    extra = 0

    def get_queryset(self, request):
        return SOVLineItem.objects_all_accounts.get_queryset()


@admin.register(Job)
class JobAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["name", "account", "city", "status", "loan_amount_cents"]
    list_filter = ["account", "status"]
    search_fields = ["name", "address"]


@admin.register(SOV)
class SOVAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["job", "account", "updated_at"]
    inlines = [SOVLineItemInline]


@admin.register(SOVLineItemChange)
class SOVLineItemChangeAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["line_item", "field", "old_value", "new_value", "changed_by", "created_at"]
