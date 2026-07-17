"""JSON Schema for lender format template specs (v1).

Templates are data, not code: this schema is the contract between the
template studio and the rendering engine. Field names must come from the
registry whitelist — validated here so a typo fails at publish time, not
at render time.
"""

import jsonschema

from . import registry

PACKAGE_SECTIONS = ["cover_sheet", "sov", "invoices", "photos", "waivers", "inspection_report"]
FORMATS = ["money", "money_whole", "percent", "text", "int", "date"]

TEMPLATE_SPEC_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["meta", "page", "sov_layout", "package_order"],
    "additionalProperties": False,
    "properties": {
        "meta": {
            "type": "object",
            "required": ["display_name"],
            "additionalProperties": False,
            "properties": {
                "display_name": {"type": "string", "minLength": 1},
                "notes": {"type": "string"},
            },
        },
        "page": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "size": {"enum": ["letter", "legal"]},
                "orientation": {"enum": ["portrait", "landscape"]},
                "margins_in": {
                    "type": "array",
                    "items": {"type": "number", "minimum": 0.25, "maximum": 2},
                    "minItems": 2,
                    "maxItems": 2,
                },
            },
        },
        "cover_sheet": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "enabled": {"type": "boolean"},
                "title": {"type": "string"},
                "fields": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["source", "label"],
                        "additionalProperties": False,
                        "properties": {
                            "source": {"enum": sorted(registry.SCALAR_FIELDS)},
                            "label": {"type": "string", "minLength": 1},
                            "format": {"enum": FORMATS},
                        },
                    },
                },
                "signature_blocks": {
                    "type": "array",
                    "items": {"enum": ["borrower", "builder", "inspector", "loan_officer"]},
                },
                "affidavit": {
                    "type": "object",
                    "required": ["enabled"],
                    "additionalProperties": False,
                    "properties": {
                        "enabled": {"type": "boolean"},
                        "title": {"type": "string"},
                        "text": {"type": "string"},
                        "notary_block": {"type": "boolean"},
                    },
                },
            },
        },
        "sov_layout": {
            "type": "object",
            "required": ["columns"],
            "additionalProperties": False,
            "properties": {
                "title": {"type": "string"},
                "columns": {
                    "type": "array",
                    "minItems": 2,
                    "items": {
                        "type": "object",
                        "required": ["field", "label"],
                        "additionalProperties": False,
                        "properties": {
                            "field": {"enum": sorted(registry.LINE_FIELDS)},
                            "label": {"type": "string", "minLength": 1},
                            "width": {"type": "string", "pattern": r"^\d+(\.\d+)?%$"},
                            "align": {"enum": ["left", "right", "center"]},
                            "format": {"enum": FORMATS},
                        },
                    },
                },
                "grouping": {
                    "type": ["object", "null"],
                    "required": ["by"],
                    "additionalProperties": False,
                    "properties": {
                        "by": {"enum": ["division"]},
                        "subtotals": {"type": "boolean"},
                    },
                },
                "totals_row": {"type": "boolean"},
                # Lender-held retainage rate in basis points (500 = 5%).
                # Drives the computed.retainage_* and computed.net_* fields.
                "retainage_bps": {"type": "integer", "minimum": 0, "maximum": 2000},
            },
        },
        "photos": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "contact_sheet": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "per_page": {"type": "integer", "minimum": 1, "maximum": 12},
                        "captions": {"type": "boolean"},
                    },
                },
            },
        },
        "checklist_extras": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["type", "label"],
                "additionalProperties": False,
                "properties": {
                    "type": {"enum": ["invoice", "lien_waiver", "photo", "inspection_report", "other"]},
                    "label": {"type": "string", "minLength": 1},
                },
            },
        },
        "package_order": {
            "type": "array",
            "minItems": 1,
            "items": {"enum": PACKAGE_SECTIONS},
        },
        "delivery": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "method": {"enum": ["email", "portal", "print"]},
                "to_hint": {"type": "string"},
                "subject_template": {"type": "string"},
                "notes": {"type": "string"},
            },
        },
    },
}


class SpecValidationError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("; ".join(errors))


def validate_spec(spec):
    """Raise SpecValidationError listing every problem (studio shows all)."""
    validator = jsonschema.Draft202012Validator(TEMPLATE_SPEC_SCHEMA)
    errors = [
        f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}"
        for e in validator.iter_errors(spec)
    ]
    if errors:
        raise SpecValidationError(sorted(errors))
    return spec
