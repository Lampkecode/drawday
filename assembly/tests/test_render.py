"""Rendering engine tests — snapshot the PDFs' text layer (quality bar)."""

import io

import pytest
from pypdf import PdfReader

from assembly.render import render_package_pdf, render_section_html
from assembly.samples import (
    BLUE_RIDGE_SPEC,
    CAROLINA_REGIONAL_SPEC,
    FIRST_PINE_SPEC,
    build_sample_snapshot,
)


@pytest.fixture(scope="module")
def snapshot():
    return build_sample_snapshot()


def _read(pdf_bytes):
    return PdfReader(io.BytesIO(pdf_bytes))


def _all_text(reader):
    # normalize: narrow columns wrap header text, splitting phrases with \n
    raw = "\n".join(page.extract_text() for page in reader.pages)
    return " ".join(raw.split())


@pytest.fixture(scope="module")
def first_pine_pdf(snapshot):
    return render_package_pdf(snapshot, FIRST_PINE_SPEC)


def test_first_pine_layout(snapshot, first_pine_pdf):
    reader = _read(first_pine_pdf)
    text = _all_text(reader)
    # Bank's own labels, in the bank's order
    assert "Item of Work" in text
    assert "Balance to Finish" in text
    assert "Previously Disbursed" in text
    # Cover totals: sum of current requests = 2,025,000+1,800,000+2,025,000+1,440,000 cents
    assert "$72,900.00" in text
    # Money formatting from the snapshot
    assert "$81,000.00" in text  # framing labor budget
    assert [o.title for o in reader.outline] == ["Cover Sheet", "Schedule of Values"]
    # portrait letter
    assert float(reader.pages[0].mediabox.width) == 612


def test_carolina_regional_affidavit_and_columns(snapshot):
    reader = _read(render_package_pdf(snapshot, CAROLINA_REGIONAL_SPEC))
    text = _all_text(reader)
    assert "Borrower's Affidavit" in text
    assert "Notary Public" in text  # notarized cover block
    assert "Work in Place" in text  # different column set
    assert "Cost Breakdown Item" in text
    assert "Balance to Finish" not in text  # this bank doesn't ask for it


def test_blue_ridge_grouping_and_landscape(snapshot):
    reader = _read(render_package_pdf(snapshot, BLUE_RIDGE_SPEC))
    sov_page = reader.pages[-1]
    assert float(sov_page.mediabox.width) == 792  # landscape letter
    text = _all_text(reader)
    for division in ["Sitework", "Concrete", "Wood & Plastics", "Finishes"]:
        assert division in text  # CSI-style group headings
    assert "Subtotal" in text
    # Concrete division subtotal: 6,400,000 + 2,700,000 cents
    assert "$91,000.00" in text


def test_same_data_three_formats_differ(snapshot, first_pine_pdf):
    texts = {
        "fp": _all_text(_read(first_pine_pdf)),
        "cr": _all_text(_read(render_package_pdf(snapshot, CAROLINA_REGIONAL_SPEC))),
        "br": _all_text(_read(render_package_pdf(snapshot, BLUE_RIDGE_SPEC))),
    }
    # same underlying number appears everywhere…
    for text in texts.values():
        assert "$72,900.00" in text  # total current request
    # …but the layouts are genuinely different documents
    assert "Item of Work" in texts["fp"] and "Item of Work" not in texts["cr"]
    assert "Notary Public" in texts["cr"] and "Notary Public" not in texts["fp"]
    assert "Subtotal" in texts["br"] and "Subtotal" not in texts["fp"]


def test_rendering_is_reproducible(snapshot):
    first = render_package_pdf(snapshot, FIRST_PINE_SPEC)
    second = render_package_pdf(snapshot, FIRST_PINE_SPEC)
    if first != second:  # surface WHERE they diverge, not just that they do
        index = next(
            i for i, (x, y) in enumerate(zip(first, second, strict=False)) if x != y
        )
        window = slice(max(0, index - 60), index + 60)
        pytest.fail(
            f"PDFs diverge at byte {index} (lengths {len(first)} vs {len(second)}):\n"
            f"first:  {first[window]!r}\n"
            f"second: {second[window]!r}"
        )


def test_totals_row_math(snapshot):
    html = render_section_html("sov", snapshot, FIRST_PINE_SPEC)
    # totals: budget 49,650,000 cents; drawn 21,750,000; request 7,290,000
    assert "$496,500.00" in html
    assert "$217,500.00" in html
    assert "$72,900.00" in html


def test_unrenderable_section_raises(snapshot):
    with pytest.raises(ValueError):
        render_section_html("photos", snapshot, FIRST_PINE_SPEC)
