"""Run the chase cadence sweep: send due waiver follow-ups, flag exhausted
ones for a phone call. Locally: run by hand or from the ops page. In
deployment: a procrastinate periodic task calls the same function."""

from django.core.management.base import BaseCommand

from comms.services import run_chase_sweep


class Command(BaseCommand):
    help = "Send due waiver-chase texts and flag exhausted cadences."

    def handle(self, *args, **options):
        sent, flagged, skipped_quiet = run_chase_sweep()
        self.stdout.write(
            self.style.SUCCESS(
                f"Chase sweep: {sent} sent, {flagged} flagged for call, "
                f"{skipped_quiet} deferred (quiet hours)."
            )
        )
