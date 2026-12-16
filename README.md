# DrawDay

Construction draw-package assembly and submission tracking for residential
builders. Your framing draw, submitted the day framing passes.

![DrawDay dashboard](docs/screenshots/dashboard.png)

## What it does

Residential builders get paid in "draws": each time a stage of a house is finished,
they send the bank a package of invoices, lien waivers and inspection proof. Every bank
wants a different format, and a missing waiver can hold up payment for weeks.
DrawDay builds that package automatically:

- **Per-bank templates**: the same job data comes out in each lender's required format, as a PDF
- **Draw checklists**: shows what's missing before you submit (waivers, retainage, inspections)
- **Waiver chasing by text**: texts subcontractors for their lien waivers and collects e-signatures
- **Submission log and dashboard**: tracks every draw from submitted to funded, including days-to-fund
- **Built for many companies at once**: each builder's data is walled off, enforced twice
  (in the app and by database row-level security)

## How I built this with Claude Code

I built DrawDay in about four days by directing Claude Code as my engineering team.
I set the plan and the rules, and checked the work at every step:

- **Plan first.** I started with a written, approved Phase 0 design, then built it in six
  phases (skeleton → templates and PDFs → checklists → texting and e-sign → dashboard →
  hardening). Each phase is one commit you can read in the history.
- **Research before rules.** The domain rules (funds holds, lien agents, retainage, closeout)
  come from research into how construction draws actually work, not guesses.
- **Tests as the safety net.** 100+ automated tests check tenant isolation, money math
  (all amounts in integer cents), checklist rules, PDF output and the texting flow. They run
  on every push in GitHub Actions against real Postgres.
- **Production habits.** Docker setup, deploy docs, health page, audited staff
  impersonation for support, append-only database migrations.

**Stack:** Python, Django 5.2, HTMX, PostgreSQL 16, Docker, GitHub Actions, Twilio, WeasyPrint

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
