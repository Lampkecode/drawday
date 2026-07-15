"""SMS transport seam (spec cross-cutting requirement): the full chase /
sign / photo flow must be testable without a Twilio account.

- ConsoleDbTransport (default in dev): prints to the console and marks the
  Message row sent. Nothing leaves the machine.
- TwilioTransport: real sends via the Twilio REST API. Selected by setting
  SMS_TRANSPORT=twilio + credentials in env (see docs/twilio.md).
"""

import logging

from django.conf import settings

logger = logging.getLogger("drawday.sms")


class ConsoleDbTransport:
    def send(self, message):
        logger.info(
            "FAKE SMS to %s: %s", message.to_number, message.body.replace("\n", " | ")
        )
        message.status = message.Status.SENT
        message.external_sid = f"FAKE-{message.pk}"
        message.save(update_fields=["status", "external_sid"])
        return message


class TwilioTransport:
    def send(self, message):
        from twilio.rest import Client

        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        try:
            result = client.messages.create(
                to=message.to_number,
                from_=message.from_number,
                body=message.body,
            )
        except Exception as exc:  # delivery failures surface on the ops page
            message.status = message.Status.FAILED
            message.error = str(exc)[:300]
            message.save(update_fields=["status", "error"])
            logger.error("Twilio send failed to %s: %s", message.to_number, exc)
            return message
        message.status = message.Status.SENT
        message.external_sid = result.sid
        message.save(update_fields=["status", "external_sid"])
        return message


def get_transport():
    if settings.SMS_TRANSPORT == "twilio":
        return TwilioTransport()
    return ConsoleDbTransport()
