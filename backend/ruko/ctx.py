"""Request-scoped UI language (the EN ⇄ हिं toggle), without touching the elder's spoken language."""
from __future__ import annotations

from contextvars import ContextVar

ui_lang: ContextVar[str | None] = ContextVar("ruko_ui_lang", default=None)


def message_lang(profile_lang: str | None = None) -> str:
    return ui_lang.get() or profile_lang or "hi"
