"""
One-time setup: authenticate Google accounts for Bella.
Run this interactively — it gives you a URL, you sign in, paste the code back.
Generates token files for each account.
"""
import os
import sys
import json
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/calendar.events",
]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDS_FILE = os.path.join(BASE_DIR, "credentials.json")

def authenticate(account_name, token_filename):
    token_path = os.path.join(BASE_DIR, token_filename)
    
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        if creds and creds.valid:
            print(f"  [✓] {account_name} already authenticated!")
            return
        if creds and creds.expired and creds.refresh_token:
            print(f"  [~] {account_name} token expired, refreshing...")
            creds.refresh(Request())
            with open(token_path, "w") as f:
                f.write(creds.to_json())
            print(f"  [✓] {account_name} refreshed!")
            return

    print(f"\n{'='*50}")
    print(f"  Authenticating: {account_name}")
    print(f"{'='*50}")
    
    flow = InstalledAppFlow.from_client_secrets_file(CREDS_FILE, SCOPES)
    
    # Headless: print URL, user pastes code
    flow.redirect_uri = "urn:ietf:wg:oauth:2.0:oob"
    auth_url, _ = flow.authorization_url(prompt="consent")
    
    print(f"\n  Open this URL in your browser:\n")
    print(f"  {auth_url}\n")
    print(f"  Sign in with: {account_name}")
    code = input("\n  Paste the authorization code here: ").strip()
    
    flow.fetch_token(code=code)
    creds = flow.credentials
    
    with open(token_path, "w") as f:
        f.write(creds.to_json())
    
    print(f"  [✓] {account_name} authenticated! Token saved to {token_filename}")

if __name__ == "__main__":
    if not os.path.exists(CREDS_FILE):
        print(f"  [✗] credentials.json not found at {CREDS_FILE}")
        sys.exit(1)
    
    print("\n  Bella — Google Account Setup\n")
    
    authenticate("your-email@example.com", "token_personal.json")
    authenticate("your-university-email@example.com", "token_thapar.json")
    
    print(f"\n  All done! Both accounts are ready.")
    print(f"  Token files saved in {BASE_DIR}")
