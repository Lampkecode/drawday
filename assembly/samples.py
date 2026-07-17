"""Three realistic sample lender templates proving the engine is general
before real bank formats exist (Phase 0 plan §4.5), plus a synthetic
snapshot for the template studio's live preview.

Invented regional-bank variations:
  1. First Pine Bank      — flat SOV, bank's own column order/labels
  2. Carolina Regional    — different columns, notarized cover affidavit,
                            waivers ahead of invoices
  3. Blue Ridge Savings   — landscape, CSI-style division grouping with
                            subtotals
"""

FIRST_PINE_SPEC = {
    "meta": {
        "display_name": "First Pine Bank — Residential Construction Draw",
        "notes": "Flat schedule; bank wants 'Balance to Finish' as last column.",
    },
    "page": {"size": "letter", "orientation": "portrait", "margins_in": [0.6, 0.6]},
    "cover_sheet": {
        "enabled": True,
        "title": "Construction Draw Request",
        "fields": [
            {"source": "job.full_address", "label": "Property"},
            {"source": "job.entity_name", "label": "Borrower"},
            {"source": "account.name", "label": "Builder"},
            {"source": "draw.number", "label": "Draw Number"},
            {"source": "job.loan_amount", "label": "Loan Amount"},
            {"source": "computed.total_current_request", "label": "Amount Requested This Draw"},
            {"source": "computed.total_previously_drawn", "label": "Previously Disbursed"},
        ],
        "signature_blocks": ["borrower"],
    },
    "sov_layout": {
        "title": "Schedule of Values",
        "columns": [
            {"field": "position", "label": "No.", "width": "5%", "align": "center"},
            {"field": "description", "label": "Item of Work", "width": "29%", "align": "left"},
            {"field": "budget", "label": "Contract Amount"},
            {"field": "pct_complete", "label": "% Comp", "width": "8%"},
            {"field": "previously_drawn", "label": "Previously Disbursed"},
            {"field": "current_request", "label": "This Request"},
            {"field": "computed.balance_to_finish", "label": "Balance to Finish"},
        ],
        "grouping": None,
        "totals_row": True,
    },
    "package_order": ["cover_sheet", "sov", "invoices", "photos", "waivers"],
    "delivery": {
        "method": "email",
        "subject_template": "Draw {draw.number} — {job.address}",
        "notes": "Loan officer wants photos referenced by SOV line number.",
    },
}

CAROLINA_REGIONAL_SPEC = {
    "meta": {
        "display_name": "Carolina Regional Bank — Draw Certification",
        "notes": "Requires notarized borrower affidavit on the cover. Waivers filed ahead of invoices.",
    },
    "page": {"size": "letter", "orientation": "portrait", "margins_in": [0.75, 0.75]},
    "cover_sheet": {
        "enabled": True,
        "title": "Draw Certification & Request for Disbursement",
        "fields": [
            {"source": "job.entity_name", "label": "Borrowing Entity"},
            {"source": "account.name", "label": "General Contractor"},
            {"source": "job.full_address", "label": "Project Address"},
            {"source": "lender.loan_officer", "label": "Loan Officer"},
            {"source": "draw.number", "label": "Disbursement No."},
            {"source": "computed.total_completed_value", "label": "Work in Place to Date"},
            {"source": "computed.total_current_request", "label": "Amount of This Disbursement"},
            {"source": "computed.pct_complete_overall", "label": "Project % Complete"},
        ],
        "signature_blocks": ["borrower", "builder"],
        "affidavit": {
            "enabled": True,
            "title": "Borrower's Affidavit",
            "text": (
                "The undersigned certifies that all work reflected in this request has been "
                "completed in a good and workmanlike manner, that all labor, materials, and "
                "services covered by prior disbursements have been paid in full, and that no "
                "liens or claims of lien are outstanding against the property except as "
                "disclosed to the Lender in writing."
            ),
            "notary_block": True,
        },
    },
    "sov_layout": {
        "title": "Cost Breakdown & Disbursement Schedule",
        "columns": [
            {"field": "description", "label": "Cost Breakdown Item", "width": "28%", "align": "left"},
            {"field": "budget", "label": "Approved Budget"},
            {"field": "computed.completed_value", "label": "Work in Place"},
            {"field": "pct_complete", "label": "% Complete", "width": "8%"},
            {"field": "current_request", "label": "This Disbursement"},
            {"field": "computed.retainage_this_draw", "label": "Less 5% Retainage"},
            {"field": "computed.net_this_draw", "label": "Net Payable"},
        ],
        "grouping": None,
        "totals_row": True,
        "retainage_bps": 500,
    },
    "package_order": ["cover_sheet", "sov", "waivers", "invoices", "photos"],
    "delivery": {"method": "email", "notes": "Original notarized affidavit mailed monthly."},
}

BLUE_RIDGE_SPEC = {
    "meta": {
        "display_name": "Blue Ridge Savings — Construction Loan Draw Schedule",
        "notes": "Landscape schedule grouped by division with subtotals; minimal cover.",
    },
    "page": {"size": "letter", "orientation": "landscape", "margins_in": [0.5, 0.6]},
    "cover_sheet": {
        "enabled": True,
        "title": "Draw Request Summary",
        "fields": [
            {"source": "job.name", "label": "Project"},
            {"source": "job.full_address", "label": "Location"},
            {"source": "draw.number", "label": "Draw"},
            {"source": "computed.total_current_request", "label": "Requested"},
            {"source": "computed.total_balance_to_finish", "label": "Balance Remaining After Draw"},
        ],
        "signature_blocks": ["builder", "inspector"],
    },
    "sov_layout": {
        "title": "Draw Schedule by Division",
        "columns": [
            {"field": "description", "label": "Line Item", "width": "26%", "align": "left"},
            {"field": "budget", "label": "Scheduled Value"},
            {"field": "external_adjustment", "label": "Adjustments"},
            {"field": "pct_complete", "label": "%", "width": "6%"},
            {"field": "previously_drawn", "label": "Drawn to Date"},
            {"field": "current_request", "label": "Requested"},
            {"field": "computed.balance_to_finish", "label": "Remaining"},
        ],
        "grouping": {"by": "division", "subtotals": True},
        "totals_row": True,
    },
    "photos": {"contact_sheet": {"per_page": 4, "captions": True}},
    "checklist_extras": [
        {"type": "inspection_report", "label": "Third-party inspection report"}
    ],
    "package_order": ["cover_sheet", "sov", "photos", "inspection_report", "invoices", "waivers"],
    "delivery": {"method": "portal", "notes": "Upload merged PDF; inspector report auto-requested by bank."},
}

# (lender name, template name, spec)
SAMPLE_TEMPLATES = [
    ("First Pine Bank", "Residential Construction Draw", FIRST_PINE_SPEC),
    ("Carolina Regional Bank", "Draw Certification", CAROLINA_REGIONAL_SPEC),
    ("Blue Ridge Savings", "Construction Loan Draw Schedule", BLUE_RIDGE_SPEC),
]


def build_sample_snapshot():
    """Synthetic snapshot for studio previews — no tenant data involved."""
    lines = [
        ("Site work & clearing", "Sitework", 3_200_000, 10_000, 3_200_000, 0),
        ("Footings & foundation", "Concrete", 6_400_000, 10_000, 6_400_000, 0),
        ("Slab / flatwork", "Concrete", 2_700_000, 10_000, 2_700_000, 0),
        ("Framing labor", "Wood & Plastics", 8_100_000, 7_500, 4_050_000, 2_025_000),
        ("Framing materials", "Wood & Plastics", 9_000_000, 8_000, 5_400_000, 1_800_000),
        ("Roofing", "Thermal & Moisture", 4_050_000, 5_000, 0, 2_025_000),
        ("Plumbing rough-in", "Mechanical", 3_600_000, 4_000, 0, 1_440_000),
        ("Electrical rough-in", "Electrical", 3_600_000, 0, 0, 0),
        ("Drywall", "Finishes", 4_000_000, 0, 0, 0),
        ("Cabinets & countertops", "Finishes", 5_000_000, 0, 0, 0),
    ]
    return {
        "generated_at": "2026-01-15T12:00:00+00:00",
        "account": {"name": "Sample Builder LLC"},
        "job": {
            "name": "Lot 1 – Sample Ridge",
            "address": "100 Sample Ridge Ct",
            "city": "Raleigh",
            "state": "NC",
            "entity_name": "Sample Ridge 1 LLC",
            "loan_amount_cents": 55_000_000,
            "interest_rate_bps": 1050,
        },
        "lender": {"name": "Sample Bank", "loan_officer_name": "Jordan Reeves"},
        "draw": {"number": 3, "date": "January 15, 2026"},
        "lines": [
            {
                "position": i + 1,
                "description": desc,
                "division": division,
                "budget_cents": budget,
                "pct_complete_bps": pct,
                "previously_drawn_cents": drawn,
                "current_request_cents": request,
                "external_adjustment_cents": 0,
            }
            for i, (desc, division, budget, pct, drawn, request) in enumerate(lines)
        ],
    }
