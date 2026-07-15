"""Real-world lender formats, transcribed from publicly available source
documents (URLs noted per template). These live alongside the three
invented samples in samples.py; both install through
lenders.services.install_sample_templates / install_library_templates.

Transcription date: 2026-07-15. Re-verify against the source before
relying on either for a live submission — lenders change paperwork.
"""

# Source: https://carolinahardmoney.com/forms-8724 (Carolina Capital
# Management's live draw-request intake, Rock Hill SC / Charlotte metro).
# Their intake is a web portal; this template renders the package the
# builder assembles for upload + their own records. Field list mirrors the
# portal: requested amount, completed items only, contractor + wire info
# handled in their portal, uploads = contractor invoice, materials
# invoice, lien waiver, building permit.
CAROLINA_CAPITAL_SPEC = {
    "meta": {
        "display_name": "Carolina Capital Management — Construction Draw Request",
        "notes": (
            "Transcribed from carolinahardmoney.com/forms-8724. Portal rules: no "
            "budget reallocation — line items must match the approved budget exactly; "
            "lien waiver required from contractors each draw; only materials "
            "permanently affixed to the property fund; wire in 3–5 business days."
        ),
    },
    "page": {"size": "letter", "orientation": "portrait", "margins_in": [0.6, 0.6]},
    "cover_sheet": {
        "enabled": True,
        "title": "Construction Draw Request",
        "fields": [
            {"source": "draw.date", "label": "Date"},
            {"source": "job.full_address", "label": "Property Address"},
            {"source": "job.entity_name", "label": "Borrower"},
            {"source": "account.name", "label": "Builder / Contractor"},
            {"source": "draw.number", "label": "Draw Number"},
            {"source": "computed.total_current_request", "label": "Requested Amount"},
            {"source": "computed.pct_complete_overall", "label": "Project % Complete"},
        ],
        "signature_blocks": ["borrower"],
    },
    "sov_layout": {
        "title": "This Draw Is for the Following Completed Items",
        "columns": [
            {"field": "position", "label": "No.", "width": "5%", "align": "center"},
            {"field": "description", "label": "Completed Item", "width": "32%", "align": "left"},
            {"field": "budget", "label": "Approved Budget"},
            {"field": "pct_complete", "label": "% Complete", "width": "9%"},
            {"field": "current_request", "label": "This Draw"},
            {"field": "computed.total_drawn_after", "label": "Total Drawn After"},
        ],
        "grouping": None,
        "totals_row": True,
    },
    "checklist_extras": [
        {"type": "other", "label": "Building permit (if applicable this draw)"},
    ],
    "package_order": ["cover_sheet", "sov", "invoices", "waivers", "photos"],
    "delivery": {
        "method": "portal",
        "to_hint": "carolinahardmoney.com/forms-8724",
        "notes": (
            "Upload via their draw portal (wire details entered there). Contractor "
            "invoice + materials invoice + lien waiver per draw; permit if applicable."
        ),
    },
}

# Source: https://mutualsavings.com/wp-content/uploads/2020/02/
# Sample-Construction-Draw-Schedule.pdf — Mutual Savings & Loan
# Association's published construction disbursement schedule: six fixed
# disbursements (20/20/20/15/20/5% of cost) with named line items.
# Builders using this format set each SOV line's division to its
# disbursement stage; the grouping + subtotals reproduce the bank's layout.
MUTUAL_SAVINGS_SPEC = {
    "meta": {
        "display_name": "Mutual Savings & Loan — Construction Disbursement Schedule",
        "notes": (
            "Transcribed from the bank's published sample schedule. Stage structure: "
            "1st 20% (site/slab), 2nd 20% (framing/windows), 3rd 20% (rough-ins/roof), "
            "4th 15% (exterior/sheetrock/cabinets), 5th 20% (trim/finishes), "
            "6th 5% (occupancy + conversion). $125 re-inspection fee; cost-vs-loan "
            "difference escrowed at closing. Set SOV line divisions to the "
            "disbursement stage names."
        ),
    },
    "page": {"size": "letter", "orientation": "portrait", "margins_in": [0.75, 0.75]},
    "cover_sheet": {
        "enabled": True,
        "title": "Construction Disbursement Request",
        "fields": [
            {"source": "job.full_address", "label": "Property"},
            {"source": "job.entity_name", "label": "Borrower"},
            {"source": "job.loan_amount", "label": "Loan Amount"},
            {"source": "draw.number", "label": "Disbursement No."},
            {"source": "computed.total_current_request", "label": "Amount of This Disbursement"},
            {"source": "computed.total_previously_drawn", "label": "Previously Disbursed"},
            {"source": "computed.pct_complete_overall", "label": "Construction % Complete"},
        ],
        # The bank's form carries two "Copy Received By" signature/date pairs.
        "signature_blocks": ["borrower", "builder"],
    },
    "sov_layout": {
        "title": "Construction Disbursement Schedule",
        "columns": [
            {"field": "position", "label": "No.", "width": "5%", "align": "center"},
            {"field": "description", "label": "Item", "width": "30%", "align": "left"},
            {"field": "budget", "label": "Scheduled Amount"},
            {"field": "pct_complete", "label": "% Complete", "width": "9%"},
            {"field": "previously_drawn", "label": "Previously Disbursed"},
            {"field": "current_request", "label": "This Disbursement"},
        ],
        "grouping": {"by": "division", "subtotals": True},
        "totals_row": True,
    },
    "checklist_extras": [
        {"type": "inspection_report", "label": "Bank inspection (re-inspection fee $125)"},
    ],
    "package_order": ["cover_sheet", "sov", "inspection_report", "invoices", "photos", "waivers"],
    "delivery": {
        "method": "print",
        "notes": "Disbursed per Exhibit A of the construction loan agreement; inspections scheduled with the bank.",
    },
}

# (lender name, region, template name, spec)
REAL_TEMPLATES = [
    (
        "Carolina Capital Management",
        "Rock Hill / Charlotte metro",
        "Construction Draw Request",
        CAROLINA_CAPITAL_SPEC,
    ),
    (
        "Mutual Savings & Loan Association",
        "Gulf Coast (format reference)",
        "Construction Disbursement Schedule",
        MUTUAL_SAVINGS_SPEC,
    ),
]
