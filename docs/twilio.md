# Twilio production setup

Dev never needs Twilio: `SMS_TRANSPORT=console` (the default) prints sends
to the console and logs them to the Message table, and
`python manage.py fake_inbound_sms` simulates sub replies/photos.

## 1. Account + phone number

1. Create a Twilio account, buy a local NC number per builder account
   (SMS + MMS capable). Put it on `Account.twilio_number` in Django admin
   (E.164, e.g. `+19195551234`).
2. **A2P 10DLC registration is mandatory** for application SMS to US
   numbers: register a brand + campaign (use case: "account notifications /
   document requests"). Unregistered traffic gets filtered.

## 2. Environment variables

```
SMS_TRANSPORT=twilio
TWILIO_ACCOUNT_SID=ACxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxx
DEFAULT_SMS_FROM=+19195551234        # fallback when an account has no number
PUBLIC_BASE_URL=https://app.drawday.example   # absolute links in texts
```

## 3. Inbound webhook

In the Twilio console, set the number's Messaging webhook (HTTP POST) to:

```
https://app.drawday.example/comms/inbound/twilio/
```

The endpoint validates `X-Twilio-Signature` against `TWILIO_AUTH_TOKEN`
(rejects forgeries with 403), handles STOP-family keywords (recorded on the
Subcontractor + Twilio's own carrier-level block), and pulls MMS media over
authenticated requests.

## 4. Compliance notes

- Every chase text ends with "Reply STOP to opt out"; Twilio enforces STOP
  at the carrier level and DrawDay records `sms_opt_out(_at)` — opted-out
  subs are skipped by the chase engine and the UI says "call instead."
- Quiet hours are enforced account-locally (default 8am–8pm) before any
  automated send.
- Chase cadence default is day 0 / +2 / +4 then a "call them" flag;
  override per account in `Account.settings["chase"]`.

## 5. Scheduling the sweep

Production runs `run_chase_sweep()` periodically (procrastinate periodic
task — wired in the deployment phase; any scheduler calling
`python manage.py chase_sweep` every 15–30 min works meanwhile).
