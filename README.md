# DrawDay

Construction draw-package assembly and submission tracking for residential
builders. Your framing draw, submitted the day framing passes.

## Local setup (Docker — recommended)

```sh
cp .env.example .env
docker compose up --build
docker compose exec web python manage.py seed_demo
```

App: http://localhost:8000 · Mailpit (outbound email): http://localhost:8025

## Local setup (no Docker — SQLite fallback)

```sh
python -m venv .venv && .venv\Scripts\activate   # Windows (use source .venv/bin/activate elsewhere)
pip install -e .[dev]
copy .env.example .env
python manage.py migrate && python manage.py seed_demo
python manage.py runserver
```

Without `DATABASE_URL` set, the app runs on SQLite — fine for development;
docker-compose, CI, and production all run Postgres 16.

**PDF rendering on Windows** (no Docker/admin needed): WeasyPrint needs the
Pango/GLib native libraries. Fetch them into a project-local, gitignored
`.gtk/` directory once:

```sh
pip install zstandard
python scripts/fetch_gtk_dlls.py
```

Linux (Docker/CI) gets the same libraries from apt — see the Dockerfile.

## Demo logins (from `seed_demo`)

| Who | Email | Password |
|---|---|---|
| Owner, Meadowbrook Homes | dale@meadowbrook.example | `drawday-demo-2026` |
| Office manager, Meadowbrook Homes | renee@meadowbrook.example | `drawday-demo-2026` |
| Owner, Cape Fear Custom Builders | marcus@capefearcustom.example | `drawday-demo-2026` |
| Office manager, Cape Fear Custom Builders | priya@capefearcustom.example | `drawday-demo-2026` |
| Internal admin (staff, cross-tenant) | admin@drawday.local | `drawday-admin-2026` |

## Development

```sh
pytest          # 90+ tests: tenant isolation (incl. Postgres RLS in CI), money
                # math, checklist rules, PDF text-layer snapshots, e-sign, chase
ruff check .    # lint
```

Migrations are append-only from day one — never edit a shipped migration.

## Deploying & operating

- [docs/deploy.md](docs/deploy.md) — Render blueprint (`render.yaml`) or
  single-VM compose; env contract; **backup story**; post-deploy checklist
- [docs/twilio.md](docs/twilio.md) — production SMS setup (A2P 10DLC, webhook)
- Background jobs: `TASKS_EAGER=true` (default) runs inline for dev;
  `false` uses the procrastinate worker (compose/prod), including the
  scheduled chase sweep
- Defense in depth: fail-closed tenant managers + Postgres row-level
  security policies applied automatically post-migrate
- Support: impersonate any user from Django admin (orange banner, fully
  audited), template studio at `/ops/studio/`, health + dead-letter at
  `/ops/health/`

## Architecture (Phase 1 snapshot)

Django 5.2 monolith, server-rendered templates + HTMX, Postgres (SQLite dev
fallback), tenant isolation via fail-closed scoped model managers
(`accounts/tenancy.py`). See the approved Phase 0 plan for the full design:
per-lender format templates (Phase 2), draw checklists (Phase 3), SMS waiver
chase + e-sign (Phase 4), submission log + dashboard (Phase 5).

| App | Owns |
|---|---|
| `accounts` | Account, User, roles, tenancy, AuditLog |
| `lenders` | Lender (global), LenderProfile, format templates (versioned) |
| `jobs` | Job, SOV editor + CSV import, SOVLineItem + change audit |
| `subs` | Subcontractor, SubPayment (waiver ground truth) |
| `draws` | Draw lifecycle, checklist engine, Package |
| `documents` | private file storage (local/S3), intake (HEIC convert, virus-scan hook) |
| `assembly` | template spec schema/registry, snapshot, PDF rendering + package merge |
| `ops` | health page, seed data, template studio (`/ops/studio/`) |
| `core` | money math (integer cents / basis points), task seam, template tags |
