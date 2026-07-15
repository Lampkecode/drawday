import pytest

from core.money import apply_bps, bps_to_display, cents_to_display, parse_dollars


def test_cents_to_display():
    assert cents_to_display(1_234_567) == "$12,345.67"
    assert cents_to_display(5) == "$0.05"
    assert cents_to_display(0) == "$0.00"
    assert cents_to_display(-9_950) == "-$99.50"
    assert cents_to_display(1_234_567, with_cents=False) == "$12,346"
    assert cents_to_display(None) == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$12,345.67", 1_234_567),
        ("425000", 42_500_000),
        ("425,000.00", 42_500_000),
        ("0.01", 1),
        ("  $99.5 ", 9_950),
        ("-50", -5_000),
    ],
)
def test_parse_dollars(raw, expected):
    assert parse_dollars(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "$", "12.3.4", None])
def test_parse_dollars_rejects_garbage(raw):
    with pytest.raises(ValueError):
        parse_dollars(raw)


def test_parse_dollars_roundtrip_no_float_drift():
    # The classic float bug: 19.99 * 100 == 1998.9999...
    assert parse_dollars("19.99") == 1_999
    assert parse_dollars("0.29") == 29
    assert parse_dollars("1.005") == 101  # half-up


def test_apply_bps():
    assert apply_bps(100_000, 5_000) == 50_000       # 50%
    assert apply_bps(100_000, 10_000) == 100_000     # 100%
    assert apply_bps(100_000, 0) == 0
    assert apply_bps(33_333, 3_333) == 11_110        # rounds half-up
    # request = budget × Δ% complete — the F1 formula
    assert apply_bps(45_000_00, 2_500) == 11_250_00


def test_bps_to_display():
    assert bps_to_display(5_000) == "50%"
    assert bps_to_display(5_075) == "50.75%"
    assert bps_to_display(5_070) == "50.7%"
    assert bps_to_display(0) == "0%"
    assert bps_to_display(None) == ""
