"""
scripts/encrypt_credentials.py — Bella One-Time Credential Setup

Run this script ONCE to:
1. Generate a Fernet master key (bella.key)
2. Encrypt your Google account credentials
3. Write encrypted values to .env

Usage:
    python scripts/encrypt_credentials.py

After running, bella.key and .env will be created in D:\\Bella\\.
Keep bella.key safe. Without it, credentials cannot be decrypted.
NEVER commit bella.key or .env to Git.
"""

import sys
from pathlib import Path

# ── Add project root to path so we can import core.security ───────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.security import (
    generate_key,
    set_credential,
    list_stored_keys,
    KEY_FILE,
    ENV_FILE,
)


def main():
    print("\n" + "=" * 60)
    print("  BELLA — Credential Encryption Setup")
    print("=" * 60)

    # ── Step 1: Key generation ─────────────────────────────────────────────────
    if KEY_FILE.exists():
        print(f"\n[!] bella.key already exists at: {KEY_FILE}")
        choice = input("    Regenerate key? This will INVALIDATE all stored credentials. (y/N): ").strip().lower()
        if choice == "y":
            generate_key()
            print("    New key generated.")
        else:
            print("    Using existing key.")
    else:
        print(f"\n[+] Generating new master key → {KEY_FILE}")
        generate_key()
        print("    Key generated successfully.")

    # ── Step 2: Enter credentials ──────────────────────────────────────────────
    print("\n" + "-" * 60)
    print("  Enter your Google account credentials.")
    print("  Leave blank and press Enter to skip an account.")
    print("-" * 60)

    accounts = []
    for i in range(1, 4):   # support up to 3 Google accounts
        print(f"\n  Google Account #{i}:")
        email = input(f"    Email (or press Enter to skip): ").strip()
        if not email:
            break
        import getpass
        password = getpass.getpass(f"    Password: ").strip()
        if password:
            accounts.append((i, email, password))

    if not accounts:
        print("\n[!] No credentials entered. You can run this script again later.")
    else:
        print(f"\n[+] Encrypting and storing {len(accounts)} account(s)...")
        for i, email, password in accounts:
            set_credential(f"GOOGLE_ACC{i}_EMAIL",    email)
            set_credential(f"GOOGLE_ACC{i}_PASSWORD", password)
            print(f"    Account #{i} stored: {email}")
        print(f"\n[+] Credentials written to: {ENV_FILE}")

    # ── Step 3: Add any extra credentials ─────────────────────────────────────
    print("\n" + "-" * 60)
    print("  Add custom credentials? (e.g. API keys, other passwords)")
    while True:
        key_name = input("  Enter variable name (or press Enter to finish): ").strip().upper()
        if not key_name:
            break
        import getpass
        value = getpass.getpass(f"  Value for {key_name}: ").strip()
        if value:
            set_credential(key_name, value)
            print(f"  [+] {key_name} stored.")

    # ── Summary ────────────────────────────────────────────────────────────────
    stored = list_stored_keys()
    print("\n" + "=" * 60)
    print("  Setup Complete!")
    print("=" * 60)
    print(f"  Key file : {KEY_FILE}")
    print(f"  Env file : {ENV_FILE}")
    print(f"  Stored   : {', '.join(stored) if stored else 'none'}")
    print("\n  IMPORTANT:")
    print("  - Add bella.key and .env to .gitignore (already done if you used git init)")
    print("  - Keep bella.key backed up somewhere safe")
    print("  - Run Bella: python bella.py")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
