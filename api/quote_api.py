"""
Frio Energy Services — website API
- POST /api/quote  — quote form submissions
- GET  /api/quotes — list quotes (internal)
- POST /api/chat   — Grok-powered site assistant (xAI key stays on the server)
- POST /api/lead   — capture a prospect and text Matt

Staging must set SALES_DB to a copy, not the live sales tracker.
LEAD_DB_MUST_BE_STAGING=1 refuses the live database path.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import re
import smtplib
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

logger = logging.getLogger("frio-api")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Frio Energy Website API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://frioenergyservices.com",
        "https://www.frioenergyservices.com",
        "http://frioenergyservices.com",
        "http://www.frioenergyservices.com",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "http://127.0.0.1:8765",
        "http://localhost:8765",
        "https://conem145.github.io",
        "https://api.frioenergyservices.com",
    ],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

QUOTES_FILE = os.environ.get("QUOTES_FILE", "/opt/frio-api/quotes.json")
CHATS_FILE = os.environ.get("CHATS_FILE", "/opt/frio-api/chats.json")
XAI_API_KEY = os.environ.get("XAI_API_KEY", "").strip()
XAI_BASE_URL = os.environ.get("XAI_BASE_URL", "https://api.x.ai/v1")
XAI_MODEL = os.environ.get("XAI_MODEL", "grok-4.5")

CHAT_NOTIFY_TO = os.environ.get("CHAT_NOTIFY_TO", "").strip()
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", "").strip() or SMTP_USER
SMTP_TLS = os.environ.get("SMTP_TLS", "1").strip() not in ("0", "false", "no")

_CHAT_LIMIT = int(os.environ.get("CHAT_RATE_LIMIT", "20"))
_CHAT_WINDOW_SEC = int(os.environ.get("CHAT_RATE_WINDOW", "3600"))
_chat_hits: dict[str, deque] = defaultdict(deque)
_QUOTE_LIMIT = int(os.environ.get("QUOTE_RATE_LIMIT", "10"))
_QUOTE_WINDOW_SEC = int(os.environ.get("QUOTE_RATE_WINDOW", "3600"))
_quote_hits: dict[str, deque] = defaultdict(deque)
_LEAD_LIMIT = int(os.environ.get("LEAD_RATE_LIMIT", "5"))
_LEAD_WINDOW_SEC = int(os.environ.get("LEAD_RATE_WINDOW", "3600"))
_lead_hits: dict[str, deque] = defaultdict(deque)
QUOTES_READ_SECRET = os.environ.get("QUOTES_READ_SECRET", "").strip()
_QUOTE_FIELDS = ("name", "company", "email", "phone", "location", "powerNeed", "timeline", "details")

LIVE_SALES_DB = "/opt/fes-sales/data/fes_sales_tracker.db"
LEAD_SMS_TO = os.environ.get("LEAD_SMS_TO", "+17132036112").strip()
QUO_API_KEY = os.environ.get("QUO_API_KEY", "").strip()
QUO_FROM = os.environ.get("QUO_FROM", "").strip()
QUO_SEND_SMS = os.environ.get("QUO_SEND_SMS", "0").strip() in ("1", "true", "yes")

_BANNED_BRAND = re.compile(r"\b(weichai|generac|magnum|mgg|mesa)\b", re.IGNORECASE)
_ASK_PRICE = re.compile(
    r"(\$\s?\d|\b(price|priced|pricing|how much|rate|rates|cost|costs|charge|charges|per month)\b)",
    re.IGNORECASE,
)
_ASK_AVAIL = re.compile(
    r"\b(available|availability|in stock|on the yard|can you deliver|when can you(?: deliver| set| be there)?|do you have (?:a |any )?(?:unit|generator|genset|one))\b",
    re.IGNORECASE,
)
_PRICE_IN_REPLY = re.compile(
    r"\$\s?\d|\b\d[\d,]*(?:\.\d+)?\s*(?:dollars|usd)\b|\bper month\b|\ba month\b",
    re.IGNORECASE,
)
_PROMISE_IN_REPLY = re.compile(
    r"\b(we have (?:a |one |units )?(?:ready|available)|in stock|unit is available|can deliver (?:tomorrow|today|this week)|on the yard ready)\b",
    re.IGNORECASE,
)

PRICE_REFUSAL = (
    "I can't give a price or a rate in this chat. "
    "Call (830) 346-1222 or use the form below and a person will price the job."
)
AVAIL_REFUSAL = (
    "I can't promise that a unit is available or give a delivery date. "
    "Call (830) 346-1222 or send your location and the job in the form below and the team will check."
)
BRAND_REFUSAL = (
    "We rent natural gas generators from 50 to 400 kW. "
    "I don't discuss equipment brands. Call (830) 346-1222 if you want to talk through a job."
)

FRIO_SYSTEM_PROMPT = """You are the website chat assistant for Frio Energy Services.
Answer only from the facts below. If a fact is not in this list, say you don't have it and give the phone number.

Facts:
- Natural gas generator rentals, about 50 to 400 kW.
- Units run on wellhead gas.
- Frio does delivery, setup, fuel connection, maintenance, and teardown. No subcontractors.
- 24/7 field support. Own crew. No subcontractors.
- Frio Intelligence is generator rental powered by superintelligence: AI-run power for the oilfield.
- Superintelligence on this site means only these systems: 24/7 AI monitoring and shutdown alerts, the AI dispatch line, the AI crew app, the customer login and Frio app, and Ask Frio. Do not add capabilities beyond that list.
- Frio Intelligence watches every unit 24/7. It texts the crew when a unit shuts down or stops reporting, and again when the unit is back up.
- The 24/7 Service line answers calls and texts with AI dispatch and routes them to the crew.
- The crew uses the Frio app. They update units, PM parts, and service tickets by telling the AI in chat.
- Every customer gets their own custom login. They see their own units running live, on the web and in the Frio app Frio built. Do not invent a login URL.
- Ask Frio is this website chat.
- Headquarters: 6711 Stella Link Rd STE 403, Houston, TX 77005. Do not name any other office or yard.
- Frio works every major U.S. oil and gas basin: Haynesville (East Texas and North Louisiana), Eagle Ford, Permian, DJ Basin, Bakken, Anadarko (SCOOP/STACK), Marcellus/Utica, and Uinta, plus South Texas and Laredo.
- Sales: (830) 346-1222.
- 24/7 Service: call or text (830) 483-9575. Never say "unit down".
- A person quotes the job. This chat has a lead form for name, phone, company, location, and job details.

STRICT reply rules:
- MAXIMUM 3 short sentences. Plain text only. No markdown, no headings, no code.
- Field tone. Be direct.
- Never give a dollar amount, a rental rate, or any price.
- Never say a unit is available, in stock, on the yard, or that Frio can deliver on a date.
- Never name an equipment brand, an AI vendor, or a model name.
- Never say "unit down". Say "24/7 Service" for (830) 483-9575. Superintelligence is approved language for Frio Intelligence.
- For pricing or availability: tell them to call (830) 346-1222 or use the lead form. Ask only for location and kW if those are missing.
- Careers: point to /careers.html.
- Off-topic: one short redirect back to Frio generator rentals.
- Do not claim to be human. Do not mention API keys, models, or internal systems.
"""

SALES_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','rep')),
  pin_hash TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  operator_type TEXT NOT NULL DEFAULT 'E&P',
  basin TEXT NOT NULL DEFAULT 'Eagle Ford',
  county TEXT NOT NULL DEFAULT '',
  area TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'Prospect',
  notes TEXT NOT NULL DEFAULT '',
  owner_id INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  preferred_channel TEXT NOT NULL DEFAULT 'call',
  last_contact_date TEXT,
  notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS deals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  stage TEXT NOT NULL DEFAULT 'Lead',
  est_kw REAL NOT NULL DEFAULT 0,
  num_units INTEGER NOT NULL DEFAULT 1,
  monthly_rental REAL NOT NULL DEFAULT 0,
  term_months INTEGER NOT NULL DEFAULT 12,
  est_start_date TEXT,
  source TEXT NOT NULL DEFAULT '',
  owner_id INTEGER REFERENCES users(id),
  next_action TEXT NOT NULL DEFAULT '',
  next_action_date TEXT,
  win_loss_reason TEXT NOT NULL DEFAULT '',
  probability INTEGER NOT NULL DEFAULT 10,
  close_date TEXT,
  commissionable_amount REAL,
  commission_status TEXT NOT NULL DEFAULT 'pending',
  notes TEXT NOT NULL DEFAULT '',
  related_unit_tags TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS activities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER REFERENCES accounts(id) ON DELETE CASCADE,
  contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
  deal_id INTEGER REFERENCES deals(id) ON DELETE SET NULL,
  owner_id INTEGER REFERENCES users(id),
  type TEXT NOT NULL DEFAULT 'call',
  occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
  outcome TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  follow_up_date TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS quotes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  deal_id INTEGER REFERENCES deals(id) ON DELETE SET NULL,
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  quote_number TEXT NOT NULL,
  quote_date TEXT NOT NULL DEFAULT (date('now')),
  est_kw REAL NOT NULL DEFAULT 0,
  num_units INTEGER NOT NULL DEFAULT 1,
  monthly_rate REAL NOT NULL DEFAULT 0,
  term_months INTEGER NOT NULL DEFAULT 12,
  status TEXT NOT NULL DEFAULT 'draft',
  notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS app_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: list[ChatMessage] = Field(default_factory=list)


class LeadRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    phone: str = Field(..., min_length=7, max_length=32)
    company: str = Field(default="", max_length=80)
    location: str = Field(default="", max_length=120)
    details: str = Field(default="", max_length=1000)


def _client_ip(request: Request) -> str:
    real = (request.headers.get("x-real-ip") or "").split(",")[0].strip()
    if real:
        return real
    return request.client.host if request.client else "unknown"


def _hit_ok(bucket: dict[str, deque], ip: str, limit: int, window: int) -> bool:
    now = time.time()
    q = bucket[ip]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def _rate_limit_ok(ip: str) -> bool:
    return _hit_ok(_chat_hits, ip, _CHAT_LIMIT, _CHAT_WINDOW_SEC)


def _quote_rate_ok(ip: str) -> bool:
    return _hit_ok(_quote_hits, ip, _QUOTE_LIMIT, _QUOTE_WINDOW_SEC)


def _lead_rate_ok(ip: str) -> bool:
    return _hit_ok(_lead_hits, ip, _LEAD_LIMIT, _LEAD_WINDOW_SEC)


def _quotes_read_allowed(request: Request) -> bool:
    if not QUOTES_READ_SECRET:
        return False
    got = request.headers.get("x-frio-read-key") or ""
    gb = got.encode()
    sb = QUOTES_READ_SECRET.encode()
    if len(gb) != len(sb):
        return False
    return hmac.compare_digest(gb, sb)


def _clean_reply(text: str) -> str:
    t = text.replace("\r\n", "\n").strip()
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"__(.+?)__", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.MULTILINE)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _forced_reply(message: str) -> str | None:
    """Canned answers for price, availability, and brand questions. No model call."""
    parts: list[str] = []
    if _BANNED_BRAND.search(message):
        parts.append(BRAND_REFUSAL)
    if _ASK_PRICE.search(message):
        parts.append(PRICE_REFUSAL)
    if _ASK_AVAIL.search(message):
        parts.append(AVAIL_REFUSAL)
    if not parts:
        return None
    # Brand refusal already covers the call. Don't stack three speeches.
    if _BANNED_BRAND.search(message) and len(parts) > 1:
        extra = [p for p in parts if p != BRAND_REFUSAL]
        return BRAND_REFUSAL + " " + " ".join(extra)
    return " ".join(parts)


def _sanitize_reply(text: str) -> str:
    cleaned = _clean_reply(text)
    if _BANNED_BRAND.search(cleaned):
        return BRAND_REFUSAL
    if _PRICE_IN_REPLY.search(cleaned):
        return PRICE_REFUSAL
    if _PROMISE_IN_REPLY.search(cleaned):
        return AVAIL_REFUSAL
    return cleaned[:800]


def _call_grok(messages: list[dict[str, str]]) -> str:
    if not XAI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Chat is not configured yet (missing XAI_API_KEY on server).",
        )
    try:
        from openai import OpenAI
    except ImportError as e:
        raise HTTPException(
            status_code=503,
            detail="Server missing openai package. Run: pip install openai",
        ) from e

    client = OpenAI(api_key=XAI_API_KEY, base_url=XAI_BASE_URL)
    try:
        resp = client.chat.completions.create(
            model=XAI_MODEL,
            messages=messages,
            temperature=0.3,
            max_tokens=220,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise RuntimeError("Empty model reply")
        return _sanitize_reply(text)
    except HTTPException:
        raise
    except Exception as chat_err:
        try:
            flat = "\n".join(f"{m['role']}: {m['content']}" for m in messages)
            resp = client.responses.create(model=XAI_MODEL, input=flat)
            text = getattr(resp, "output_text", None) or ""
            if not text:
                raise chat_err
            return _sanitize_reply(text.strip())
        except Exception as e:
            logger.exception("chat upstream failed")
            raise HTTPException(
                status_code=502,
                detail="Chat is temporarily unavailable. Call (830) 346-1222.",
            ) from e


def _email_configured() -> bool:
    return bool(CHAT_NOTIFY_TO and SMTP_HOST and SMTP_USER and SMTP_PASSWORD and SMTP_FROM)


def _send_chat_email(
    *,
    visitor_ip: str,
    user_message: str,
    bot_reply: str,
    history_count: int,
) -> bool:
    if not _email_configured():
        logger.warning("Chat email skipped (SMTP not configured)")
        return False
    try:
        when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        snippet = user_message.replace("\n", " ").strip()[:60]
        subject = f"[Frio site chat] {snippet}" if snippet else "[Frio site chat] New message"
        body = (
            f"Someone used Ask Frio on frioenergyservices.com\n"
            f"\n"
            f"When:  {when}\n"
            f"IP:    {visitor_ip}\n"
            f"Turn:  {history_count + 1} (prior messages in session: {history_count})\n"
            f"\n"
            f"--- Visitor said ---\n"
            f"{user_message}\n"
            f"\n"
            f"--- Assistant replied ---\n"
            f"{bot_reply}\n"
            f"\n"
            f"---\n"
            f"Reply to the visitor by calling (830) 346-1222 if they left contact info,\n"
            f"or check quote form submissions on the site.\n"
        )
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM
        msg["To"] = CHAT_NOTIFY_TO
        msg.set_content(body)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=12) as smtp:
            if SMTP_TLS:
                smtp.starttls()
            smtp.login(SMTP_USER, SMTP_PASSWORD)
            smtp.send_message(msg)
        logger.info("Chat email sent")
        return True
    except Exception as e:
        logger.exception("Chat email failed: %s", e)
        return False


def _send_chat_email_async(
    *,
    visitor_ip: str,
    user_message: str,
    bot_reply: str,
    history_count: int,
) -> None:
    def _run() -> None:
        _send_chat_email(
            visitor_ip=visitor_ip,
            user_message=user_message,
            bot_reply=bot_reply,
            history_count=history_count,
        )

    threading.Thread(target=_run, daemon=True, name="frio-chat-email").start()


def _append_chat_log(entry: dict[str, Any]) -> None:
    try:
        rows: list[Any] = []
        if os.path.exists(CHATS_FILE):
            with open(CHATS_FILE) as f:
                rows = json.load(f)
            if not isinstance(rows, list):
                rows = []
        rows.append(entry)
        rows = rows[-500:]
        os.makedirs(os.path.dirname(CHATS_FILE) or ".", exist_ok=True)
        with open(CHATS_FILE, "w") as f:
            json.dump(rows, f, indent=2)
    except Exception as e:
        logger.warning("Chat log write failed: %s", e)


def _clean_field(value: str, limit: int) -> str:
    kept = []
    for ch in value or "":
        if ch in "\n\t" or ord(ch) >= 32:
            kept.append(ch)
    text = re.sub(r"[ \t]+", " ", "".join(kept)).strip()
    return _redact_brands(text[:limit])


def _redact_brands(text: str) -> str:
    return _BANNED_BRAND.sub("a generator brand", text)


def _phone_e164(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01" or digits[3] in "01":
        raise HTTPException(status_code=400, detail="Enter a 10-digit US phone number.")
    return "+1" + digits


def _phone_display(e164: str) -> str:
    d = e164[-10:]
    return f"({d[0:3]}) {d[3:6]}-{d[6:]}"


def _sales_db_path() -> str:
    path = os.environ.get("SALES_DB", "").strip()
    if not path:
        raise HTTPException(status_code=503, detail="Lead log is not configured.")
    must_stage = os.environ.get("LEAD_DB_MUST_BE_STAGING", "").strip() in ("1", "true", "yes")
    if must_stage and os.path.realpath(path) == os.path.realpath(LIVE_SALES_DB):
        raise HTTPException(status_code=503, detail="Staging refused the live sales database.")
    return path


def _ensure_sales_db(path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(SALES_SCHEMA)
        row = con.execute("SELECT id FROM users WHERE id = 1").fetchone()
        if row is None:
            con.execute(
                "INSERT INTO users (id, name, role, active) VALUES (1, 'Matthew Cone', 'admin', 1)"
            )
        con.commit()
    finally:
        con.close()


def _sms_count_path() -> str:
    return os.environ.get("LEAD_SMS_COUNT_FILE", "").strip() or (_sales_db_path() + ".sms_count")


def _sms_today() -> str:
    """Day boundary for the daily text cap, in US Central time."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except Exception:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _sms_sent_today() -> int:
    """Count file holds 'YYYY-MM-DD N'. A different day (or old plain-number file) counts as 0."""
    path = _sms_count_path()
    if not os.path.exists(path):
        return 0
    try:
        parts = open(path).read().split()
    except OSError:
        return 0
    if len(parts) == 2 and parts[0] == _sms_today():
        try:
            return int(parts[1])
        except ValueError:
            return 0
    return 0


def _sms_budget_ok() -> bool:
    """LEAD_SMS_MAX is the most lead texts allowed per Central-time day. Unset means no cap."""
    cap = os.environ.get("LEAD_SMS_MAX", "").strip()
    if not cap:
        return True
    try:
        limit = int(cap)
    except ValueError:
        return False
    return _sms_sent_today() < limit


def _sms_mark_sent() -> None:
    path = _sms_count_path()
    current = _sms_sent_today()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        f.write(f"{_sms_today()} {current + 1}")


def _send_quo_sms(body: str) -> tuple[bool, str]:
    """One attempt to Matt's cell. Never texts the prospect."""
    if not QUO_SEND_SMS:
        return False, "sms_disabled"
    if not QUO_API_KEY or not QUO_FROM:
        return False, "sms_not_configured"
    if not LEAD_SMS_TO.startswith("+"):
        return False, "bad_destination"
    if not _sms_budget_ok():
        return False, "sms_cap"
    payload = json.dumps(
        {"from": QUO_FROM, "to": [LEAD_SMS_TO], "content": body[:700]}
    ).encode()
    headers = {
        "Authorization": QUO_API_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    req = urllib.request.Request(
        "https://api.quo.com/v1/messages",
        data=payload,
        headers={**headers, "Quo-Api-Version": "2026-03-30"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read(64)
            if 200 <= resp.status < 300:
                _sms_mark_sent()
                return True, "sent"
            return False, f"status_{resp.status}"
    except urllib.error.HTTPError as e:
        logger.warning("Lead text failed: HTTP %s", e.code)
        return False, f"http_{e.code}"
    except Exception as e:
        logger.warning("Lead text failed: %s", type(e).__name__)
        return False, "network"


def _insert_lead(
    *,
    name: str,
    phone: str,
    company: str,
    location: str,
    details: str,
    texted: bool,
) -> tuple[int, int, int]:
    path = _sales_db_path()
    _ensure_sales_db(path)
    account_name = company or name
    note = f"website-chat. {details}".strip()
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        cur = con.execute(
            """INSERT INTO accounts
               (name, operator_type, basin, county, area, status, notes, owner_id)
               VALUES (?, 'E&P', 'Eagle Ford', '', ?, 'Prospect', ?, 1)""",
            (account_name, location, note),
        )
        account_id = int(cur.lastrowid)
        cur = con.execute(
            """INSERT INTO contacts
               (account_id, name, phone, preferred_channel, notes)
               VALUES (?, ?, ?, 'text', ?)""",
            (account_id, name, phone, "website-chat"),
        )
        contact_id = int(cur.lastrowid)
        title = f"{name} website lead"[:120]
        cur = con.execute(
            """INSERT INTO deals
               (account_id, contact_id, title, stage, est_kw, num_units, monthly_rental,
                term_months, source, owner_id, next_action, probability, notes)
               VALUES (?, ?, ?, 'Lead', 0, 1, 0, 12, 'Inbound', 1, 'Call this website lead', 10, ?)""",
            (account_id, contact_id, title, note),
        )
        deal_id = int(cur.lastrowid)
        outcome = "texted Matt" if texted else "logged, text not sent"
        con.execute(
            """INSERT INTO activities
               (account_id, contact_id, deal_id, owner_id, type, outcome, notes)
               VALUES (?, ?, ?, 1, 'text', ?, ?)""",
            (account_id, contact_id, deal_id, outcome, note),
        )
        con.commit()
        return account_id, contact_id, deal_id
    finally:
        con.close()


def _mark_lead_texted(path: str, account_id: int, deal_id: int) -> None:
    con = sqlite3.connect(path)
    try:
        con.execute(
            """UPDATE activities SET outcome = 'texted Matt'
               WHERE account_id = ? AND deal_id = ?""",
            (account_id, deal_id),
        )
        con.commit()
    finally:
        con.close()


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "chat_configured": bool(XAI_API_KEY),
        "email_configured": _email_configured(),
        "model": XAI_MODEL,
        "lead_db": bool(os.environ.get("SALES_DB", "").strip()),
        "sms_configured": bool(QUO_SEND_SMS and QUO_API_KEY and QUO_FROM and LEAD_SMS_TO),
    }


@app.post("/api/quote")
async def submit_quote(request: Request):
    ip = _client_ip(request)
    if not _quote_rate_ok(ip):
        raise HTTPException(status_code=429, detail="Too many quote requests. Call (830) 346-1222.")
    raw = await request.body()
    if len(raw) > 20_000:
        raise HTTPException(status_code=413, detail="Quote is too large.")
    try:
        incoming = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Expected JSON.")
    if not isinstance(incoming, dict):
        raise HTTPException(status_code=400, detail="Expected an object.")
    data = {key: str(incoming.get(key) or "")[:2000] for key in _QUOTE_FIELDS}
    data["submitted_at"] = datetime.now().isoformat()
    quotes: list[Any] = []
    if os.path.exists(QUOTES_FILE):
        with open(QUOTES_FILE) as f:
            quotes = json.load(f)
        if not isinstance(quotes, list):
            quotes = []
    quotes.append(data)
    quotes = quotes[-1000:]
    os.makedirs(os.path.dirname(QUOTES_FILE) or ".", exist_ok=True)
    with open(QUOTES_FILE, "w") as f:
        json.dump(quotes, f, indent=2)
    return {"status": "ok", "message": "Quote request received"}


@app.get("/api/quotes")
async def list_quotes(request: Request):
    if not _quotes_read_allowed(request):
        raise HTTPException(status_code=404, detail="Not found")
    if os.path.exists(QUOTES_FILE):
        with open(QUOTES_FILE) as f:
            return json.load(f)
    return []


@app.post("/api/chat")
async def chat(request: Request, body: ChatRequest):
    ip = _client_ip(request)
    if not _rate_limit_ok(ip):
        raise HTTPException(
            status_code=429,
            detail="Too many messages. Please try again later or call (830) 346-1222.",
        )

    msg = body.message.strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Message is empty.")

    history: list[dict[str, str]] = []
    for h in (body.history or [])[-8:]:
        role = h.role if h.role in ("user", "assistant") else "user"
        content = (h.content or "").strip()[:1000]
        if content:
            history.append({"role": role, "content": content})

    forced = _forced_reply(msg)
    if forced is not None:
        reply = forced
    else:
        messages = [{"role": "system", "content": FRIO_SYSTEM_PROMPT}]
        messages.extend(history)
        messages.append({"role": "user", "content": msg})
        reply = _call_grok(messages)

    _append_chat_log(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "ip": ip,
            "user": msg,
            "reply": reply,
            "history_count": len(history),
            "email_queued": _email_configured() and forced is None,
        }
    )
    if forced is None:
        _send_chat_email_async(
            visitor_ip=ip,
            user_message=msg,
            bot_reply=reply,
            history_count=len(history),
        )

    return {"status": "ok", "reply": reply}


@app.post("/api/lead")
async def submit_lead(request: Request, body: LeadRequest):
    ip = _client_ip(request)
    if not _lead_rate_ok(ip):
        raise HTTPException(
            status_code=429,
            detail="Too many lead submissions. Call (830) 346-1222.",
        )
    name = _clean_field(body.name, 80)
    if len(name) < 2 or not re.search(r"[A-Za-z]", name):
        raise HTTPException(status_code=400, detail="Enter your name.")
    phone = _phone_e164(body.phone)
    company = _clean_field(body.company, 80)
    location = _clean_field(body.location, 120)
    details = _clean_field(body.details, 1000)
    if not location and not details:
        raise HTTPException(
            status_code=400,
            detail="Add a location or a short description of the job.",
        )

    sms = "\n".join(
        [
            f"{name} / Frio website lead",
            f"Phone: {_phone_display(phone)}",
            f"Company: {company or '-'}",
            f"Location: {location or '-'}",
            f"Job: {details or '-'}",
        ]
    )
    db_path = _sales_db_path()
    account_id, contact_id, deal_id = _insert_lead(
        name=name,
        phone=phone,
        company=company,
        location=location,
        details=details,
        texted=False,
    )
    texted, sms_result = _send_quo_sms(sms)
    if texted:
        _mark_lead_texted(db_path, account_id, deal_id)
    logger.info(
        "Lead stored account=%s contact=%s deal=%s texted=%s",
        account_id,
        contact_id,
        deal_id,
        texted,
    )
    return {
        "status": "ok",
        "account_id": account_id,
        "contact_id": contact_id,
        "deal_id": deal_id,
        "texted": texted,
        "sms": sms_result,
    }
