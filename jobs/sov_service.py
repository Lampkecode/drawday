"""SOV editing logic: parse a posted spreadsheet grid, validate, persist
with a change audit trail. Kept out of the view so CSV import and (later)
draw creation reuse the same validation."""

import csv
import io

from accounts.models import audit
from core import money

from .models import SOVLineItem, SOVLineItemChange

# Editable money/percent fields: (post suffix, model attr, parser, change-log label)
GRID_FIELDS = [
    ("budget", "budget_cents", money.parse_dollars, "budget"),
    ("pct", "pct_complete_bps", money.parse_percent_bps, "pct_complete"),
    ("drawn", "previously_drawn_cents", money.parse_dollars, "previously_drawn"),
    ("request", "current_request_cents", money.parse_dollars, "current_request"),
]


class RowError(Exception):
    pass


def _parse_row(post, prefix):
    """Extract one grid row from POST data. Returns None for blank new rows."""
    description = (post.get(f"{prefix}-description") or "").strip()
    division = (post.get(f"{prefix}-division") or "").strip()
    values = {}
    errors = {}
    for suffix, attr, parser, _label in GRID_FIELDS:
        raw = (post.get(f"{prefix}-{suffix}") or "").strip()
        if raw == "":
            values[attr] = 0
            continue
        try:
            values[attr] = parser(raw)
        except ValueError:
            errors[suffix] = "Bad value"
    if not description and not any(values.values()):
        return None  # untouched blank row
    if not description:
        errors["description"] = "Required"
    row = {"description": description, "division": division, **values}
    if not errors:
        overdraw = (
            row["previously_drawn_cents"] + row["current_request_cents"]
            - row["budget_cents"]
        )
        if overdraw > 0:
            errors["budget"] = (
                f"Drawn + requested exceeds budget by {money.cents_to_display(overdraw)}"
            )
    return {"row": row, "errors": errors}


def save_grid(sov, post, user):
    """Apply a posted editor grid to the SOV.

    Returns (saved: bool, row_states) — row_states feed the re-rendered
    editor on validation errors, preserving what the user typed.
    """
    reason = (post.get("reason") or "").strip()
    existing = {line.pk: line for line in sov.line_items.all()}
    row_states = []
    changes = []
    to_delete = []
    any_errors = False

    for line in existing.values():
        prefix = f"line-{line.pk}"
        if post.get(f"{prefix}-delete"):
            to_delete.append(line)
            continue
        parsed = _parse_row(post, prefix)
        if parsed is None:
            continue
        if parsed["errors"]:
            any_errors = True
        row_states.append({"line": line, **parsed})

    new_index = 0
    while f"new-{new_index}-description" in post:
        parsed = _parse_row(post, f"new-{new_index}")
        if parsed is not None:
            if parsed["errors"]:
                any_errors = True
            row_states.append({"line": None, **parsed})
        new_index += 1

    if any_errors:
        return False, row_states

    position = 0
    for state in row_states:
        position += 1
        row = state["row"]
        line = state["line"]
        if line is None:
            line = SOVLineItem(sov=sov, account=sov.account, position=position)
            for key, value in row.items():
                setattr(line, key, value)
            line.save()
            changes.append((line, "created", "", line.description))
            continue
        line.position = position
        for _suffix, attr, _parser, label in GRID_FIELDS:
            old = getattr(line, attr)
            if old != row[attr]:
                changes.append((line, label, str(old), str(row[attr])))
        if line.description != row["description"]:
            changes.append((line, "description", line.description, row["description"]))
        for key, value in row.items():
            setattr(line, key, value)
        line.save()

    deleted_names = []
    for line in to_delete:
        deleted_names.append(line.description)
        changes.append(None)  # counts toward "changed" without a per-line row
        line.delete()  # cascades the line's change history; audit log keeps the record

    for change in changes:
        if change is None:
            continue
        line, field, old, new = change
        SOVLineItemChange.objects_all_accounts.create(
            account=sov.account,
            line_item=line,
            changed_by=user,
            field=field,
            old_value=old[:100],
            new_value=new[:100],
            reason=reason[:300],
        )
    if changes:
        sov.save(update_fields=["updated_at"])  # staleness indicator
        audit(
            "sov.updated",
            actor=user,
            target=sov,
            detail={"changes": len(changes), "deleted": deleted_names, "reason": reason},
        )
    return True, row_states


class CSVImportError(ValueError):
    pass


def import_csv(sov, file_bytes, user):
    """Replace the SOV's lines from a builder-supplied CSV.

    Expected columns (header row, case-insensitive): Description,
    Budget (or Amount), optional Division. Only allowed while the SOV has
    no draw activity — imports are for initial setup (spec F1).
    """
    if sov.line_items.filter(previously_drawn_cents__gt=0).exists() or (
        sov.line_items.filter(current_request_cents__gt=0).exists()
    ):
        raise CSVImportError(
            "This SOV already has draw activity — import is only for initial setup."
        )

    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVImportError("File is not readable UTF-8/CSV text.") from exc

    reader = csv.reader(io.StringIO(text))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise CSVImportError("The file is empty.")

    header = [cell.strip().lower() for cell in rows[0]]

    def col(*names):
        for name in names:
            if name in header:
                return header.index(name)
        return None

    description_idx = col("description", "item", "line item")
    budget_idx = col("budget", "amount", "contract amount", "scheduled value")
    division_idx = col("division", "category", "group")
    if description_idx is None or budget_idx is None:
        raise CSVImportError(
            "Header row must include 'Description' and 'Budget' (or 'Amount') columns."
        )

    parsed = []
    problems = []
    for line_number, row in enumerate(rows[1:], start=2):
        description = row[description_idx].strip() if description_idx < len(row) else ""
        raw_budget = row[budget_idx].strip() if budget_idx < len(row) else ""
        if not description:
            continue
        try:
            budget = money.parse_dollars(raw_budget) if raw_budget else 0
        except ValueError:
            problems.append(f"Row {line_number}: bad budget {raw_budget!r}")
            continue
        division = (
            row[division_idx].strip()
            if division_idx is not None and division_idx < len(row)
            else ""
        )
        parsed.append((description, division, budget))

    if problems:
        raise CSVImportError(" · ".join(problems[:5]))
    if not parsed:
        raise CSVImportError("No data rows found under the header.")

    sov.line_items.all().delete()
    for position, (description, division, budget) in enumerate(parsed, start=1):
        SOVLineItem.objects_all_accounts.create(
            account=sov.account,
            sov=sov,
            position=position,
            description=description,
            division=division,
            budget_cents=budget,
        )
    sov.save(update_fields=["updated_at"])
    audit("sov.csv_imported", actor=user, target=sov, detail={"lines": len(parsed)})
    return len(parsed)
