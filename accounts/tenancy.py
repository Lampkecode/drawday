"""Multi-tenancy core.

Every business table carries account_id. The default manager on tenant
models FAILS CLOSED: outside a tenant context it raises TenantScopeError
rather than silently returning all rows. Cross-tenant access must be
explicit via `objects_all_accounts` (admin/ops code paths only).

Postgres row-level security is layered on top in Phase 6; this manager
scoping is the primary, testable line of defense from day 1.
"""

from contextlib import contextmanager
from contextvars import ContextVar

from django.db import models
from django.http import Http404

_current_account: ContextVar = ContextVar("drawday_current_account", default=None)


class TenantScopeError(Exception):
    """A tenant-scoped query ran with no account in context."""


def get_current_account():
    return _current_account.get()


def require_current_account():
    account = _current_account.get()
    if account is None:
        raise TenantScopeError(
            "No account in tenant context. Wrap in tenant_context(account) or use "
            "objects_all_accounts for explicit cross-tenant access."
        )
    return account


@contextmanager
def tenant_context(account):
    token = _current_account.set(account)
    try:
        yield
    finally:
        _current_account.reset(token)


class TenantManager(models.Manager):
    """Default manager for tenant models: always filtered to the current account."""

    def get_queryset(self):
        return super().get_queryset().filter(account=require_current_account())


class TenantModel(models.Model):
    """Abstract base for every tenant-owned table.

    `objects` is tenant-scoped and fails closed; `objects_all_accounts` is the
    explicit escape hatch. base/default manager stay unscoped so Django
    internals (admin, related descriptors, cascades) never trip the scope
    guard — application code should only ever touch `objects`.
    """

    account = models.ForeignKey(
        "accounts.Account", on_delete=models.CASCADE, related_name="%(class)s_set"
    )

    objects_all_accounts = models.Manager()
    objects = TenantManager()

    class Meta:
        abstract = True
        base_manager_name = "objects_all_accounts"
        default_manager_name = "objects_all_accounts"

    def save(self, *args, **kwargs):
        # Auto-stamp the tenant on create so app code can't forget it.
        if self.account_id is None:
            self.account = require_current_account()
        return super().save(*args, **kwargs)


class TenantMiddleware:
    """Bind the request's tenant context for the duration of the request.

    Staff (internal admin) users have no account; they operate cross-tenant
    through the Django admin / ops views, which use objects_all_accounts
    explicitly. Impersonation (Phase 6) will set a tenant context on top.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .rls import set_connection_account

        user = getattr(request, "user", None)
        account = getattr(user, "account", None) if user is not None and user.is_authenticated else None
        request.account = account
        if account is not None:
            with tenant_context(account):
                # Belt-and-braces: bind the tenant on the DB connection so
                # Postgres RLS enforces isolation beneath the ORM (no-op on
                # SQLite; see accounts/rls.py).
                set_connection_account(account.pk)
                try:
                    return self.get_response(request)
                finally:
                    set_connection_account(None)
        return self.get_response(request)


class TenantRequiredMixin:
    """View mixin: authenticated AND attached to a builder account."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            from django.contrib.auth.views import redirect_to_login

            return redirect_to_login(request.get_full_path())
        if request.account is None:
            # Staff without impersonation, or a misconfigured user: nothing to show.
            raise Http404
        return super().dispatch(request, *args, **kwargs)
