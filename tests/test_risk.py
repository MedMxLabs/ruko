import pytest

from ruko import risk


def test_formula_weights():
    assert risk.combine(1, 0, 0) == 0.4
    assert risk.combine(0, 1, 0) == 0.4
    assert risk.combine(0, 0, 1) == 0.2
    assert risk.combine(1, 1, 1) == 1.0
    assert risk.combine(0.5, 0.5, 0.5) == 0.5


def test_inputs_are_clamped():
    assert risk.combine(2, -1, 5) == 0.6


@pytest.mark.parametrize("clone,scam,payee,level", [
    (1.0, 0.84, 1.0, "high"),     # cloned emergency
    (0.0, 0.1, 0.0, "low"),       # genuine
    (1.0, 0.1, 0.0, "medium"),    # synthetic-sounding but harmless request
    (0.5, 0.5, 0.5, "medium"),
    (0.6, 0.6, 0.6, "medium"),    # exactly 0.6 is not > 0.6
    (0.7, 0.6, 0.6, "high"),
])
def test_levels(clone, scam, payee, level):
    assert risk.assess(clone, scam, payee, 500).level == level


def test_high_risk_holds_and_verifies():
    r = risk.assess(1.0, 0.9, 1.0, 20000)
    assert r.risk > 0.6 and r.action == "hold_and_verify"


def test_low_risk_asks_elder():
    assert risk.assess(0.0, 0.1, 0.0, 500).action == "confirm_with_elder"


def test_medium_big_amount_calls_family():
    assert risk.assess(0.5, 0.5, 0.5, 5000).action == "hold_and_verify"
    assert risk.assess(0.5, 0.5, 0.5, 1500).action == "confirm_with_elder"


def test_low_confidence_clone_is_at_least_medium_and_calls_family_over_2000():
    r = risk.assess(0.1, 0.1, 0.0, 2500, clone_confident=False)
    assert r.level == "medium" and r.action == "hold_and_verify"
    r2 = risk.assess(0.1, 0.1, 0.0, 500, clone_confident=False)
    assert r2.level == "medium" and r2.action == "confirm_with_elder"


def test_no_amount():
    assert risk.assess(0.0, 0.0, 0.0, None).action == "no_payment"
    assert risk.assess(1.0, 0.9, 1.0, None).action == "hold_and_verify"
