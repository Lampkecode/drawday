import copy

import pytest

from assembly.samples import SAMPLE_TEMPLATES
from assembly.schema import SpecValidationError, validate_spec


@pytest.mark.parametrize("sample", SAMPLE_TEMPLATES, ids=lambda s: s[0])
def test_all_sample_specs_are_valid(sample):
    validate_spec(sample[2])


def _first_pine():
    return copy.deepcopy(SAMPLE_TEMPLATES[0][2])


def test_unknown_column_field_rejected():
    spec = _first_pine()
    spec["sov_layout"]["columns"][0]["field"] = "computed.made_up_field"
    with pytest.raises(SpecValidationError, match="made_up_field"):
        validate_spec(spec)


def test_unknown_cover_source_rejected():
    spec = _first_pine()
    spec["cover_sheet"]["fields"][0]["source"] = "job.secret"
    with pytest.raises(SpecValidationError):
        validate_spec(spec)


def test_bad_orientation_rejected():
    spec = _first_pine()
    spec["page"]["orientation"] = "diagonal"
    with pytest.raises(SpecValidationError):
        validate_spec(spec)


def test_extra_top_level_keys_rejected():
    spec = _first_pine()
    spec["surprise"] = {"code": "os.system('rm -rf')"}
    with pytest.raises(SpecValidationError):
        validate_spec(spec)


def test_missing_required_sections_rejected():
    with pytest.raises(SpecValidationError) as excinfo:
        validate_spec({"meta": {"display_name": "x"}})
    # every problem reported at once for the studio
    assert len(excinfo.value.errors) >= 2


def test_library_templates_are_valid():
    from assembly.library import REAL_TEMPLATES

    for _lender, _region, _name, spec in REAL_TEMPLATES:
        validate_spec(spec)
