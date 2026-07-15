from django.apps import AppConfig
from django.conf import settings


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        # Import modules that declare @task so the registry is populated
        # in every process (web defers, worker executes).
        import assembly.assemble  # noqa: F401
        import comms.services  # noqa: F401

        if settings.TASKS_EAGER:
            return

        from procrastinate.contrib.django import app

        from .tasks import TASK_REGISTRY

        for name, func in TASK_REGISTRY.items():
            if name not in app.tasks:
                app.task(name=name, retry=3)(func)

        # Chase cadence sweep every 20 minutes (quiet hours are enforced
        # inside the sweep itself, per account timezone).
        @app.periodic(cron="*/20 * * * *")
        @app.task(name="core.periodic_chase_sweep", queueing_lock="chase_sweep")
        def periodic_chase_sweep(timestamp):
            from comms.services import run_chase_sweep

            return run_chase_sweep()
