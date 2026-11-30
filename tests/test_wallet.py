import pytest

from ruko.wallet import CANCELLED, HELD, PENDING, RELEASED, VERIFYING, Payment, TransitionError


def high_risk_payment():
    p = Payment(amount=20000, payee="Rahul", upi_id="x@ybl", risk_level="high", requires_family=True)
    p.hold()
    p.start_verification()
    return p


def test_low_risk_yes_releases():
    p = Payment(amount=500, payee="Rahul")
    assert p.state == PENDING
    assert p.elder_reply("yes") == RELEASED
    assert p.state == RELEASED


def test_low_risk_no_cancels():
    p = Payment(amount=500, payee="Rahul")
    assert p.elder_reply("no") == CANCELLED


def test_unclear_and_timeout_keep_money_held():
    p = Payment(amount=500, payee="Rahul")
    assert p.elder_reply("unclear") == "unclear"
    assert p.state == HELD
    p.elder_reply("unclear")
    assert p.state == HELD and p.unclear_count == 2
    assert p.elder_reply("yes") == RELEASED  # a later clear yes still works for a low-risk payment


def test_high_risk_flow_family_not_me_cancels():
    p = high_risk_payment()
    assert p.state == VERIFYING
    p.family("not_me")
    assert p.state == CANCELLED
    assert [h["to"] for h in p.history] == [HELD, VERIFYING, CANCELLED]


def test_high_risk_elder_yes_alone_cannot_release():
    p = high_risk_payment()
    assert p.elder_reply("yes") == "waiting_family"
    assert p.state == VERIFYING
    assert p.elder_confirmed is False  # a yes before the family answered does not count later
    p.family("me")
    assert p.state == VERIFYING  # still needs the elder's yes after the family confirmed
    assert p.elder_reply("yes") == RELEASED


def test_high_risk_family_me_then_elder_no_cancels():
    p = high_risk_payment()
    p.family("me")
    assert p.elder_reply("no") == CANCELLED


def test_stop_word_cancels_from_any_open_state():
    for p in (Payment(amount=1, payee="a"), high_risk_payment()):
        assert p.elder_reply("no", stop=True) == "stopped"
        assert p.state == CANCELLED


def test_illegal_transitions():
    p = Payment(amount=500, payee="Rahul")
    with pytest.raises(TransitionError):
        p._go(RELEASED, "api", "no consent")  # release without elder yes
    p.elder_reply("no")
    with pytest.raises(TransitionError):
        p.family("me")  # terminal
    with pytest.raises(TransitionError):
        p._go(HELD, "x", "y")


def test_family_verdict_validation():
    p = high_risk_payment()
    with pytest.raises(ValueError):
        p.family("maybe")
