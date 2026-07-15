from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import ChecklistItem, Draw, Package


@admin.register(Draw)
class DrawAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["job", "number", "status", "amount_requested_cents", "submitted_at", "funded_at"]
    list_filter = ["account", "status"]


@admin.register(ChecklistItem)
class ChecklistItemAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["title", "draw", "type", "status", "subcontractor", "rule_key"]
    list_filter = ["account", "type", "status"]


@admin.register(Package)
class PackageAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["draw", "created_at", "created_by", "snapshot_sha256", "override_reason"]
    readonly_fields = ["input_snapshot", "manifest", "snapshot_sha256"]
