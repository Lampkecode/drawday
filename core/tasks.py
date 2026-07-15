"""Task dispatch seam.

Cross-cutting requirement: PDF assembly / chase scheduling / inbound SMS
run async with retries. On this codebase every such job is a plain
function dispatched through defer(), so the execution mode is a config
switch, not an architecture change:

- TASKS_EAGER=true  (default): run inline — correct behavior, no infra.
- TASKS_EAGER=false: defer to procrastinate (Postgres). Wired when the
  first deployment target lands (Phase 4/6); until then failing loudly
  beats silently dropping jobs.
"""

from django.conf import settings


def defer(func, **kwargs):
    if settings.TASKS_EAGER:
        return func(**kwargs)
    raise NotImplementedError(
        "TASKS_EAGER=false requires the procrastinate worker wiring "
        "(arrives with the deployment phase). Run with TASKS_EAGER=true."
    )
