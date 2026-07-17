"""Field registry — the safety boundary of the template engine.

Template specs may only reference these whitelisted fields. No expression
language: every value a bank could ask for is a predeclared, unit-tested
function over the snapshot. Adding a field = add an entry here + a test.

Line fields operate on one SOV line dict; scalar fields operate on the
whole snapshot (cover sheets, headers). All money values are integer
cents, percentages integer basis points — formatting happens at render
time via the `format` key (spec may override the default).
"""

from core import money


def _completed_value(line):
    return money.apply_bps(line["budget_cents"], line["pct_complete_bps"])


def _effective_budget(line):
    return line["budget_cents"] + line["external_adjustment_cents"]


def _balance_to_finish(line):
    return (
        _effective_budget(line)
        - line["previously_drawn_cents"]
        - line["current_request_cents"]
    )


def _total_drawn_after(line):
    return line["previously_drawn_cents"] + line["current_request_cents"]


# Retainage: the rate comes from the template spec (sov_layout.retainage_bps)
# and is injected into each line/snapshot by the renderer before resolution —
# see assembly.render.build_sov_context.


def _retainage_this_draw(line):
    return money.apply_bps(line["current_request_cents"], line.get("retainage_bps", 0))


def _net_this_draw(line):
    return line["current_request_cents"] - _retainage_this_draw(line)


# name -> (default_format, resolver(line_dict) -> raw value)
# Money-formatted fields are also what subtotal/total rows sum.
LINE_FIELDS = {
    "position": ("int", lambda line: line["position"]),
    "description": ("text", lambda line: line["description"]),
    "division": ("text", lambda line: line["division"]),
    "budget": ("money", lambda line: line["budget_cents"]),
    "pct_complete": ("percent", lambda line: line["pct_complete_bps"]),
    "previously_drawn": ("money", lambda line: line["previously_drawn_cents"]),
    "current_request": ("money", lambda line: line["current_request_cents"]),
    "external_adjustment": ("money", lambda line: line["external_adjustment_cents"]),
    "computed.effective_budget": ("money", _effective_budget),
    "computed.completed_value": ("money", _completed_value),
    "computed.balance_to_finish": ("money", _balance_to_finish),
    "computed.total_drawn_after": ("money", _total_drawn_after),
    "computed.retainage_this_draw": ("money", _retainage_this_draw),
    "computed.net_this_draw": ("money", _net_this_draw),
}


def _sum_lines(snapshot, fn):
    return sum(fn(line) for line in snapshot["lines"])


def _pct_complete_overall(snapshot):
    total_budget = _sum_lines(snapshot, lambda line: line["budget_cents"])
    if not total_budget:
        return 0
    completed = _sum_lines(snapshot, _completed_value)
    return (completed * 10_000) // total_budget


# name -> (default_format, resolver(snapshot) -> raw value)
SCALAR_FIELDS = {
    "account.name": ("text", lambda s: s["account"]["name"]),
    "job.name": ("text", lambda s: s["job"]["name"]),
    "job.address": ("text", lambda s: s["job"]["address"]),
    "job.city_state": ("text", lambda s: f"{s['job']['city']}, {s['job']['state']}"),
    "job.full_address": (
        "text",
        lambda s: f"{s['job']['address']}, {s['job']['city']}, {s['job']['state']}",
    ),
    "job.entity_name": ("text", lambda s: s["job"]["entity_name"]),
    "job.loan_amount": ("money", lambda s: s["job"]["loan_amount_cents"]),
    "job.interest_rate": ("percent", lambda s: s["job"]["interest_rate_bps"]),
    "lender.name": ("text", lambda s: s["lender"]["name"]),
    "lender.loan_officer": ("text", lambda s: s["lender"]["loan_officer_name"]),
    "draw.number": ("int", lambda s: s["draw"]["number"]),
    "draw.date": ("date", lambda s: s["draw"]["date"]),
    "computed.total_budget": (
        "money",
        lambda s: _sum_lines(s, lambda line: line["budget_cents"]),
    ),
    "computed.total_previously_drawn": (
        "money",
        lambda s: _sum_lines(s, lambda line: line["previously_drawn_cents"]),
    ),
    "computed.total_current_request": (
        "money",
        lambda s: _sum_lines(s, lambda line: line["current_request_cents"]),
    ),
    "computed.total_completed_value": ("money", lambda s: _sum_lines(s, _completed_value)),
    "computed.total_balance_to_finish": ("money", lambda s: _sum_lines(s, _balance_to_finish)),
    "computed.total_drawn_after": ("money", lambda s: _sum_lines(s, _total_drawn_after)),
    "computed.pct_complete_overall": ("percent", _pct_complete_overall),
    "computed.total_retainage_this_draw": ("money", lambda s: _sum_lines(s, _retainage_this_draw)),
    "computed.total_net_this_draw": ("money", lambda s: _sum_lines(s, _net_this_draw)),
}


def format_value(value, fmt):
    """Raw registry value -> display string for the rendered document."""
    if value is None or value == "":
        return ""
    match fmt:
        case "money":
            return money.cents_to_display(value)
        case "money_whole":
            return money.cents_to_display(value, with_cents=False)
        case "percent":
            return money.bps_to_display(value)
        case "int":
            return str(value)
        case "date":
            return str(value)  # snapshot carries pre-formatted ISO / display dates
        case _:
            return str(value)


def resolve_line_field(name, line, fmt=None):
    default_fmt, resolver = LINE_FIELDS[name]
    return format_value(resolver(line), fmt or default_fmt)


def resolve_scalar_field(name, snapshot, fmt=None):
    default_fmt, resolver = SCALAR_FIELDS[name]
    return format_value(resolver(snapshot), fmt or default_fmt)


def line_field_is_money(name):
    return LINE_FIELDS[name][0] in ("money", "money_whole")


def line_field_raw(name, line):
    return LINE_FIELDS[name][1](line)
