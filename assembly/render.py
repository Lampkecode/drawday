"""Rendering engine: (snapshot + template spec) -> paginated PDF.

Generated pages are HTML+CSS rendered by WeasyPrint (chosen for CSS Paged
Media + browser-previewable studio parity); pypdf merges sections and adds
bookmarks. Deterministic: fonts are vendored, all content comes from the
snapshot, and document dates come from the snapshot's generated_at.
"""

import io
import os
from itertools import groupby

from django.conf import settings
from django.template.loader import render_to_string
from pypdf import PdfReader, PdfWriter

from . import registry

# Reproducibility: fontTools stamps 'head.modified' (wall clock) inside every
# subset font it embeds, so two renders straddling a second boundary produce
# different bytes. SOURCE_DATE_EPOCH is the reproducible-builds standard that
# fontTools honors; document-level dates are pinned separately via dcterms
# meta tags in _doc_base.html. Value: 2026-01-01T00:00:00Z.
os.environ.setdefault("SOURCE_DATE_EPOCH", "1767225600")

PAGE_SIZES_IN = {"letter": (8.5, 11), "legal": (8.5, 14)}


# ── spec interpretation ──────────────────────────────────────────────────


def _page_css(spec):
    page = spec.get("page", {})
    size_name = page.get("size", "letter")
    orientation = page.get("orientation", "portrait")
    w, h = PAGE_SIZES_IN[size_name]
    if orientation == "landscape":
        w, h = h, w
    margins = page.get("margins_in", [0.6, 0.6])
    return {
        "size_css": f"{w}in {h}in",
        "margin_v": f"{margins[0]}in",
        "margin_h": f"{margins[1]}in",
    }


def _column_context(spec):
    columns = []
    for col in spec["sov_layout"]["columns"]:
        name = col["field"]
        default_fmt, _ = registry.LINE_FIELDS[name]
        columns.append(
            {
                "field": name,
                "label": col["label"],
                "width": col.get("width", ""),
                "align": col.get("align", "right" if registry.line_field_is_money(name) or default_fmt in ("percent", "int") else "left"),
                "format": col.get("format", default_fmt),
                "is_money": registry.line_field_is_money(name),
            }
        )
    return columns


def _money_sums(columns, lines):
    """Per-column sums for subtotal/total rows (money columns only)."""
    cells = []
    for col in columns:
        if col["is_money"]:
            total = sum(registry.line_field_raw(col["field"], line) for line in lines)
            cells.append(registry.format_value(total, col["format"]))
        else:
            cells.append("")
    return cells


def _apply_retainage(snapshot, spec):
    """Inject the template's retainage rate into lines + snapshot so the
    registry's retainage/net fields resolve without needing spec access."""
    rate = spec.get("sov_layout", {}).get("retainage_bps", 0)
    if not rate:
        return snapshot
    lines = [{**line, "retainage_bps": rate} for line in snapshot["lines"]]
    return {**snapshot, "retainage_bps": rate, "lines": lines}


def build_sov_context(snapshot, spec):
    """Everything the generic SOV template needs, precomputed to keep the
    Django template dumb (and the HTML studio preview identical to print)."""
    snapshot = _apply_retainage(snapshot, spec)
    layout = spec["sov_layout"]
    columns = _column_context(spec)

    lines = snapshot["lines"]
    grouping = layout.get("grouping")
    groups = []
    if grouping:
        keyed = sorted(lines, key=lambda line: (line["division"], line["position"]))
        for division, members in groupby(keyed, key=lambda line: line["division"]):
            members = list(members)
            groups.append(
                {
                    "heading": division or "Ungrouped",
                    "rows": [self_render_row(columns, line) for line in members],
                    "subtotal": _money_sums(columns, members) if grouping.get("subtotals") else None,
                }
            )
    else:
        groups.append(
            {"heading": None, "rows": [self_render_row(columns, line) for line in lines], "subtotal": None}
        )

    return {
        "title": layout.get("title", "Schedule of Values"),
        "columns": columns,
        "groups": groups,
        "totals": _money_sums(columns, lines) if layout.get("totals_row", True) else None,
        "snapshot": snapshot,
        "page": _page_css(spec),
        "meta": spec["meta"],
    }


def self_render_row(columns, line):
    return [
        {"value": registry.resolve_line_field(col["field"], line, col["format"]), "align": col["align"]}
        for col in columns
    ]


def build_cover_context(snapshot, spec):
    snapshot = _apply_retainage(snapshot, spec)
    cover = spec.get("cover_sheet", {})
    fields = [
        {
            "label": f["label"],
            "value": registry.resolve_scalar_field(f["source"], snapshot, f.get("format")),
        }
        for f in cover.get("fields", [])
    ]
    signature_labels = {
        "borrower": "Borrower / Owner",
        "builder": "Builder / Contractor",
        "inspector": "Inspector",
        "loan_officer": "Loan Officer",
    }
    return {
        "title": cover.get("title", "Draw Request"),
        "fields": fields,
        "signature_blocks": [signature_labels[s] for s in cover.get("signature_blocks", [])],
        "affidavit": cover.get("affidavit", {"enabled": False}),
        "snapshot": snapshot,
        "page": _page_css(spec),
        "meta": spec["meta"],
    }


# ── HTML / PDF production ────────────────────────────────────────────────


def render_section_html(section, snapshot, spec):
    if section == "cover_sheet":
        return render_to_string("assembly/cover.html", build_cover_context(snapshot, spec))
    if section == "sov":
        return render_to_string("assembly/sov.html", build_sov_context(snapshot, spec))
    raise ValueError(f"Section {section!r} is not renderable in Phase 2")


def html_to_pdf(html):
    import weasyprint  # deferred: needs native libs, keep module importable everywhere

    return weasyprint.HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()


SECTION_TITLES = {"cover_sheet": "Cover Sheet", "sov": "Schedule of Values"}


def render_package_pdf(snapshot, spec):
    """Render every currently-renderable section in the spec's package
    order, merge with bookmarks. Uploaded artifacts (invoices, photos,
    waivers) join the merge in Phase 3."""
    sections = [
        s
        for s in spec["package_order"]
        if s in SECTION_TITLES and (s != "cover_sheet" or spec.get("cover_sheet", {}).get("enabled"))
    ]
    if "sov" not in sections:
        sections.append("sov")  # a draw package without an SOV is meaningless

    writer = PdfWriter()
    for section in sections:
        pdf_bytes = html_to_pdf(render_section_html(section, snapshot, spec))
        reader = PdfReader(io.BytesIO(pdf_bytes))
        first_new_page = len(writer.pages)
        # import_outline=False: WeasyPrint auto-outlines h1/h2 headings; the
        # package outline should be exactly one bookmark per section.
        writer.append(reader, import_outline=False)
        writer.add_outline_item(SECTION_TITLES[section], first_new_page)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
