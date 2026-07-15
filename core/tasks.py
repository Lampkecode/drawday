"""Task dispatch seam.

Every background job is a plain function registered with @task and invoked
through defer(). Execution mode is config, not architecture:

- TASKS_EAGER=true  (default; dev/SQLite): run inline.
- TASKS_EAGER=false (Postgres deployments): defer onto procrastinate;
  a worker process (`manage.py procrastinate worker`) executes with
  retries, and the ops page reads queue depth / failed jobs from the
  procrastinate tables.

Periodic work (chase sweep) registers a cron in core.apps when the queue
is active.
"""

from django.conf import settings

TASK_REGISTRY = {}


def task_name(func):
    return f"{func.__module__}.{func.__name__}"


def task(func):
    """Register a function as deferrable. Keep signatures JSON-serializable
    keyword arguments only (ids, strings) — they cross the queue."""
    TASK_REGISTRY[task_name(func)] = func
    return func


def defer(func, **kwargs):
    if settings.TASKS_EAGER:
        return func(**kwargs)
    name = task_name(func)
    if name not in TASK_REGISTRY:
        raise RuntimeError(f"{name} is not registered with @core.tasks.task")
    from procrastinate.contrib.django import app

    return app.tasks[name].defer(**kwargs)
