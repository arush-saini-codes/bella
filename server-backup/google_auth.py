"""
Google Auth Helper — shared by Gmail and Calendar routers.
=========================================================
Loads stored OAuth tokens and returns authenticated service objects.
Two accounts: 'personal' (your-email@example.com) and 'thapar' (your-university-email@example.com).

Tokens were generated once via setup_google_auth.py. This helper just loads
them, auto-refreshes when expired, and builds the API service objects.
Never raises on refresh — returns None so callers can degrade gracefully.
"""
import os
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/calendar.events",
]

ACCOUNTS = {
    "personal": {
        "token": "token_personal.json",
        "email": "your-email@example.com",
    },
    "thapar": {
        "token": "token_thapar.json",
        "email": "your-university-email@example.com",
    },
}


def _load_credentials(account: str):
    if account not in ACCOUNTS:
        return None

    token_path = os.path.join(BASE_DIR, ACCOUNTS[account]["token"])
    if not os.path.exists(token_path):
        return None

    try:
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
    except Exception:
        return None

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            with open(token_path, "w") as f:
                f.write(creds.to_json())
            return creds
        except Exception:
            return None

    return None


def get_gmail_service(account: str = "personal"):
    creds = _load_credentials(account)
    if not creds:
        return None
    try:
        return build("gmail", "v1", credentials=creds, cache_discovery=False)
    except Exception:
        return None


def get_calendar_service(account: str = "personal"):
    creds = _load_credentials(account)
    if not creds:
        return None
    try:
        return build("calendar", "v3", credentials=creds, cache_discovery=False)
    except Exception:
        return None


def account_email(account: str) -> str:
    return ACCOUNTS.get(account, {}).get("email", "unknown")


def list_accounts() -> list:
    out = []
    for key, info in ACCOUNTS.items():
        token_path = os.path.join(BASE_DIR, info["token"])
        out.append({
            "account": key,
            "email": info["email"],
            "authenticated": os.path.exists(token_path),
        })
    return out
