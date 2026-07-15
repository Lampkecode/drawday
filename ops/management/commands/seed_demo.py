"""Seed realistic demo data: 2 NC builders, 6 jobs, 3 lenders, subs,
payments, and in-progress draws. Deterministic (no randomness) so demos
and tests always look the same; dates are relative to now so "days in
flight" style numbers stay alive.

    python manage.py seed_demo [--reset]
"""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Account, User
from accounts.tenancy import tenant_context
from core.money import apply_bps
from draws.models import Draw
from jobs.models import SOV, Job, SOVLineItem
from lenders.models import Lender, LenderProfile
from lenders.services import install_library_templates, install_sample_templates
from subs.models import Subcontractor, SubPayment

DEMO_PASSWORD = "drawday-demo-2026"
ADMIN_EMAIL = "admin@drawday.local"
ADMIN_PASSWORD = "drawday-admin-2026"

# (description, division, weight in % of construction budget ×100)
SOV_TEMPLATE = [
    ("Permits & fees", "General Requirements", 250),
    ("Site work & clearing", "Sitework", 350),
    ("Footings & foundation", "Concrete", 700),
    ("Slab / flatwork", "Concrete", 300),
    ("Framing labor", "Wood & Plastics", 900),
    ("Framing materials", "Wood & Plastics", 1000),
    ("Windows & exterior doors", "Doors & Windows", 500),
    ("Roofing", "Thermal & Moisture", 450),
    ("Siding & exterior trim", "Thermal & Moisture", 500),
    ("Plumbing rough-in", "Mechanical", 400),
    ("Electrical rough-in", "Electrical", 400),
    ("HVAC rough-in", "Mechanical", 400),
    ("Insulation", "Thermal & Moisture", 200),
    ("Drywall", "Finishes", 450),
    ("Interior trim & doors", "Finishes", 450),
    ("Cabinets & countertops", "Finishes", 550),
    ("Paint", "Finishes", 300),
    ("Flooring", "Finishes", 450),
    ("Plumbing trim", "Mechanical", 150),
    ("Electrical trim & fixtures", "Electrical", 200),
    ("HVAC trim", "Mechanical", 100),
    ("Appliances", "Equipment", 250),
    ("Driveway & walks", "Sitework", 300),
    ("Landscaping & final grade", "Sitework", 250),
    ("Contingency", "General Requirements", 200),
]
assert sum(w for _, _, w in SOV_TEMPLATE) == 10_000  # weights are bps of budget


class Command(BaseCommand):
    help = "Load demo data (2 builders, 6 jobs, 3 lenders, subs, draws)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo accounts first")

    @transaction.atomic
    def handle(self, *args, **options):
        existing = Account.objects.filter(name__in=["Meadowbrook Homes", "Cape Fear Custom Builders"])
        if existing.exists():
            if not options["reset"]:
                raise CommandError("Demo accounts already exist. Re-run with --reset to recreate.")
            # PROTECT FKs (Job→LenderProfile, SubPayment→Subcontractor,
            # Package→Document, Waiver→Document) require deleting in
            # dependency order before the account cascade.
            from draws.models import Package
            from subs.models import Waiver

            Waiver.objects_all_accounts.filter(account__in=existing).delete()
            Package.objects_all_accounts.filter(account__in=existing).delete()
            SubPayment.objects_all_accounts.filter(account__in=existing).delete()
            Job.objects_all_accounts.filter(account__in=existing).delete()
            existing.delete()

        lenders = self._lenders()
        install_sample_templates()
        install_library_templates()
        self._admin_user()
        now = timezone.now()

        meadowbrook = self._account(
            name="Meadowbrook Homes",
            users=[
                ("Dale Whitfield", "dale@meadowbrook.example", User.Role.OWNER),
                ("Renee Caudill", "renee@meadowbrook.example", User.Role.OFFICE_MANAGER),
            ],
        )
        with tenant_context(meadowbrook):
            profiles = self._profiles(
                meadowbrook,
                [
                    (lenders["First Pine Bank"], "Tom Berrier", "tberrier@firstpine.example"),
                    (lenders["Carolina Regional Bank"], "Angela Moss", "amoss@carolinaregional.example"),
                ],
            )
            subs = self._subs(
                [
                    ("Ramirez Framing Co", "Framing", "+19195550141"),
                    ("Triangle Roofing & Gutter", "Roofing", "+19195550172"),
                    ("Old North Electric", "Electrical", "+19195550118"),
                    ("Bunn Brothers Plumbing", "Plumbing", "+19195550163"),
                    ("Comfort Zone Heating & Air", "HVAC", "+19195550187"),
                    ("Piedmont Drywall LLC", "Drywall", "+19195550125"),
                    ("Apex Grading & Septic", "Sitework", "+19195550154"),
                    ("Carolina Custom Cabinets", "Cabinets", "+19195550196"),
                ]
            )
            self._job(
                name="Lot 14 – Holly Glen", address="412 Longleaf Dr", city="Apex",
                entity="Holly Glen 14 LLC", profile=profiles[0], loan=52_500_000, rate=1050,
                pct_complete=6500, pct_drawn=5200,
                draws=[
                    dict(number=1, status=Draw.Status.FUNDED, req_bps=1800, submitted=now - timedelta(days=94), funded=now - timedelta(days=88)),
                    dict(number=2, status=Draw.Status.FUNDED, req_bps=1900, submitted=now - timedelta(days=55), funded=now - timedelta(days=48)),
                    dict(number=3, status=Draw.Status.FUNDED, req_bps=1500, submitted=now - timedelta(days=21), funded=now - timedelta(days=16)),
                    dict(number=4, status=Draw.Status.SUBMITTED, req_bps=1300, submitted=now - timedelta(days=4)),
                ],
                subs=subs, now=now,
            )
            self._job(
                name="Lot 22 – Holly Glen", address="431 Longleaf Dr", city="Apex",
                entity="Holly Glen 22 LLC", profile=profiles[0], loan=48_000_000, rate=1050,
                pct_complete=3800, pct_drawn=2100,
                draws=[
                    dict(number=1, status=Draw.Status.FUNDED, req_bps=2100, submitted=now - timedelta(days=40), funded=now - timedelta(days=33)),
                    dict(number=2, status=Draw.Status.RETURNED, req_bps=1700, submitted=now - timedelta(days=9),
                         returned_reason=Draw.ReturnReason.MISSING_WAIVER,
                         returned_note="Unconditional waiver missing for Bunn Brothers Plumbing"),
                ],
                subs=subs, now=now,
            )
            self._job(
                name="1108 Kildaire Farm Rd", address="1108 Kildaire Farm Rd", city="Cary",
                entity="KFR Build LLC", profile=profiles[1], loan=71_500_000, rate=975,
                pct_complete=8200, pct_drawn=7400,
                draws=[
                    dict(number=1, status=Draw.Status.FUNDED, req_bps=2000, submitted=now - timedelta(days=150), funded=now - timedelta(days=141)),
                    dict(number=2, status=Draw.Status.FUNDED, req_bps=2200, submitted=now - timedelta(days=104), funded=now - timedelta(days=96)),
                    dict(number=3, status=Draw.Status.FUNDED, req_bps=1800, submitted=now - timedelta(days=62), funded=now - timedelta(days=53)),
                    dict(number=4, status=Draw.Status.FUNDED, req_bps=1400, submitted=now - timedelta(days=25), funded=now - timedelta(days=17)),
                    dict(number=5, status=Draw.Status.DRAFT, req_bps=800),
                ],
                subs=subs, now=now,
            )
            self._job(
                name="Lot 3 – Sutton Pines", address="88 Sutton Pines Ct", city="Fuquay-Varina",
                entity="Sutton Pines 3 LLC", profile=profiles[0], loan=39_500_000, rate=1125,
                pct_complete=1200, pct_drawn=0,
                draws=[dict(number=1, status=Draw.Status.ASSEMBLING, req_bps=1200)],
                subs=subs, now=now,
            )

        capefear = self._account(
            name="Cape Fear Custom Builders",
            users=[
                ("Marcus Teague", "marcus@capefearcustom.example", User.Role.OWNER),
                ("Priya Shah", "priya@capefearcustom.example", User.Role.OFFICE_MANAGER),
            ],
        )
        with tenant_context(capefear):
            profiles = self._profiles(
                capefear,
                [
                    (lenders["Blue Ridge Savings"], "Walt Freeman", "wfreeman@blueridgesavings.example"),
                    (lenders["First Pine Bank"], "Dana Hollis", "dhollis@firstpine.example"),
                ],
            )
            subs = self._subs(
                [
                    ("Coastal Framing Systems", "Framing", "+19105550133"),
                    ("Port City Plumbing", "Plumbing", "+19105550177"),
                    ("Azalea Electric Co", "Electrical", "+19105550149"),
                    ("Seabreeze HVAC", "HVAC", "+19105550162"),
                    ("Masonboro Roofing", "Roofing", "+19105550185"),
                ]
            )
            self._job(
                name="217 Middle Sound Loop", address="217 Middle Sound Loop Rd", city="Wilmington",
                entity="Teague Homes of NC LLC", profile=profiles[0], loan=94_000_000, rate=950,
                pct_complete=5400, pct_drawn=4100,
                draws=[
                    dict(number=1, status=Draw.Status.FUNDED, req_bps=2200, submitted=now - timedelta(days=77), funded=now - timedelta(days=70)),
                    dict(number=2, status=Draw.Status.FUNDED, req_bps=1900, submitted=now - timedelta(days=34), funded=now - timedelta(days=29)),
                    dict(number=3, status=Draw.Status.SUBMITTED, req_bps=1300, submitted=now - timedelta(days=6)),
                ],
                subs=subs, now=now,
            )
            self._job(
                name="Lot 9 – Marsh Oaks", address="6520 Marsh Oaks Dr", city="Wilmington",
                entity="Teague Homes of NC LLC", profile=profiles[1], loan=58_500_000, rate=1075,
                pct_complete=2600, pct_drawn=1800,
                draws=[
                    dict(number=1, status=Draw.Status.FUNDED, req_bps=1800, submitted=now - timedelta(days=28), funded=now - timedelta(days=22)),
                    dict(number=2, status=Draw.Status.DRAFT, req_bps=800),
                ],
                subs=subs, now=now,
            )

        self.stdout.write(self.style.SUCCESS("Demo data loaded."))
        self.stdout.write(f"  Builder logins (password: {DEMO_PASSWORD}):")
        for email in [
            "dale@meadowbrook.example", "renee@meadowbrook.example",
            "marcus@capefearcustom.example", "priya@capefearcustom.example",
        ]:
            self.stdout.write(f"    {email}")
        self.stdout.write(f"  Internal admin: {ADMIN_EMAIL} / {ADMIN_PASSWORD}")

    # ── helpers ──────────────────────────────────────────────────────────

    def _lenders(self):
        lenders = {}
        for name, region in [
            ("First Pine Bank", "Raleigh–Durham"),
            ("Carolina Regional Bank", "Charlotte"),
            ("Blue Ridge Savings", "Asheville"),
        ]:
            lenders[name], _ = Lender.objects.get_or_create(name=name, defaults={"region": region})
        return lenders

    def _admin_user(self):
        if not User.objects.filter(email=ADMIN_EMAIL).exists():
            User.objects.create_superuser(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, name="DrawDay Admin")

    _twilio_numbers = iter(["+15550100001", "+15550100002"])

    def _account(self, name, users):
        account = Account.objects.create(
            name=name, twilio_number=next(self._twilio_numbers, "")
        )
        for full_name, email, role in users:
            User.objects.create_user(
                email=email, password=DEMO_PASSWORD, name=full_name, account=account, role=role
            )
        return account

    def _profiles(self, account, entries):
        return [
            LenderProfile.objects_all_accounts.create(
                account=account,
                lender=lender,
                loan_officer_name=officer,
                loan_officer_email=email,
                submission_method=LenderProfile.SubmissionMethod.EMAIL,
                submission_email=f"draws@{email.split('@')[1]}",
            )
            for lender, officer, email in entries
        ]

    def _subs(self, entries):
        return [
            Subcontractor.objects.create(name=name, trade=trade, phone=phone)
            for name, trade, phone in entries
        ]

    def _job(self, *, name, address, city, entity, profile, loan, rate,
             pct_complete, pct_drawn, draws, subs, now):
        """Create a job with a scaled SOV and consistent draw history.

        pct_complete/pct_drawn are whole-job bps used to stage each line:
        early divisions complete first, so lines are filled front-to-back.
        """
        job = Job.objects.create(
            name=name, address=address, city=city, entity_name=entity,
            lender_profile=profile, loan_amount_cents=loan, interest_rate_bps=rate,
        )
        sov = SOV.objects.create(job=job)

        construction_budget = apply_bps(loan, 9_000)  # ~90% of loan; rest is interest reserve etc.
        remaining_complete = apply_bps(construction_budget, pct_complete)
        remaining_drawn = apply_bps(construction_budget, pct_drawn)
        for position, (description, division, weight_bps) in enumerate(SOV_TEMPLATE, start=1):
            budget = apply_bps(construction_budget, weight_bps)
            completed = min(budget, remaining_complete)
            drawn = min(completed, remaining_drawn)
            remaining_complete -= completed
            remaining_drawn -= drawn
            pct_bps = (completed * 10_000) // budget if budget else 0
            SOVLineItem.objects.create(
                sov=sov, position=position, description=description, division=division,
                budget_cents=budget, pct_complete_bps=pct_bps, previously_drawn_cents=drawn,
            )

        from draws.services import generate_checklist, pick_template_version

        template_version = pick_template_version(job)
        for spec in draws:
            draw = Draw.objects.create(
                job=job,
                number=spec["number"],
                status=spec["status"],
                template_version=template_version,
                amount_requested_cents=apply_bps(loan, spec["req_bps"]),
                submitted_at=spec.get("submitted"),
                funded_at=spec.get("funded"),
                returned_reason=spec.get("returned_reason", ""),
                returned_note=spec.get("returned_note", ""),
            )
            # A few sub payments per funded draw so waiver generation (Phase 3)
            # has ground truth to chew on.
            if spec["status"] == Draw.Status.FUNDED:
                for offset, sub in enumerate(subs[: 2 + spec["number"] % 2]):
                    SubPayment.objects.create(
                        subcontractor=sub,
                        job=job,
                        amount_cents=apply_bps(draw.amount_requested_cents, 2_500 + offset * 500),
                        paid_date=(draw.funded_at + timedelta(days=2 + offset)).date(),
                        waivered_in_draw=draw if spec["number"] > 1 else None,
                        memo=f"Draw {draw.number} payout",
                    )
            # Submission history so days-to-fund has data on day one.
            from draws.models import SubmissionLogEntry

            def log(event, occurred_at, log_draw=draw, **kwargs):
                SubmissionLogEntry.objects_all_accounts.create(
                    account=job.account, draw=log_draw, event=event,
                    occurred_at=occurred_at, **kwargs,
                )

            if draw.submitted_at:
                log(SubmissionLogEntry.Event.SUBMITTED, draw.submitted_at,
                    method="email", recipient=job.lender_profile.submission_email)
            if spec["status"] == Draw.Status.RETURNED:
                log(SubmissionLogEntry.Event.RETURNED, draw.submitted_at + timedelta(days=3),
                    reason=draw.returned_reason, note=draw.returned_note)
            if draw.funded_at:
                log(SubmissionLogEntry.Event.FUNDED, draw.funded_at)

            # In-progress draws get their checklist generated, so the demo
            # opens on a working chase board.
            if spec["status"] in (Draw.Status.DRAFT, Draw.Status.ASSEMBLING):
                generate_checklist(draw)
        return job
