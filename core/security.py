"""
core/security.py — Bella Credential Encryption & Decryption

Uses Fernet symmetric encryption (AES-128-CBC + HMAC-SHA256).
Master key lives in bella.key (never in .env, never in git).
Credentials are decrypted only at the moment of use.
"""

import os
import logging
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# ── Key file is always in the project root ────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = PROJECT_ROOT / "bella.key"
ENV_FILE = PROJECT_ROOT / ".env"


# ── Key management ─────────────────────────────────────────────────────────────

def generate_key() -> None:
    """
    Generate a new Fernet master key and write it to bella.key.
    Run once during initial setup — overwrites any existing key.
    After running this, all previously encrypted values become unreadable.
    """
    if KEY_FILE.exists():
        logger.warning("bella.key already exists — overwriting. All previously encrypted credentials are now invalid.")
    key = Fernet.generate_key()
    KEY_FILE.write_bytes(key)
    logger.info(f"Master key written to: {KEY_FILE}")
    print(f"[security] Master key saved to {KEY_FILE}")


def load_key() -> Fernet:
    """
    Load the Fernet cipher from bella.key.
    Raises FileNotFoundError if bella.key does not exist.
    """
    if not KEY_FILE.exists():
        raise FileNotFoundError(
            f"bella.key not found at {KEY_FILE}. "
            "Run: python scripts/encrypt_credentials.py to set up credentials."
        )
    raw_key = KEY_FILE.read_bytes().strip()
    return Fernet(raw_key)


# ── Encrypt / Decrypt ──────────────────────────────────────────────────────────

def encrypt_value(plaintext: str) -> str:
    """Encrypt a plaintext string. Returns the encrypted token as a string."""
    f = load_key()
    token = f.encrypt(plaintext.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_value(token: str) -> str:
    """
    Decrypt a Fernet token string. Returns the plaintext.
    Raises InvalidToken if the key is wrong or data is tampered.
    """
    f = load_key()
    try:
        plaintext = f.decrypt(token.encode("utf-8")).decode("utf-8")
        return plaintext
    except InvalidToken:
        raise InvalidToken(
            "Failed to decrypt credential. "
            "Check that bella.key matches the key used to encrypt it."
        )


# ── Credential retrieval ───────────────────────────────────────────────────────

def get_credential(env_key: str) -> str:
    """
    Retrieve and decrypt a single credential from .env on demand.

    Usage:
        password = get_credential("GOOGLE_ACC1_PASSWORD")
        # use password ...
        del password  # caller should clear from memory after use

    Args:
        env_key: The environment variable name (e.g. "GOOGLE_ACC1_PASSWORD")

    Returns:
        Decrypted plaintext string.

    Raises:
        KeyError: If env_key is not found in .env
        FileNotFoundError: If bella.key does not exist
        InvalidToken: If decryption fails
    """
    load_dotenv(dotenv_path=ENV_FILE)
    raw = os.getenv(env_key)
    if raw is None:
        raise KeyError(f"Environment variable '{env_key}' not found in {ENV_FILE}")

    decrypted = decrypt_value(raw.strip())
    logger.debug(f"Credential '{env_key}' decrypted successfully (value not logged).")
    return decrypted


def set_credential(env_key: str, plaintext: str) -> None:
    """
    Encrypt a plaintext value and append/update it in .env.
    Creates .env if it does not exist.

    Args:
        env_key: The environment variable name
        plaintext: The plaintext value to encrypt and store
    """
    encrypted = encrypt_value(plaintext)

    # Read existing lines
    lines: list[str] = []
    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    # Replace or append
    found = False
    for i, line in enumerate(lines):
        if line.startswith(f"{env_key}="):
            lines[i] = f"{env_key}={encrypted}"
            found = True
            break
    if not found:
        lines.append(f"{env_key}={encrypted}")

    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info(f"Credential '{env_key}' encrypted and stored in {ENV_FILE}")


# ── Convenience helpers ────────────────────────────────────────────────────────

def credentials_exist() -> bool:
    """Return True if bella.key and .env both exist."""
    return KEY_FILE.exists() and ENV_FILE.exists()


def list_stored_keys() -> list[str]:
    """Return all environment variable names currently stored in .env."""
    if not ENV_FILE.exists():
        return []
    load_dotenv(dotenv_path=ENV_FILE)
    keys = []
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            keys.append(line.split("=", 1)[0])
    return keys
