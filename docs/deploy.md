# Deploying DrawDay

One person, one platform. Two supported paths: **Render** (default,
`render.yaml` blueprint) or **a single VM with docker-compose**. Both run
the same image: web (gunicorn) + worker (procrastinate) + Postgres 16 +
S3-compatible object storage.

## Environment contract (either path)

| Var | Production value |
|---|---|
| `SECRET_KEY` | long random string (Render generates one) |
| `DEBUG` | `false` |
| `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` | your domain |
| `PUBLIC_BASE_URL` | `https://app.yourdomain.com` — goes into SMS links |
| `DATABASE_URL` | `postgres://…` |
| `TASKS_EAGER` | `false` (queue + worker) |
| `S3_ENDPOINT_URL` / `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` / `S3_BUCKET` | private bucket — never public-read |
| `EMAIL_BACKEND/HOST/PORT/...` | real SMTP (e.g. SES/Postmark) |
| `SMS_TRANSPORT` + `TWILIO_*` | per docs/twilio.md |
| `SENTRY_DSN` | optional error tracking |

## Path A — Render

1. Push the repo to GitHub, then "New → Blueprint" pointing at
   `render.yaml`. It creates the Postgres DB, the web service, and the
   procrastinate worker.
2. Set the unlisted env vars (email, S3, Twilio) on both services.
3. Migrations run on deploy via the container start (web runs
   `migrate` before gunicorn — see Dockerfile CMD note below); the
   post-migrate hook installs the Postgres RLS policies automatically.
4. Seed the first real account from a shell: `python manage.py shell`
   (create Account + owner user), or temporarily `seed_demo` for a
   sandbox environment.

## Path B — single VM (docker-compose)

```sh
cp .env.example .env   # fill in the production values above
docker compose up -d --build      # web + worker + postgres + minio + mailpit
```

Put a TLS proxy in front (Caddy is the least-work option:
`caddy reverse-proxy --from app.yourdomain.com --to localhost:8000`).
Swap mailpit/minio for real SMTP/S3 by env var when ready.

## Backups (do this before the first real tenant)

- **Database** — nightly `pg_dump`:
  - Render: automated daily backups are included on paid Postgres plans;
    additionally schedule `pg_dump "$DATABASE_URL" | gzip >
    drawday-$(date +%F).sql.gz` to S3 from a cron job for offsite copies.
  - VM: `docker compose exec db pg_dump -U drawday drawday | gzip > ...`
    in cron, shipped off the box (rclone → S3/B2).
- **Documents** — S3 bucket versioning ON + lifecycle rule; documents are
  content-addressed (sha256 on every row) so integrity is verifiable.
- **Restore drill**: `psql < dump` into a fresh DB + point a staging env
  at the bucket. Test it once before launch, not during an incident.

## Scheduled work

The procrastinate worker registers the chase-sweep cron (every 20 min)
automatically when `TASKS_EAGER=false` — no external scheduler needed.

## Post-deploy checklist

- [ ] `/ops/health/` green: DB ok, queue depth 0, no failed jobs
- [ ] Log in, impersonate a test user from Django admin, confirm the
      orange banner + audit entries
- [ ] Send a test draw package to yourself by email
- [ ] Twilio webhook configured and STOP tested (docs/twilio.md)
- [ ] Backups restored once successfully
