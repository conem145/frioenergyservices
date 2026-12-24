"""Start the lead-chat API on 127.0.0.1:8011.

Loads the live env files, then points logs and the sales DB at
/opt/frio-lead-staging. Does not print secrets. Does not touch port 8001.
"""
from __future__ import annotations

import os
import sys

STAGING = "/opt/frio-lead-staging"
UVICORN = "/opt/frio-api/venv/bin/uvicorn"


def load(path: str) -> None:
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ[key] = value


def main() -> None:
    chat_override = os.environ.get("CHAT_RATE_LIMIT_OVERRIDE", "").strip()
    lead_override = os.environ.get("LEAD_RATE_LIMIT_OVERRIDE", "").strip()
    load("/opt/frio-api/frio-api.env")
    load("/opt/frio-dispatch/dispatch.env")
    for key in ("CHAT_NOTIFY_TO", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"):
        os.environ.pop(key, None)
    os.environ["SALES_DB"] = STAGING + "/fes_sales_staging.db"
    os.environ["LEAD_DB_MUST_BE_STAGING"] = "1"
    os.environ["LEAD_SMS_MAX"] = os.environ.get("LEAD_SMS_MAX", "1")
    os.environ["LEAD_SMS_TO"] = "+17132036112"
    os.environ["LEAD_SMS_COUNT_FILE"] = STAGING + "/sms_sent.count"
    os.environ["QUOTES_FILE"] = STAGING + "/quotes.json"
    os.environ["CHATS_FILE"] = STAGING + "/chats.json"
    if chat_override:
        os.environ["CHAT_RATE_LIMIT"] = chat_override
    if lead_override:
        os.environ["LEAD_RATE_LIMIT"] = lead_override
    os.chdir(STAGING)
    os.execv(UVICORN, [UVICORN, "quote_api:app", "--host", "127.0.0.1", "--port", "8011"])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"staging start failed: {type(exc).__name__}", file=sys.stderr)
        raise
