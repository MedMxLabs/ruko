"""The Ruko pipeline: audio -> denoise -> ASR + clone check (parallel) -> scam intent -> risk -> wallet -> speech."""
from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import asr, audio, config, ctx, db, risk, scam_intent, spoof
from .messages import say
from .voice_intent import amount_readback, parse_yes_no
from .wallet import Payment, TransitionError

log = logging.getLogger("ruko.pipeline")
_pool = ThreadPoolExecutor(max_workers=4)
# Stop bumps this so an in-flight analyze cannot land a hold after the elder already said stop.
_stop_epoch = 0
_stop_lock = threading.Lock()


def _stop_epoch_now() -> int:
    with _stop_lock:
        return _stop_epoch


def _bump_stop_epoch() -> int:
    global _stop_epoch
    with _stop_lock:
        _stop_epoch += 1
        return _stop_epoch


def _stopped_result(lang: str, check_id: str | None = None, payment: Payment | None = None) -> dict:
    return {
        "status": "ok",
        "check": db.get_check(check_id) if check_id else None,
        "payment": payment_view(payment, lang) if payment else None,
        "ui": ui("cancelled", lang),
        "speech": _speech(say("stopped", lang), lang),
        "next": "done",
        "aborted": True,
    }


def _cancel_payment(pid: str, why: str, lang: str) -> Payment | None:
    def _cancel(p: Payment) -> None:
        p.cancel("elder", why)
        p.last_message = _speech(say("stopped", lang), lang)
        db.update_alerts(p.id, "resolved: elder stopped")

    try:
        return db.mutate_payment(pid, _cancel)
    except (KeyError, TransitionError):
        return db.get_payment(pid)

UI = {
    "held": {"color": "red", "icon": "hand", "title": {"hi": "पैसा रोका गया", "en": "Payment held", "ta": "பணம் நிறுத்தப்பட்டது", "bn": "টাকা আটকানো হয়েছে", "mr": "पैसे थांबवले"}},
    "verifying": {"color": "yellow", "icon": "phone", "title": {"hi": "जाँच हो रही है", "en": "Verifying with family"}},
    "pending": {"color": "yellow", "icon": "question", "title": {"hi": "आपकी हाँ का इंतज़ार", "en": "Waiting for your yes"}},
    "released": {"color": "green", "icon": "tick", "title": {"hi": "भेज दिया (डेमो)", "en": "Sent (demo)"}},
    "cancelled": {"color": "green", "icon": "shield", "title": {"hi": "आप सुरक्षित हैं", "en": "You are safe"}},
    "safe": {"color": "green", "icon": "tick", "title": {"hi": "सुरक्षित", "en": "Safe"}},
    "unclear": {"color": "yellow", "icon": "ear", "title": {"hi": "आवाज़ साफ़ नहीं", "en": "Not clear"}},
    "error": {"color": "red", "icon": "hand", "title": {"hi": "पैसे मत भेजिए", "en": "Do not pay"}},
}


def ui(key: str, lang: str) -> dict:
    u = UI[key]
    return {"state": key, "color": u["color"], "icon": u["icon"], "title": u["title"].get(lang, u["title"]["hi"])}


def _speech(text: str, lang: str) -> dict:
    from .messages import TTS_LOCALE

    return {"text": text, "lang": lang, "locale": TTS_LOCALE.get(lang, "hi-IN")}


CLONE_WARN_AT = 0.6  # only claim "the voice may be fake" when the clone check actually says so


def safe_to_say_safe(r: risk.RiskResult, money_ask: bool, new_payee: float, scam: float) -> bool:
    """SAFETY RULE: 'आप सुरक्षित हैं' / green Safe only if the risk SCORE is LOW (below the medium threshold, no safety
    rule fired), nothing suspicious scored, and there is no money ask to a new/unclear payee.
    (A merely 'unsure clone check' bump to MEDIUM does not count as risk when there is no money and no scam signal.)"""
    return (r.risk < config.settings.medium_risk and r.override is None and scam < 0.4
            and not (money_ask and new_payee > 0))


def payee_label(name: str | None, lang: str) -> str:
    if name:
        return name
    prof = db.get_profile()
    return prof.get("contact_name") or ("आपके परिवार वाले" if lang in ("hi", "mr") else "your family member")


def payment_view(p: Payment, lang: str) -> dict:
    d = p.dict()
    d["amount_words"] = amount_readback(p.amount, lang)
    d["ui"] = ui(p.state, lang)
    return d


def _contact_names(prof: dict) -> list[str]:
    # Only the saved contact counts as family. Demo "Rahul" lives in setup, not hardwired here.
    name = (prof.get("contact_name") or "").strip()
    return [name] if name else []


def _place_callback(p: Payment, check: dict, prof: dict) -> None:
    name = prof.get("contact_name") or "Family"
    phone = prof.get("contact_phone") or "not saved"
    masked = ("XXXXXX" + phone[-4:]) if phone and phone[-4:].isdigit() else phone
    amt = f"₹{p.amount:,}" if p.amount else "money"
    db.add_alert("callback", p.id, check["id"], name, masked,
                 f"[SIMULATED CALL] Calling {name} on saved number {masked}: \"Did you send a voice note asking for {amt}"
                 f"{' to ' + p.upi_id if p.upi_id else ''}? Press 1 for yes, 2 for no.\"", status="ringing")
    db.add_alert("family_alert", p.id, check["id"], name, masked,
                 f"ALERT: A voice note claiming to be {check.get('payee') or name} asks for {amt}"
                 f"{' to ' + p.upi_id if p.upi_id else ''}. Risk {check['risk']:.2f} (clone {check['clone']:.2f}, "
                 f"scam {check['scam']:.2f}, new payee {check['new_payee']:.1f}). Payment is HELD. "
                 f"Tap 'Maine nahi bheja' or 'Haan maine bheja'.", status="sent")


def analyze(data: bytes | None = None, transcript_override: str | None = None, source: str = "upload") -> dict:
    """Run the full pipeline. Returns a response for the elder app."""
    t0 = time.time()
    epoch = _stop_epoch_now()
    prof = db.get_profile()
    lang = ctx.message_lang(prof.get("language"))
    check_id = "chk_" + uuid.uuid4().hex[:10]
    timings: dict[str, float] = {}
    q = None
    try:
        if data is not None:
            raw = audio.decode_bytes(data)
            clean = audio.decode_bytes(data, denoise=True)
            del data  # audio bytes are not kept anywhere after decoding
            timings["decode"] = round(time.time() - t0, 2)
            q = audio.quality(raw)
            t1 = time.time()
            f_asr = _pool.submit(asr.transcribe, clean, lang, True)
            f_sp = _pool.submit(spoof.score, raw, q.snr_db)
            tr, sp = f_asr.result(timeout=300), f_sp.result(timeout=300)
            timings["asr_and_clone"] = round(time.time() - t1, 2)
            del raw, clean
        elif transcript_override is not None and config.settings.allow_text_analyze:
            tr = asr.Transcript(text=transcript_override, language=lang, language_prob=1.0, confidence=1.0,
                                engine="text", languages=asr.mixed_languages(transcript_override, lang))
            sp = spoof.SpoofResult(score=0.5, confident=False, method="none (text only)", note="no audio given")
        else:
            raise ValueError("no audio")
    except audio.AudioError as e:
        log.warning("audio error: %s", e)
        return _unclear(check_id, lang, prof, source, reason=str(e), timings=timings)
    except Exception as e:  # noqa: BLE001
        log.exception("pipeline failure")
        db.save_check({"id": check_id, "created_at": time.time(), "source": source, "status": "error",
                       "transcript": "", "reasons": [f"pipeline error: {e}"], "audio_deleted": 1, "level": "unknown"})
        return {"status": "error", "check": db.get_check(check_id), "payment": None, "ui": ui("error", lang),
                "speech": _speech(say("api_fail", lang), lang), "next": "done"}

    if tr.confidence < config.settings.asr_min_conf or not tr.text.strip():
        return _unclear(check_id, lang, prof, source, transcript=tr, spoof_res=sp, quality=q, timings=timings)

    t2 = time.time()
    intent = scam_intent.analyse_text(tr.text, _contact_names(prof))
    known = [prof.get("contact_upi") or ""] + [p.upi_id for p in db.list_payments() if p.state == "released" and p.upi_id]
    np_score, np_reason = scam_intent.new_payee_score(intent, known)
    reasons = list(intent.signal_labels) + ([np_reason] if np_score > 0 else [])
    if sp.score >= 0.7:
        reasons.insert(0, "voice sounds synthetic / cloned")
    r = risk.assess(sp.score, intent.scam_score, np_score, intent.amount, clone_confident=sp.confident, reasons=reasons,
                    signals=intent.signals, fuzzy_payee="very close to saved" in np_reason)
    timings["intent_and_risk"] = round(time.time() - t2, 3)
    timings["total"] = round(time.time() - t0, 2)
    saved = [n.lower() for n in _contact_names(prof)]
    # the payee is the saved family member only if the note really names them; otherwise it is an unknown account
    payee = intent.payee if intent.payee and intent.payee.lower() in saved else None
    claimed = intent.payee
    check = {
        "id": check_id, "created_at": time.time(), "source": source, "status": "ok", "transcript": tr.text,
        "language": tr.language, "languages": tr.languages, "asr_conf": tr.confidence, "asr_engine": tr.engine,
        "clone": sp.score, "clone_confident": int(sp.confident), "clone_method": sp.method, "scam": intent.scam_score,
        "rules_score": intent.rules_score, "llm_score": intent.llm_score, "signals": intent.signals,
        "amount": intent.amount, "upi_id": intent.upi_id, "payee": payee, "new_payee": np_score, "risk": r.risk,
        "level": r.level, "action": r.action, "reasons": r.reasons, "quality": q.dict() if q else None,
        "audio_deleted": 1, "timings": timings,
    }
    db.save_check(check)
    db.update_profile(unclear_streak=0)

    contact = payee_label(None, lang)  # whom we call back: ALWAYS the saved family contact, never a name from the note
    who = payee_label(payee, lang) if payee else (intent.upi_id or ("अनजान खाता" if lang in ("hi", "mr") else "an unknown account"))
    if not payee and not intent.upi_id and prof.get("contact_name") and not (intent.signals and "authority" in intent.signals):
        who = contact  # no stranger named, no UPI: treat as the family member's own request (e.g. "mere wale UPI")
    payment = None
    if r.action == "no_payment":
        if safe_to_say_safe(r, intent.money_ask, np_score, intent.scam_score):
            speech, view, nxt = say("no_payment", lang), ui("safe", lang), "done"
        else:  # suspicious but no amount found: never reassure; warn and tell the family
            speech, view, nxt = say("caution_no_payment", lang), ui("unclear", lang), "done"
            name = prof.get("contact_name") or "Family"
            db.add_alert("family_alert", None, check_id, name, prof.get("contact_phone") or "",
                         f"ALERT: a suspicious voice note without a clear amount (risk {r.risk:.2f}, scam {intent.scam_score:.2f}). "
                         f"Please call her. Transcript: {tr.text[:160]}", status="sent")
    else:
        if intent.amount:
            payment = Payment(amount=intent.amount, payee=who, upi_id=intent.upi_id, check_id=check_id,
                              risk_level=r.level, requires_family=r.action == "hold_and_verify")
        amount_words = amount_readback(intent.amount, lang) if intent.amount else ""
        if r.action == "hold_and_verify":
            if payment:
                if _stop_epoch_now() != epoch:
                    return _stopped_result(lang, check_id)
                payment.hold(f"risk {r.risk:.2f} ({r.level})")
                payment.start_verification()
                voice_fake = sp.score >= CLONE_WARN_AT and sp.confident
                speech = say("high_hold" if voice_fake else "high_hold_scam", lang, payee=contact, amount=amount_words)
                payment.last_message = _speech(speech, lang)
                # Persist before family alerts so Stop can cancel a real row; re-check epoch after save.
                db.save_payment(payment)
                if _stop_epoch_now() != epoch:
                    cancelled = _cancel_payment(payment.id, "elder stopped during analyze", lang)
                    return _stopped_result(lang, check_id, cancelled)
                _place_callback(payment, check, prof)
                if _stop_epoch_now() != epoch:
                    cancelled = _cancel_payment(payment.id, "elder stopped during analyze", lang)
                    return _stopped_result(lang, check_id, cancelled)
                view, nxt = ui("held", lang), "await_family"
            else:
                # High risk but no amount: warn + family alert, no fake payment row (verify would 404).
                # next=done — no payment id to poll; UI must not wait on await_family.
                if _stop_epoch_now() != epoch:
                    return _stopped_result(lang, check_id)
                speech = say("high_no_amount", lang, payee=contact)
                view, nxt = ui("held", lang), "done"
                name = prof.get("contact_name") or "Family"
                phone = prof.get("contact_phone") or ""
                masked = ("XXXXXX" + phone[-4:]) if phone and phone[-4:].isdigit() else phone
                db.add_alert(
                    "family_alert", None, check_id, name, masked,
                    f"ALERT: high-risk voice note with no clear amount (risk {r.risk:.2f}, scam {intent.scam_score:.2f}, "
                    f"clone {sp.score:.2f}). Please call her. Transcript: {tr.text[:160]}",
                    status="sent",
                )
        else:
            if _stop_epoch_now() != epoch:
                return _stopped_result(lang, check_id)
            key = "low_ask" if r.level == "low" else "medium_ask"
            speech = say(key, lang, payee=who, amount=amount_words)
            view, nxt = ui("pending", lang), "await_reply"
            if payment:
                payment.last_message = _speech(speech, lang)
                db.save_payment(payment)
                if _stop_epoch_now() != epoch:
                    cancelled = _cancel_payment(payment.id, "elder stopped during analyze", lang)
                    return _stopped_result(lang, check_id, cancelled)
    return {"status": "ok", "check": db.get_check(check_id), "payment": payment_view(payment, lang) if payment else None,
            "ui": view, "speech": _speech(speech, lang), "next": nxt}


def _unclear(check_id, lang, prof, source, reason="", transcript=None, spoof_res=None, quality=None, timings=None) -> dict:
    streak = int(prof.get("unclear_streak") or 0) + 1
    db.update_profile(unclear_streak=streak)
    db.save_check({
        "id": check_id, "created_at": time.time(), "source": source, "status": "unclear",
        "transcript": transcript.text if transcript else "", "language": transcript.language if transcript else None,
        "asr_conf": transcript.confidence if transcript else 0.0, "asr_engine": transcript.engine if transcript else None,
        "clone": spoof_res.score if spoof_res else None, "clone_confident": int(spoof_res.confident) if spoof_res else 0,
        "clone_method": spoof_res.method if spoof_res else None, "level": "unclear", "action": "retry",
        "reasons": [reason or "speech recognition confidence too low"], "quality": quality.dict() if quality else None,
        "audio_deleted": 1, "timings": timings or {},
    })
    buttons = streak >= 2
    who = payee_label(None, lang)
    text = say("unclear_note_buttons", lang, payee=who) if buttons else say("unclear_note", lang)
    return {"status": "unclear", "check": db.get_check(check_id), "payment": None, "ui": ui("unclear", lang),
            "speech": _speech(text, lang), "next": "buttons_note" if buttons else "retry", "attempts": streak}


def escalate_unclear(check_id: str, ask_family: bool) -> dict:
    """After two unclear notes, the elder pressed green (ask family) or red (ignore)."""
    prof = db.get_profile()
    lang = ctx.message_lang(prof.get("language"))
    db.update_profile(unclear_streak=0)
    who = payee_label(None, lang)
    if ask_family:
        db.add_alert("family_alert", None, check_id, who, prof.get("contact_phone") or "",
                     "Dadi/Nani received a voice note Ruko could not understand (too noisy). Please call her before she pays anyone.")
        return {"ui": ui("verifying", lang), "speech": _speech(say("asked_family", lang, payee=who), lang)}
    return {"ui": ui("safe", lang), "speech": _speech(say("stopped", lang), lang)}


def elder_reply(payment_id: str, text: str | None, via: str = "voice", asr_conf: float | None = None) -> dict:
    prof = db.get_profile()
    lang = ctx.message_lang(prof.get("language"))
    parsed = parse_yes_no(text)
    if asr_conf is not None and asr_conf < 0.35 and via == "voice" and not parsed["stop"]:
        parsed = {"intent": "unclear", "stop": False, "matched": [], "reason": "speech not clear"}
    box: dict = {}

    def _apply(p: Payment) -> None:
        outcome = p.elder_reply(parsed["intent"], stop=parsed["stop"])
        who, amt = p.payee, amount_readback(p.amount, lang)
        show_buttons = False
        if outcome == "released":
            speech = say("released", lang, payee=who, amount=amt)
        elif outcome == "stopped":
            speech = say("stopped", lang)
        elif outcome == "cancelled":
            speech = say("cancelled", lang)
        elif outcome == "waiting_family":
            speech = say("waiting_family", lang, payee=payee_label(None, lang))
        elif outcome == "unclear":
            show_buttons = p.unclear_count >= 2
            speech = say("use_buttons", lang) + " " + say("readback", lang, payee=who, amount=amt) if show_buttons else say("unclear_reply", lang)
        else:
            speech = say("cancelled" if p.state == "cancelled" else "released", lang, payee=who, amount=amt)
        if p.state == "released":
            db.update_alerts(p.id, "resolved: released")
        elif p.state == "cancelled":
            db.update_alerts(p.id, "resolved: cancelled")
        p.last_message = _speech(speech, lang)
        box.update(outcome=outcome, speech=speech, show_buttons=show_buttons)

    p = db.mutate_payment(payment_id, _apply)
    if box.get("outcome") == "stopped":
        stop_all("elder said stop")
        p = db.get_payment(payment_id) or p
    return {"heard": text or "", "via": via, "parsed": parsed, "outcome": box["outcome"], "payment": payment_view(p, lang),
            "ui": ui(p.state, lang), "speech": _speech(box["speech"], lang), "show_buttons": box["show_buttons"]}


def family_verify(payment_id: str, verdict: str) -> dict:
    prof = db.get_profile()
    lang = ctx.message_lang(prof.get("language"))
    box: dict = {}

    def _apply(p: Payment) -> None:
        p.family(verdict)
        if verdict == "not_me":
            speech = say("family_not_me", lang, payee=payee_label(None, lang))
            db.update_alerts(p.id, "resolved: family said NOT ME -> cancelled")
        else:
            speech = say("family_me", lang, payee=payee_label(None, lang), amount=amount_readback(p.amount, lang))
            db.update_alerts(p.id, "family said IT WAS ME -> waiting for elder's yes")
        p.last_message = _speech(speech, lang)
        box["speech"] = speech

    p = db.mutate_payment(payment_id, _apply)
    return {"payment": payment_view(p, lang), "ui": ui(p.state, lang), "speech": _speech(box["speech"], lang)}


def stop_all(why: str = "elder said ruko") -> list[str]:
    # Bump first so any in-flight analyze that started before this Stop cannot land a new hold.
    _bump_stop_epoch()
    lang = ctx.message_lang(db.get_profile().get("language"))
    stopped = []
    for open_p in db.list_payments(open_only=True):
        cancelled = _cancel_payment(open_p.id, why, lang)
        if cancelled is not None and cancelled.state == "cancelled":
            stopped.append(open_p.id)
    return stopped
