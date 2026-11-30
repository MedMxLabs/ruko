"""FastAPI app: elder PWA + family dashboard + JSON API.  Run: uvicorn ruko.main:app --app-dir backend"""
from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send
from pydantic import BaseModel

from . import __version__, asr, audio, config, ctx, db, pipeline, spoof, tts
from .messages import LANGS, say
from .voice_intent import digits_readback, extract_name, extract_phone, parse_yes_no
from .wallet import TransitionError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ruko")

_models = {"asr": "not loaded", "spoof": "not loaded"}


# Optional override so the EN ⇄ हिं UI toggle can ask for warnings / titles in that language
# without changing the elder's spoken language (used as the ASR hint).
class UILangMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        lang = None
        if scope["type"] == "http":
            for k, v in scope.get("headers") or []:
                if k == b"x-ruko-ui-lang":
                    cand = v.decode("latin-1").strip().lower()
                    if cand in ("hi", "en"):
                        lang = cand
                    break
        token = ctx.ui_lang.set(lang)
        try:
            await self.app(scope, receive, send)
        finally:
            ctx.ui_lang.reset(token)


def _preload():
    try:
        if config.settings.asr_engine == "whisper":
            asr.get_model()
            _models["asr"] = f"faster-whisper {config.settings.whisper_model} ready"
    except Exception as e:  # noqa: BLE001
        _models["asr"] = f"error: {e}"
    if config.settings.spoof_engine == "hf":
        spoof._load()
    st = spoof.model_status()
    _models["spoof"] = "ready: " + st["model"] if st["loaded"] else f"heuristic ({st['error'] or 'disabled'})"


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    db.conn()
    if config.settings.preload_models:
        threading.Thread(target=_preload, daemon=True).start()
    yield


app = FastAPI(
    title="Ruko API",
    version=__version__,
    description="Ruko. Pehle confirm karo. (Payment hold is SIMULATED.)",
    lifespan=_lifespan,
)

class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return r


# The Android app (Capacitor) loads the UI from https://localhost and calls this API cross-origin.
# No cookies or credentials are used, so a plain origin allow-list is enough. RUKO_CORS="*" allows any origin.
_cors = [o.strip() for o in config.settings.cors_origins.split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_cors, allow_methods=["GET", "POST"], allow_headers=["*"],
                   allow_credentials=False)
app.add_middleware(GZipMiddleware, minimum_size=1024)   # CSS/JS/SVG/JSON; audio and woff2 are already compressed
app.add_middleware(UILangMiddleware)
app.add_middleware(SecurityHeaders)


# ------------------------------------------------------------------ helpers ----
def _lang() -> str:
    return db.get_profile().get("language") or "hi"


def _msg_lang() -> str:
    """Language for spoken/shown warnings. The UI toggle may pin this to hi or en."""
    return ctx.message_lang(_lang())


async def _read_upload(file: UploadFile | None) -> bytes | None:
    if file is None:
        return None
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "audio too large (max 15 MB)")
    return data or None


def _short_asr(data: bytes) -> tuple[str, float]:
    """Transcribe a short elder reply in the elder's chosen language."""
    try:
        a = audio.decode_bytes(data, denoise=True, max_seconds=20)
    except audio.AudioError:
        return "", 0.0
    tr = asr.transcribe(a, hint=_lang(), detect=False)
    return tr.text, tr.confidence


# --------------------------------------------------------------------- API ----
@app.get("/api/health")
def health():
    groq = bool(config.settings.groq_api_key)
    sarvam = bool(config.settings.sarvam_api_key)
    return {"ok": True, "version": __version__, "models": _models, "ffmpeg": audio.ffmpeg_available(),
            "asr_engine": config.settings.asr_engine, "spoof": spoof.model_status(),
            "llm": "groq" if groq else ("ollama" if config.settings.ollama_url else "rules only"),
            "tts": config.settings.tts_engine, "payment_hold": "SIMULATED",
            "keys": {
                "GROQ_API_KEY": "set" if groq else "key not set",
                "SARVAM_API_KEY": "set" if sarvam else "key not set",
            }}


@app.get("/api/profile")
def get_profile():
    p = db.get_profile()
    return {**p, "languages": LANGS, "consented": bool(p.get("consent_at")), "setup_done": bool(p.get("contact_phone"))}


class SetupIn(BaseModel):
    language: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_upi: str | None = None


@app.post("/api/setup")
def setup(body: SetupIn):
    fields = {k: v for k, v in body.model_dump().items() if v}
    if "language" in fields and fields["language"] not in LANGS:
        raise HTTPException(400, f"language must be one of {list(LANGS)}")
    if "contact_phone" in fields:
        ph = extract_phone(fields["contact_phone"]) or ("".join(c for c in fields["contact_phone"] if c.isdigit())[-10:])
        if len(ph) != 10:
            raise HTTPException(400, "phone must have 10 digits")
        fields["contact_phone"] = ph
    p = db.update_profile(**fields)
    lang = p.get("language") or "hi"
    speech = say("contact_saved", lang, payee=p.get("contact_name") or "") if body.contact_phone else ""
    return {"profile": p, "speech": {"text": speech, "lang": lang}}


@app.post("/api/setup/parse")
async def setup_parse(text: str | None = Form(None), audio_file: UploadFile | None = File(None, alias="audio")):
    """Elder speaks 'Rahul, 98xxxxxxxx' -> name + phone + digit-by-digit read-back."""
    data = await _read_upload(audio_file)
    heard = text or ""
    if data:
        heard, _ = _short_asr(data)
    lang = _msg_lang()
    name, phone = extract_name(heard), extract_phone(heard)
    ok = bool(name and phone)
    speech = say("contact_readback", lang, payee=name, digits=digits_readback(phone, lang)) if ok else say("contact_unclear", lang)
    return {"heard": heard, "ok": ok, "name": name, "phone": phone, "speech": {"text": speech, "lang": lang}}


class ConsentIn(BaseModel):
    agree: bool | None = None
    text: str | None = None


@app.post("/api/consent")
def consent(body: ConsentIn):
    agree = body.agree if body.agree is not None else parse_yes_no(body.text)["intent"] == "yes"
    db.update_profile(consent_at=time.time() if agree else None)
    return {"consented": agree}


@app.post("/api/analyze")
async def analyze(audio_file: UploadFile | None = File(None, alias="audio"), sample: str | None = Form(None),
                  transcript: str | None = Form(None), source: str = Form("upload")):
    """Audio in -> transcript, language, clone score, scam score, payee/UPI/amount, risk, wallet state, speech."""
    if not db.get_profile().get("consent_at"):
        raise HTTPException(403, "consent required before analysing audio")
    data = await _read_upload(audio_file)
    if sample:
        p = (config.settings.frontend_dir / "samples" / Path(sample).name)
        if not p.exists():
            raise HTTPException(404, "unknown sample")
        data, source = p.read_bytes(), f"demo:{p.name}"
    if data is None and not transcript:
        raise HTTPException(400, "send an audio file, a demo sample name, or (for testing) a transcript")
    return pipeline.analyze(data, transcript_override=None if data else transcript, source=source)


class PaymentIn(BaseModel):
    action: str  # create | hold | release | cancel
    payment_id: str | None = None
    amount: int | None = None
    payee: str | None = None
    upi_id: str | None = None


@app.post("/api/payment")
def payment(body: PaymentIn):
    """Mock UPI wallet. create/hold/cancel are direct; release goes through the safety rules."""
    from .wallet import Payment

    lang = _msg_lang()
    try:
        if body.action == "create":
            if not body.amount or body.amount <= 0:
                raise HTTPException(400, "amount required")
            p = Payment(amount=body.amount, payee=body.payee or "Unknown", upi_id=body.upi_id)
            db.save_payment(p)
        else:
            def _apply(p: Payment) -> None:
                if body.action == "hold":
                    p.hold("manual hold", actor="api")
                elif body.action == "cancel":
                    p.cancel("api", "cancelled via API")
                elif body.action == "release":
                    p._go("released", "api", "release via API")  # raises unless elder YES (+ family) already given
                else:
                    raise HTTPException(400, "action must be create|hold|release|cancel")

            try:
                p = db.mutate_payment(body.payment_id or "", _apply)
            except KeyError as e:
                raise HTTPException(404, "payment not found") from e
    except TransitionError as e:
        raise HTTPException(409, str(e)) from e
    return {"payment": pipeline.payment_view(p, lang), "simulated": True}


@app.get("/api/payments/{payment_id}")
def get_payment(payment_id: str):
    p = db.get_payment(payment_id)
    if p is None:
        raise HTTPException(404, "payment not found")
    return {"payment": pipeline.payment_view(p, _msg_lang())}


class VerifyIn(BaseModel):
    payment_id: str
    verdict: str  # me | not_me


@app.post("/api/verify")
def verify(body: VerifyIn):
    """Family member's answer from the dashboard (or the simulated callback)."""
    try:
        return pipeline.family_verify(body.payment_id, body.verdict)
    except KeyError as e:
        raise HTTPException(404, "payment not found") from e
    except (TransitionError, ValueError) as e:
        raise HTTPException(409, str(e)) from e


@app.post("/api/voice-reply")
async def voice_reply(payment_id: str = Form(...), text: str | None = Form(None), via: str = Form("voice"),
                      audio_file: UploadFile | None = File(None, alias="audio")):
    """The elder's spoken yes/no (audio or browser speech-recognition text). Buttons send via=button."""
    data = await _read_upload(audio_file)
    conf = None
    if data:
        text, conf = _short_asr(data)
    try:
        return pipeline.elder_reply(payment_id, text, via=via, asr_conf=conf)
    except KeyError as e:
        raise HTTPException(404, "payment not found") from e


@app.post("/api/payments/{payment_id}/timeout")
def reply_timeout(payment_id: str):
    """15 s without a reply: the payment stays on hold (never sent)."""
    try:
        r = pipeline.elder_reply(payment_id, "", via="timeout")
    except KeyError as e:
        raise HTTPException(404, "payment not found") from e
    return r


@app.post("/api/stop")
def stop():
    """'Ruko' / 'Cancel karo' at any time: cancel every open payment."""
    ids = pipeline.stop_all()
    lang = _msg_lang()
    return {"stopped": ids, "speech": {"text": say("stopped", lang), "lang": lang}, "ui": pipeline.ui("cancelled", lang)}


class EscalateIn(BaseModel):
    check_id: str | None = None
    ask_family: bool


@app.post("/api/escalate")
def escalate(body: EscalateIn):
    return pipeline.escalate_unclear(body.check_id or "", body.ask_family)


@app.post("/api/intent")
async def intent(text: str | None = Form(None), audio_file: UploadFile | None = File(None, alias="audio")):
    """Generic yes/no understanding (used by the consent and setup screens)."""
    data = await _read_upload(audio_file)
    if data:
        text, _ = _short_asr(data)
    return {"heard": text or "", **parse_yes_no(text)}


@app.get("/api/dashboard")
def dashboard():
    checks = db.list_checks()
    pays = {p.check_id: p for p in db.list_payments()}
    lang = _msg_lang()
    for c in checks:
        p = pays.get(c["id"])
        c["payment"] = pipeline.payment_view(p, lang) if p else None
    open_p = [pipeline.payment_view(p, lang) for p in db.list_payments(open_only=True)]
    return {"profile": db.get_profile(), "checks": checks, "open_payments": open_p, "alerts": db.list_alerts(),
            "stats": {"checks": len(checks), "held_or_verifying": sum(1 for p in open_p if p["state"] in ("held", "verifying")),
                      "cancelled": sum(1 for p in pays.values() if p.state == "cancelled"),
                      "released": sum(1 for p in pays.values() if p.state == "released"),
                      "money_saved": sum(p.amount for p in pays.values() if p.state == "cancelled")},
            "simulated": True}


@app.get("/api/tts")
def tts_endpoint(text: str, lang: str = "hi"):
    data = tts.synthesize(text[:600], lang if lang in LANGS else "hi")
    if not data:
        return Response(status_code=204)
    mime = "audio/wav" if data[:4] == b"RIFF" else "audio/mpeg"
    return Response(content=data, media_type=mime, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/samples")
def samples():
    meta = config.settings.frontend_dir / "samples" / "samples.json"
    return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else []


@app.post("/api/reset")
def reset_demo():
    """Clear checks, payments and alerts (keeps language, consent and contact)."""
    db.reset()
    return {"ok": True}


# ---------------------------------------------------------------- frontend ----
FRONT = config.settings.frontend_dir


@app.get("/family")
def family_page():
    return FileResponse(FRONT / "family.html")


@app.get("/about")
def about_page():
    return FileResponse(FRONT / "about.html")


@app.exception_handler(TransitionError)
def _te(_req, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


app.mount("/", StaticFiles(directory=str(FRONT), html=True), name="frontend")
