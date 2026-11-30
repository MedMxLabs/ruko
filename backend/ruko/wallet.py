"""Mock UPI wallet state machine.  THE PAYMENT HOLD IS SIMULATED - no real money moves.

States: pending -> held -> verifying -> released | cancelled
Money is released ONLY on a clear spoken (or button) YES from the elder after the amount was read back,
AND - if the payment needed family verification - only after the family said "Haan, maine bheja".
Silence, unclear replies and timeouts never release money.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field

PENDING, HELD, VERIFYING, RELEASED, CANCELLED = "pending", "held", "verifying", "released", "cancelled"
TERMINAL = {RELEASED, CANCELLED}
ALLOWED = {
    PENDING: {HELD, RELEASED, CANCELLED},
    HELD: {VERIFYING, RELEASED, CANCELLED},
    VERIFYING: {HELD, RELEASED, CANCELLED},
    RELEASED: set(),
    CANCELLED: set(),
}


class TransitionError(ValueError):
    pass


@dataclass
class Payment:
    amount: int
    payee: str
    upi_id: str | None = None
    check_id: str | None = None
    risk_level: str = "low"
    requires_family: bool = False
    id: str = field(default_factory=lambda: "pay_" + uuid.uuid4().hex[:10])
    state: str = PENDING
    family_verdict: str | None = None  # "me" | "not_me"
    elder_confirmed: bool = False
    unclear_count: int = 0
    simulated: bool = True
    last_message: dict | None = None  # latest thing Ruko should say to the elder about this payment
    history: list[dict] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def dict(self) -> dict:
        return asdict(self)

    # ------------------------------------------------------------ core ----
    def _go(self, to: str, actor: str, why: str) -> None:
        if to not in ALLOWED[self.state]:
            raise TransitionError(f"illegal transition {self.state} -> {to}")
        if to == RELEASED and not self.can_release():
            raise TransitionError("release needs a clear elder YES" + (" and family confirmation" if self.requires_family else ""))
        self.history.append({"from": self.state, "to": to, "actor": actor, "why": why, "at": time.time()})
        self.state = to
        self.updated_at = time.time()

    def can_release(self) -> bool:
        if not self.elder_confirmed:
            return False
        if self.requires_family and self.family_verdict != "me":
            return False
        return self.family_verdict != "not_me"

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL

    # ------------------------------------------------------- operations ----
    def hold(self, why: str = "high risk", actor: str = "risk_engine") -> None:
        if self.state == PENDING:
            self._go(HELD, actor, why)

    def start_verification(self, why: str = "callback placed to saved number") -> None:
        if self.state == PENDING:
            self.hold("needs family verification")
        if self.state == HELD:
            self._go(VERIFYING, "callback", why)

    def cancel(self, actor: str, why: str) -> None:
        if not self.terminal:
            self._go(CANCELLED, actor, why)

    def family(self, verdict: str) -> None:
        """verdict: 'me' (Haan, maine bheja) or 'not_me' (Maine nahi bheja)."""
        if verdict not in {"me", "not_me"}:
            raise ValueError("verdict must be 'me' or 'not_me'")
        if self.terminal:
            raise TransitionError(f"payment already {self.state}")
        self.family_verdict = verdict
        self.updated_at = time.time()
        if verdict == "not_me":
            self._go(CANCELLED, "family", "family: not me")
        else:
            self.history.append({"from": self.state, "to": self.state, "actor": "family", "why": "family: it was me", "at": time.time()})

    def elder_reply(self, intent: str, stop: bool = False) -> str:
        """Apply the elder's yes/no/unclear. Returns an outcome code for the UI."""
        if self.terminal:
            return self.state
        if intent == "no":
            self.cancel("elder", "elder said stop" if stop else "elder said no")
            return "stopped" if stop else CANCELLED
        if intent == "yes":
            self.elder_confirmed = True
            if self.can_release():
                self._go(RELEASED, "elder", "elder said yes after read-back")
                return RELEASED
            self.elder_confirmed = False  # a yes before the family confirms does not count later
            return "waiting_family"
        # unclear / silence / timeout -> never send
        self.unclear_count += 1
        if self.state == PENDING:
            self._go(HELD, "elder", "unclear reply or timeout")
        return "unclear"
