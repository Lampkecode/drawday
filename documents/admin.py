from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import Document


@admin.register(Document)
class DocumentAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["original_name", "account", "content_type", "size", "source", "job", "draw", "created_at"]
    list_filter = ["account", "source", "content_type"]
    readonly_fields = ["sha256", "size", "content_type"]
