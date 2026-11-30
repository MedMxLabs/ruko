"""Risk = 0.4 x clone + 0.4 x scam + 0.2 x new payee.  > 0.6 = HIGH.

Decision policy (fail closed):
  HIGH                                 -> hold payment, simulated callback to the saved number, family alert
  MEDIUM and amount > callback amount  -> same as HIGH
  MEDIUM / LOW with an amount          -> read amount + payee back, elder must say a clear YES
  low-confidence clone check           -> at least MEDIUM
  ASR failed / unclear                 -> no payment, ask to repeat
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from . import config

W_CLONE, W_SCAM, W_PAYEE = 0.4, 0.4, 0.2


@dataclass
class RiskResult:
    risk: float
    level: str  # low | medium | high
    action: str  # hold_and_verify | confirm_with_elder | no_payment
    reasons: list[str]
    override: str | None = None  # safety rule that raised the level above what the formula alone gave

    def dict(self) -> dict:
        return asdict(self)


def combine(clone: float, scam: float, new_payee: float) -> float:
    clone, scam, new_payee = (max(0.0, min(1.0, float(v))) for v in (clone, scam, new_payee))
    return round(W_CLONE * clone + W_SCAM * scam + W_PAYEE * new_payee, 3)


_ORDER = {"low": 0, "medium": 1, "high": 2}


def assess(clone: float, scam: float, new_payee: float, amount: int | None, clone_confident: bool = True,
           reasons: list[str] | None = None, signals: list[str] | tuple[str, ...] = (),
           fuzzy_payee: bool = False) -> RiskResult:
    s = config.settings
    risk = combine(clone, scam, new_payee)
    reasons = list(reasons or [])
    sig = set(signals)
    if risk > s.high_risk:
        level = "high"
    elif risk >= s.medium_risk:
        level = "medium"
    else:
        level = "low"
    # ---- safety floors: the formula number is kept as-is; these only raise the LEVEL ----
    override = None
    money = "money_ask" in sig or amount is not None
    floor, why = "low", None
    if "authority" in sig and money and sig & {"urgency", "secrecy"}:
        floor, why = "high", "police/CBI/customs script + money + pressure (digital-arrest pattern)"
    elif "otp_pin" in sig and money:
        floor, why = "high", "asks for OTP/PIN together with money"
    elif scam >= 0.7 and money:
        floor, why = "medium", "strong scam signals with a money ask"
    elif fuzzy_payee:
        floor, why = "medium", "payee UPI only nearly matches a saved one (speech slip or look-alike)"
    if _ORDER[floor] > _ORDER[level]:
        level, override = floor, why
        reasons.append("safety rule: " + why)
    if not clone_confident and level == "low":
        level = "medium"
        reasons.append("voice check was not confident (short or poor-quality audio)")
    if amount is None:
        action = "hold_and_verify" if level == "high" else "no_payment"
    elif level == "high" or (level == "medium" and amount > s.callback_amount):
        action = "hold_and_verify"
    elif not clone_confident and amount > s.callback_amount:
        action = "hold_and_verify"
    else:
        action = "confirm_with_elder"
    return RiskResult(risk=risk, level=level, action=action, reasons=reasons, override=override)
