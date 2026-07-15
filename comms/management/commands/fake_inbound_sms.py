"""Simulate a subcontractor texting the account's number — the dev-mode
counterpart of the Twilio webhook. Lets the full photo-by-text and STOP
flows run with no Twilio account.

Examples:
    python manage.py fake_inbound_sms +19195550141 --to +15550100001 --body "JOB12"
    python manage.py fake_inbound_sms +19195550141 --to +15550100001 --media photo.jpg
    python manage.py fake_inbound_sms +19195550141 --to +15550100001 --body STOP
"""

import mimetypes
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from comms.services import process_inbound


class Command(BaseCommand):
    help = "Simulate an inbound SMS/MMS (dev fake for the Twilio webhook)."

    def add_arguments(self, parser):
        parser.add_argument("from_number")
        parser.add_argument("--to", required=True, help="Account's Twilio number")
        parser.add_argument("--body", default="")
        parser.add_argument("--media", action="append", default=[], help="Path to an image file")

    def handle(self, *args, **options):
        blobs = {}
        media = []
        for path_str in options["media"]:
            path = Path(path_str)
            if not path.is_file():
                raise CommandError(f"No such file: {path}")
            url = f"fake://{path.name}"
            blobs[url] = path.read_bytes()
            media.append(
                {
                    "url": url,
                    "content_type": mimetypes.guess_type(path.name)[0] or "image/jpeg",
                    "name": path.name,
                }
            )

        message = process_inbound(
            from_number=options["from_number"],
            to_number=options["to"],
            body=options["body"],
            media=media,
            fetch=lambda url: blobs[url],
        )
        if message is None:
            raise CommandError("No account owns that inbound number (Account.twilio_number).")
        self.stdout.write(
            self.style.SUCCESS(
                f"Inbound stored: message #{message.pk} "
                f"(draw={message.draw_id}, item={message.checklist_item_id}, "
                f"triage={message.needs_triage})"
            )
        )
