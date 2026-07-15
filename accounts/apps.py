from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    name = "accounts"

    def ready(self):
        from .rls import ensure_rls

        post_migrate.connect(ensure_rls, weak=False)

        from hijack.signals import hijack_ended, hijack_started

        from .models import audit

        def on_hijack_started(sender, hijacker, hijacked, request, **kwargs):
            audit(
                "impersonation.started",
                actor=hijacker,
                target=hijacked,
                detail={"hijacked_email": hijacked.email},
                account=hijacked.account,
            )

        def on_hijack_ended(sender, hijacker, hijacked, request, **kwargs):
            audit(
                "impersonation.ended",
                actor=hijacker,
                target=hijacked,
                detail={"hijacked_email": hijacked.email},
                account=hijacked.account,
            )

        hijack_started.connect(on_hijack_started, weak=False)
        hijack_ended.connect(on_hijack_ended, weak=False)
