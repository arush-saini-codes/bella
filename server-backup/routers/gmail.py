"""
Gmail Router — read, parse, categorize, and store emails.
Phase A-2: reading + categorization only. Sending comes in A-7.
"""
import base64
import json
import re
from datetime import datetime
from email.utils import parsedate_to_datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel
from typing import Optional

from database import get_db, log_event
from google_auth import get_gmail_service, account_email, list_accounts
from bella_brain import BellaBrain

router = APIRouter(prefix="/email", tags=["email"])

_brain = BellaBrain()

VALID_CATEGORIES = {"important", "needs_reply", "informational", "promotional", "spam"}


def _ensure_table():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS email_tracking (
                id INTEGER PRIMARY KEY,
                account TEXT,
                gmail_id TEXT UNIQUE,
                thread_id TEXT,
                from_address TEXT,
                from_name TEXT,
                to_address TEXT,
                subject TEXT,
                snippet TEXT,
                body TEXT,
                category TEXT,
                is_outgoing INTEGER DEFAULT 0,
                is_unread INTEGER DEFAULT 1,
                needs_reply INTEGER DEFAULT 0,
                replied INTEGER DEFAULT 0,
                received_at TEXT,
                created_at TEXT,
                processed_at TEXT
            )
        """)
        db.commit()


_ensure_table()


def _header(headers: list, name: str) -> str:
    name = name.lower()
    for h in headers:
        if h.get("name", "").lower() == name:
            return h.get("value", "")
    return ""


def _split_from(raw_from: str):
    match = re.match(r'^\s*"?([^"<]*)"?\s*<([^>]+)>\s*$', raw_from)
    if match:
        return match.group(1).strip(), match.group(2).strip().lower()
    return "", raw_from.strip().lower()


def _decode_body(payload: dict) -> str:
    def walk(part):
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        data = body.get("data")
        if mime == "text/plain" and data:
            return _b64(data)
        if mime == "text/html" and data:
            return _strip_html(_b64(data))
        for sub in part.get("parts", []) or []:
            text = walk(sub)
            if text:
                return text
        return ""
    return walk(payload).strip()


def _b64(data: str) -> str:
    try:
        return base64.urlsafe_b64decode(data.encode("utf-8")).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _strip_html(html: str) -> str:
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"</p>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"<[^>]+>", "", html)
    html = re.sub(r"\n\s*\n\s*\n+", "\n\n", html)
    return html.strip()


def _parse_received(internal_date: str, date_header: str) -> str:
    if internal_date:
        try:
            ts = int(internal_date) / 1000.0
            return datetime.fromtimestamp(ts).isoformat()
        except Exception:
            pass
    if date_header:
        try:
            return parsedate_to_datetime(date_header).isoformat()
        except Exception:
            pass
    return datetime.now().isoformat()


def _categorize(subject: str, from_name: str, from_addr: str, snippet: str) -> dict:
    """
    Ask the brain to categorize one email: category, needs_reply, a one-line
    purpose summary, and a follow_up recommendation. Falls back to safe
    defaults if the LLM call fails — never raises.
    """
    prompt = f"""Analyze this email and extract structured info about it.

From: {from_name} <{from_addr}>
Subject: {subject}
Preview: {snippet}

Respond with ONLY a JSON object, no other text:
{{"category": "...", "needs_reply": true/false, "purpose": "...", "follow_up": "..."}}

Categories:
- "important": personal, work, academic, or time-sensitive — matters to Arush
- "needs_reply": a real person is waiting on a response from Arush specifically
- "informational": receipts, confirmations, notifications he should see but needn't act on
- "promotional": marketing, newsletters, sales, offers
- "spam": junk, phishing, irrelevant

Rules for needs_reply:
- true ONLY if a human expects Arush to write back. Newsletters and automated mail are never needs_reply.
- If it needs a reply, category should usually be "needs_reply".

purpose: ONE short sentence (under 12 words) describing what this email is actually about.
Examples: "Professor asking about internship availability", "Receipt for Amazon order", "Club recruitment announcement".

follow_up: ONE short sentence telling Arush what to do, or that nothing is needed.
Examples: "No action needed", "Reply confirming your availability", "Urgent — respond by Friday", "Consider applying if interested".
If category is promotional or spam, follow_up should always be "No action needed".
"""
    try:
        result = _brain.ask(prompt, include_history=False, skip_search=True)
        if result["error"] or not result["response"]:
            return {"category": "informational", "needs_reply": False, "purpose": "", "follow_up": "No action needed"}

        text = result["response"].strip()
        text = re.sub(r"^```json\s*", "", text)
        text = re.sub(r"^```\s*", "", text)
        text = re.sub(r"```\s*$", "", text)
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return {"category": "informational", "needs_reply": False, "purpose": "", "follow_up": "No action needed"}

        parsed = json.loads(match.group(0))
        category = str(parsed.get("category", "informational")).lower().strip()
        if category not in VALID_CATEGORIES:
            category = "informational"
        needs_reply = bool(parsed.get("needs_reply", False))
        purpose = str(parsed.get("purpose", "")).strip()[:200]
        follow_up = str(parsed.get("follow_up", "No action needed")).strip()[:200]
        return {"category": category, "needs_reply": needs_reply, "purpose": purpose, "follow_up": follow_up}
    except Exception:
        return {"category": "informational", "needs_reply": False, "purpose": "", "follow_up": "No action needed"}


class SyncRequest(BaseModel):
    account: Optional[str] = "personal"
    max_results: Optional[int] = 15


@router.post("/sync")
def sync_emails(req: SyncRequest):
    service = get_gmail_service(req.account)
    if not service:
        return {"error": f"Could not connect to Gmail for account '{req.account}'", "synced": 0}
    try:
        listing = service.users().messages().list(
            userId="me", maxResults=req.max_results, q="in:inbox"
        ).execute()
    except Exception as e:
        log_event("error", "email", f"Gmail list failed: {e}")
        return {"error": f"Gmail list failed: {e}", "synced": 0}

    message_ids = [m["id"] for m in listing.get("messages", [])]
    if not message_ids:
        return {"synced": 0, "new_emails": [], "account": req.account}

    new_emails = []
    with get_db() as db:
        existing_ids = {
            r["gmail_id"] for r in db.execute(
                "SELECT gmail_id FROM email_tracking WHERE account = ?", (req.account,)
            ).fetchall()
        }
    to_fetch = [mid for mid in message_ids if mid not in existing_ids]

    for mid in to_fetch:
        try:
            msg = service.users().messages().get(userId="me", id=mid, format="full").execute()
        except Exception as e:
            log_event("error", "email", f"Gmail get failed for {mid}: {e}")
            continue

        payload = msg.get("payload", {})
        headers = payload.get("headers", [])
        label_ids = msg.get("labelIds", [])
        raw_from = _header(headers, "From")
        from_name, from_addr = _split_from(raw_from)
        to_addr = _header(headers, "To")
        subject = _header(headers, "Subject") or "(no subject)"
        date_header = _header(headers, "Date")
        snippet = msg.get("snippet", "")
        body = _decode_body(payload)
        received_at = _parse_received(msg.get("internalDate", ""), date_header)
        is_unread = 1 if "UNREAD" in label_ids else 0
        thread_id = msg.get("threadId", "")

        cat = _categorize(subject, from_name, from_addr, snippet)
        now = datetime.now().isoformat()
        with get_db() as db:
            db.execute("""
                INSERT OR IGNORE INTO email_tracking
                (account, gmail_id, thread_id, from_address, from_name, to_address,
                 subject, snippet, body, category, is_outgoing, is_unread, needs_reply,
                 replied, received_at, created_at, processed_at, purpose, follow_up)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 0, ?, ?, ?, ?, ?)
            """, (
                req.account, mid, thread_id, from_addr, from_name, to_addr,
                subject, snippet, body, cat["category"], is_unread,
                1 if cat["needs_reply"] else 0, received_at, now, now,
                cat.get("purpose", ""), cat.get("follow_up", "No action needed")
            ))
            db.commit()

        new_emails.append({
            "gmail_id": mid,
            "from": from_name or from_addr,
            "subject": subject,
            "category": cat["category"],
            "needs_reply": cat["needs_reply"],
            "purpose": cat.get("purpose", ""),
            "follow_up": cat.get("follow_up", "No action needed"),
        })

    log_event("info", "email", f"Synced {len(new_emails)} new emails for {req.account}")
    return {
        "synced": len(new_emails),
        "new_emails": new_emails,
        "account": req.account,
        "email_address": account_email(req.account),
    }


@router.get("/list")
def list_emails(
    account: Optional[str] = None,
    category: Optional[str] = None,
    needs_reply: Optional[bool] = None,
    limit: int = Query(default=50, le=200),
):
    query = "SELECT id, account, gmail_id, thread_id, from_address, from_name, to_address, subject, snippet, category, is_unread, needs_reply, replied, received_at, purpose, follow_up FROM email_tracking WHERE 1=1"
    params = []
    if account:
        query += " AND account = ?"
        params.append(account)
    if category:
        query += " AND category = ?"
        params.append(category)
    if needs_reply is not None:
        query += " AND needs_reply = ?"
        params.append(1 if needs_reply else 0)
    query += " ORDER BY received_at DESC LIMIT ?"
    params.append(limit)
    with get_db() as db:
        rows = db.execute(query, params).fetchall()
        return {"emails": [dict(r) for r in rows], "count": len(rows)}


@router.get("/digest")
def email_digest(account: Optional[str] = None):
    query = "SELECT from_name, from_address, subject, category, needs_reply FROM email_tracking WHERE is_unread = 1"
    params = []
    if account:
        query += " AND account = ?"
        params.append(account)
    query += " ORDER BY received_at DESC LIMIT 30"
    with get_db() as db:
        rows = [dict(r) for r in db.execute(query, params).fetchall()]
    if not rows:
        return {"digest": "No unread emails right now.", "total": 0, "needs_reply": 0}
    needs_reply = [r for r in rows if r["needs_reply"]]
    lines = []
    for r in rows:
        sender = r["from_name"] or r["from_address"]
        flag = " [NEEDS REPLY]" if r["needs_reply"] else ""
        lines.append(f"- From {sender}: {r['subject']} ({r['category']}){flag}")
    email_list = "\n".join(lines)
    prompt = f"""Here are Arush's unread emails. Give him a short, friendly spoken summary
of what's worth his attention. Mention the ones that need replies first.
Keep it to 2-4 sentences, conversational, no bullet points.

{email_list}
"""
    result = _brain.ask(prompt, include_history=False)
    digest = result["response"] if not result["error"] else "Couldn't summarize right now."
    return {"digest": digest, "total": len(rows), "needs_reply": len(needs_reply)}


@router.get("/accounts")
def email_accounts():
    return {"accounts": list_accounts()}


@router.get("/{email_id}")
def get_email(email_id: int):
    with get_db() as db:
        row = db.execute("SELECT * FROM email_tracking WHERE id = ?", (email_id,)).fetchone()
        if not row:
            return {"error": "Email not found"}
        return dict(row)
