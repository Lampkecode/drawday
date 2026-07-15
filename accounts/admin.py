from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from hijack.contrib.admin import HijackUserAdminMixin

from .models import Account, AuditLog, User


class AllAccountsAdminMixin:
    """Django admin is internal/staff-only and cross-tenant by design:
    use the explicit unscoped manager."""

    def get_queryset(self, request):
        qs = self.model.objects_all_accounts.get_queryset()
        ordering = self.get_ordering(request)
        if ordering:
            qs = qs.order_by(*ordering)
        return qs


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ["name", "timezone", "created_at"]
    search_fields = ["name"]


@admin.register(User)
class UserAdmin(HijackUserAdminMixin, DjangoUserAdmin):
    """Impersonate button per user row — internal support workflow.
    Start/stop is recorded in the tenant's AuditLog (accounts/apps.py)."""

    ordering = ["email"]
    list_display = ["email", "name", "account", "role", "is_staff"]
    list_filter = ["role", "is_staff", "account"]
    search_fields = ["email", "name"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("name", "account", "role")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"fields": ("email", "password1", "password2", "name", "account", "role")}),
    )


@admin.register(AuditLog)
class AuditLogAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["created_at", "account", "actor_label", "verb", "target_type", "target_id"]
    list_filter = ["account", "verb"]
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
