"""Postgres row-level security — the second line of defense behind the
fail-closed tenant managers (Phase 0 plan: manager scoping first, RLS
belt-and-braces in hardening).

Model: when the request middleware has bound a tenant, the connection
carries `drawday.account_id`, and Postgres itself refuses rows from other
accounts even if application code somehow bypassed the scoped manager.
When the GUC is unset (migrations, admin/ops cross-tenant paths, worker
jobs), policies allow all rows and the application-layer guard remains
the enforcement line.

Wired via post_migrate so every current and future TenantModel table gets
policies without hand-written migrations. No-op on SQLite.
"""

import logging

from django.apps import apps as django_apps
from django.db import connection

logger = logging.getLogger("drawday.rls")

POLICY = "drawday_tenant_isolation"


def tenant_tables():
    from accounts.tenancy import TenantModel

    return sorted(
        model._meta.db_table
        for model in django_apps.get_models()
        if issubclass(model, TenantModel) and not model._meta.abstract
    )


def ensure_rls(sender=None, **kwargs):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        for table in tenant_tables():
            cursor.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
            # FORCE so the table owner (the app's own role) is subject too.
            cursor.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
            cursor.execute(f'DROP POLICY IF EXISTS {POLICY} ON "{table}"')
            # NULLIF guards the ::bigint cast: after a session RESET the GUC
            # reads as '' (not NULL), and SQL gives no OR short-circuit
            # guarantee — a bare cast of '' aborts every later query on the
            # connection. NULL::bigint is always safe.
            cursor.execute(
                f'CREATE POLICY {POLICY} ON "{table}" USING ('
                "NULLIF(current_setting('drawday.account_id', true), '') IS NULL "
                "OR account_id = NULLIF(current_setting('drawday.account_id', true), '')::bigint)"
            )
    logger.info("RLS policies ensured on %d tenant tables", len(tenant_tables()))


def set_connection_account(account_id):
    """Bind/unbind the tenant on the current DB connection (request scope)."""
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        if account_id is None:
            cursor.execute("RESET drawday.account_id")
        else:
            cursor.execute("SELECT set_config('drawday.account_id', %s, false)", [str(account_id)])
