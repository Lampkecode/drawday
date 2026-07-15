from django.contrib import admin

from accounts.admin import AllAccountsAdminMixin

from .models import Message


@admin.register(Message)
class MessageAdmin(AllAccountsAdminMixin, admin.ModelAdmin):
    list_display = ["created_at", "account", "direction", "channel", "to_number",
                    "from_number", "status", "needs_triage", "checklist_item"]
    list_filter = ["account", "direction", "status", "needs_triage"]
    readonly_fields = [f.name for f in Message._meta.fields]
