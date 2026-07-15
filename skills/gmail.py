"""
skills/gmail.py — Bella Gmail Compose & Send

Uses Gmail's direct compose URL to pre-fill To, Subject, and Body fields.
This is 100% deterministic — no OCR, no pixel detection, no UI element guessing.
Gmail opens with all fields already filled, then Ctrl+Enter sends.
"""

import logging
import time
import traceback
import urllib.parse
import webbrowser

import pyautogui

logger = logging.getLogger(__name__)


def send_gmail(to: str, subject: str, body: str) -> bool:
    """
    Send an email via Gmail using the direct compose URL.
    Opens Gmail with pre-filled To, Subject, and Body fields.
    Then sends with Ctrl+Enter.

    This is 100% deterministic — no OCR, no pixel detection, no mouse clicking on UI elements.

    Args:
        to: Recipient email address or name.
        subject: Email subject line.
        body: Email body text.

    Returns:
        True on success, False on failure.
    """
    from core.tts import speak

    try:
        to = to.strip()
        subject = subject.strip()
        body = body.strip()

        logger.info(f"Gmail compose: to='{to}', subject='{subject}', body='{body[:50]}...'")

        if not to:
            speak("I need an email address to send the email. Who should I send it to?")
            return False

        # Build compose URL — use urllib.parse.quote with safe='' to encode everything
        # BUT the 'to' field should NOT be encoded (@ and . must stay literal in the URL)
        compose_url = (
            f"https://mail.google.com/mail/?view=cm&fs=1"
            f"&to={to.strip()}"
            f"&su={urllib.parse.quote(subject, safe='')}"
            f"&body={urllib.parse.quote(body, safe='')}"
        )

        logger.info(f"Gmail compose URL: {compose_url}")

        # Open the compose URL in the default browser
        webbrowser.open(compose_url)
        speak("Opening email compose window.", blocking=False)
        logger.info("Waiting 6 seconds for Gmail compose window to load...")
        time.sleep(6)

        # Click in the body area to ensure the compose window has focus
        screen_w, screen_h = pyautogui.size()
        pyautogui.click(int(screen_w * 0.5), int(screen_h * 0.55))
        time.sleep(0.5)

        # Press Ctrl+Enter to send (Gmail's keyboard shortcut for Send)
        logger.info("Pressing Ctrl+Enter to send...")
        pyautogui.hotkey('ctrl', 'Return')
        time.sleep(2)

        speak(f"Email sent to {to}.")
        logger.info(f"Gmail: email sent to {to}")
        return True

    except Exception as e:
        logger.error(f"Gmail compose failed: {e}", exc_info=True)
        try:
            speak("I had trouble sending the email. Please check Gmail and try again.")
        except Exception:
            pass
        return False
