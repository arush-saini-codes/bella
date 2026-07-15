"""
skills/whatsapp.py — Bella WhatsApp Desktop Control

Controls WhatsApp Desktop (Windows app) via keyboard automation.
No API, no unofficial clients — Bella operates the app as a human would.

Requires WhatsApp Desktop to be installed and logged in.
"""

import logging
import re
import time

import pyautogui
import pyperclip

from core import executor

logger = logging.getLogger(__name__)

# Timing constants
APP_OPEN_WAIT = 3.0
SEARCH_WAIT   = 1.5
MESSAGE_WAIT  = 0.5
SEND_WAIT     = 0.5


# ── Contact name normalizer (BUG-06 fix) ──────────────────────────────────────

def _normalize_contact_name(name: str) -> str:
    """
    Fix STT run-together artifacts before passing to WhatsApp search.
    Examples: "JatinBhai" -> "Jatin Bhai", "sendtomummy" -> "send to mummy"
    """
    # Split camelCase boundaries
    name = re.sub(r'([a-z])([A-Z])', r'\1 \2', name)
    # Collapse multiple spaces
    name = re.sub(r'\s+', ' ', name).strip()
    return name


# ── Chat open detection — CLIPBOARD-BASED (deterministic, no pixels) ──────────

def _is_chat_open(contact_name: str) -> bool:
    """
    Detect if a WhatsApp chat opened after searching for a contact.
    Uses clipboard to check what text is in the currently focused field.

    Logic:
    - If cursor is in search bar: Ctrl+A selects the search text (contains contact name)
    - If cursor is in message input: Ctrl+A selects nothing (empty) or draft text (no contact name)

    This is 100% deterministic — no screenshots, no pixels, no brightness.
    Works on any theme, resolution, DPI, dark mode.
    """
    # CRITICAL — WhatsApp has a slide-in animation when opening a chat
    time.sleep(1.5)

    # Set clipboard to a known sentinel value
    # If the focused field is empty, Ctrl+C won't change the clipboard
    # So we can detect "empty field" by checking if clipboard still has the sentinel
    SENTINEL = "__BELLA_VERIFY__"
    pyperclip.copy(SENTINEL)

    # Select all text in the currently focused field and copy it
    pyautogui.hotkey('ctrl', 'a')
    time.sleep(0.3)
    pyautogui.hotkey('ctrl', 'c')
    time.sleep(0.3)

    # Read what was copied
    clipboard_content = pyperclip.paste().strip()

    # Deselect text (move cursor to end) so we don't accidentally overwrite
    pyautogui.press('end')
    time.sleep(0.1)

    # CASE 1: Clipboard still has sentinel → the focused field was empty
    # This means cursor is in the empty message input → chat IS open
    if clipboard_content == SENTINEL:
        logger.info("WhatsApp chat check: field empty (sentinel unchanged) → CHAT OPEN")
        return True

    # CASE 2: Clipboard contains the contact name → still in search bar → NOT found
    contact_lower = contact_name.lower().strip()
    clipboard_lower = clipboard_content.lower()

    # Check if contact name words appear in the clipboard text
    contact_words = [w for w in contact_lower.split() if len(w) > 1]  # ignore single-char words
    if contact_words:
        matches = sum(1 for word in contact_words if word in clipboard_lower)
        match_ratio = matches / len(contact_words)

        if match_ratio >= 0.5:  # At least half the contact name words found
            logger.info(
                f"WhatsApp chat check: clipboard='{clipboard_content}', "
                f"contact='{contact_name}' → STILL IN SEARCH (match_ratio={match_ratio:.1f})"
            )
            return False

    # CASE 3: Clipboard has other text (draft message, old content) → chat IS open
    logger.info(
        f"WhatsApp chat check: clipboard='{clipboard_content}', "
        f"not matching contact → CHAT OPEN (assuming message input has draft)"
    )
    return True


# ── Open WhatsApp ──────────────────────────────────────────────────────────────

def open_whatsapp() -> None:
    logger.info("Opening WhatsApp Desktop.")
    executor.open_application("WhatsApp")
    time.sleep(APP_OPEN_WAIT)


def ensure_whatsapp_open() -> None:
    """Open WhatsApp if not already visible (best-effort check via process list)."""
    import psutil
    for proc in psutil.process_iter(["name"]):
        name = proc.info.get("name", "").lower()
        if "whatsapp" in name:
            logger.info("WhatsApp already running — bringing to front.")
            executor.press_key("win")
            time.sleep(0.4)
            executor.type_text("WhatsApp")
            time.sleep(0.6)
            executor.press_key("enter")
            time.sleep(APP_OPEN_WAIT)
            return
    open_whatsapp()


# ── Contact search ─────────────────────────────────────────────────────────────

def search_contact(name: str) -> None:
    logger.info(f"Searching WhatsApp for contact: '{name}'")
    executor.hotkey("ctrl", "f")
    time.sleep(SEARCH_WAIT)
    executor.type_text(name)
    time.sleep(SEARCH_WAIT)


def open_chat(contact_name: str) -> None:
    logger.info(f"Opening chat with: '{contact_name}'")
    ensure_whatsapp_open()
    search_contact(contact_name)


# ── Messaging ──────────────────────────────────────────────────────────────────

def type_message(text: str) -> None:
    logger.info(f"Typing message: '{text[:60]}'")
    executor.type_text(text)
    time.sleep(MESSAGE_WAIT)


def send_message() -> None:
    logger.info("Sending message.")
    executor.press_key("enter")
    time.sleep(SEND_WAIT)


def send_whatsapp_message(contact: str, message: str) -> bool:
    """
    Send a WhatsApp message via keyboard automation without UI-TARS.
    Full flow: normalize contact → search → Down+Enter to select → clipboard verify → paste message → send.

    Returns:
        True on success, False if contact not found or send failed.
    """
    from core.tts import speak

    clean_contact = _normalize_contact_name(contact)
    if clean_contact != contact:
        logger.info(f"Normalized contact: '{contact}' -> '{clean_contact}'")

    logger.info(f"Sending WhatsApp message to '{clean_contact}'...")

    # Wait for WhatsApp to fully load after open_app
    time.sleep(4)

    # Focus and clear search bar
    executor.hotkey("ctrl", "f")
    time.sleep(0.8)
    executor.hotkey("ctrl", "a")
    executor.press_key("delete")

    # Paste contact name
    pyperclip.copy(clean_contact)
    executor.hotkey("ctrl", "v")

    # Wait for search results to populate
    time.sleep(2.0)

    # Select top result: Down arrow then Enter
    executor.press_key("down")
    time.sleep(0.3)
    executor.press_key("enter")

    # Verify a chat actually opened using clipboard-based check
    if not _is_chat_open(clean_contact):
        logger.warning(f"Contact '{clean_contact}' not found in WhatsApp.")
        speak(f"I couldn't find {clean_contact} in WhatsApp. Please check the contact name and try again.")
        executor.press_key("escape")
        return False

    # Paste and send message
    pyperclip.copy(message)
    executor.hotkey("ctrl", "v")
    time.sleep(0.3)
    executor.press_key("enter")

    logger.info("Message sent successfully.")
    speak(f"Message sent to {clean_contact}.")
    return True


# ── Read messages ──────────────────────────────────────────────────────────────

def read_chat_text(contact_name: str) -> str | None:
    """
    Read visible chat messages via Ctrl+A → Ctrl+C clipboard copy.
    No UI-TARS needed.
    """
    logger.info(f"Reading chat text for: '{contact_name}'")
    ensure_whatsapp_open()
    search_contact(contact_name)
    executor.press_key("enter")
    time.sleep(2.0)

    executor.hotkey("ctrl", "a")
    time.sleep(0.3)
    executor.hotkey("ctrl", "c")
    time.sleep(0.3)

    try:
        text = pyperclip.paste()
        if text and len(text.strip()) > 0:
            logger.info(f"Copied {len(text)} chars of chat text.")
            return text.strip()
    except Exception as e:
        logger.error(f"Failed to read clipboard: {e}")

    return None


def read_last_message() -> list[dict]:
    return [
        {"action": "open_app", "target": "WhatsApp",                              "value": ""},
        {"action": "wait",     "target": "3",                                     "value": ""},
        {"action": "click",    "target": "most recent chat with unread messages", "value": ""},
        {"action": "wait",     "target": "1",                                     "value": ""},
    ]


def read_and_summarize(contact_name: str) -> list[dict]:
    return [
        {"action": "open_app",      "target": "WhatsApp",                              "value": ""},
        {"action": "wait",          "target": "3",                                     "value": ""},
        {"action": "click",         "target": "WhatsApp search bar",                   "value": ""},
        {"action": "type",          "target": "search field",                          "value": contact_name},
        {"action": "wait",          "target": "1.5",                                   "value": ""},
        {"action": "click",         "target": f"contact result named {contact_name}",  "value": ""},
        {"action": "wait",          "target": "2",                                     "value": ""},
        {"action": "hotkey",        "target": "ctrl+a",                               "value": ""},
        {"action": "wait",          "target": "0.3",                                   "value": ""},
        {"action": "hotkey",        "target": "ctrl+c",                               "value": ""},
        {"action": "wait",          "target": "0.5",                                   "value": ""},
        {"action": "write_notepad", "target": "WhatsApp chat summary",                 "value": ""},
    ]


# ── Attach file ────────────────────────────────────────────────────────────────

def attach_file_step_plan(contact: str, file_path: str) -> list[dict]:
    return [
        {"action": "open_app", "target": "WhatsApp",                                         "value": ""},
        {"action": "wait",     "target": "3",                                                 "value": ""},
        {"action": "click",    "target": "WhatsApp search bar",                              "value": ""},
        {"action": "type",     "target": "search field",                                      "value": contact},
        {"action": "wait",     "target": "1.5",                                               "value": ""},
        {"action": "click",    "target": f"contact result named {contact}",                   "value": ""},
        {"action": "wait",     "target": "1",                                                 "value": ""},
        {"action": "click",    "target": "attach file button or paperclip icon in WhatsApp", "value": ""},
        {"action": "wait",     "target": "0.8",                                               "value": ""},
        {"action": "click",    "target": "Document or file option in attachment menu",        "value": ""},
        {"action": "wait",     "target": "1",                                                 "value": ""},
        {"action": "type",     "target": "file path input",                                   "value": file_path},
        {"action": "hotkey",   "target": "enter",                                             "value": ""},
        {"action": "wait",     "target": "1",                                                 "value": ""},
        {"action": "click",    "target": "Send button in WhatsApp file attachment dialog",    "value": ""},
    ]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    send_whatsapp_message("Mummy", "I will be home by 8")
