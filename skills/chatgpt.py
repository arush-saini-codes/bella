"""
skills/chatgpt.py — ChatGPT Desktop App interaction skill

Sends prompts to ChatGPT desktop app and captures responses
using clipboard polling.
"""

import time
import logging
import pyautogui
import pyperclip

from core.clipboard_poller import take_snapshot, wait_for_stable_response, extract_new_response
from core.tts import speak

logger = logging.getLogger(__name__)

# ChatGPT desktop app name as it appears in Windows Start Menu
CHATGPT_APP_NAME = "chatgpt"

# Timing constants (seconds)
APP_LOAD_WAIT = 3.0          # Wait for app to fully load after opening
PRE_SEND_WAIT = 0.5          # Wait after pasting before pressing Enter
STREAM_START_WAIT = 2.0      # Wait for streaming to begin before polling
POLLING_TIMEOUT = 120         # Max seconds to wait for response
POLLING_INTERVAL = 3.0        # Seconds between polls
STABLE_POLLS_REQUIRED = 2     # Consecutive identical polls to confirm completion


def open_chatgpt() -> bool:
    """Open ChatGPT desktop app and wait for it to load."""
    from core.executor import open_application
    try:
        open_application(CHATGPT_APP_NAME)
        time.sleep(APP_LOAD_WAIT)
        logger.info("ChatGPT desktop app opened.")
        return True
    except Exception as e:
        logger.error(f"Failed to open ChatGPT: {e}")
        return False


def send_prompt(prompt: str) -> str | None:
    """
    Send a prompt to ChatGPT desktop and capture the response.

    Full flow:
    1. Open ChatGPT (if not already open)
    2. Take before-snapshot of conversation
    3. Paste prompt and send
    4. Poll clipboard until response stabilizes
    5. Extract only the new response via string subtraction

    Args:
        prompt: The text prompt to send to ChatGPT.

    Returns:
        The extracted response text, or None if failed.
    """
    logger.info(f"ChatGPT skill: sending prompt ({len(prompt)} chars)")

    # Step 1 — Open ChatGPT
    if not open_chatgpt():
        speak("I couldn't open ChatGPT.")
        return None

    # Step 2 — Before snapshot (capture existing conversation state)
    before = take_snapshot()
    logger.debug(f"Before snapshot: {len(before)} chars")

    # Step 3 — Paste prompt and send
    pyperclip.copy(prompt)
    time.sleep(0.3)

    # Click input area to ensure focus (auto-focuses, but safety click)
    # ChatGPT input is at the bottom of the window
    pyautogui.hotkey('ctrl', 'v')
    time.sleep(PRE_SEND_WAIT)
    pyautogui.press('enter')
    logger.info("Prompt sent to ChatGPT.")

    # Step 4 — Wait for streaming to start, then poll for completion
    time.sleep(STREAM_START_WAIT)

    after = wait_for_stable_response(
        timeout_seconds=POLLING_TIMEOUT,
        poll_interval=POLLING_INTERVAL,
        stable_count_required=STABLE_POLLS_REQUIRED,
    )

    # Step 5 — Extract only the new response
    response = extract_new_response(before, after)

    if not response:
        logger.warning("ChatGPT skill: empty response extracted.")
        speak("ChatGPT responded but I couldn't read the response.")
        return None

    logger.info(f"ChatGPT response captured: {len(response)} chars")
    return response


def ask_chatgpt(prompt: str, output_mode: str = "speak") -> str | None:
    """
    High-level function: ask ChatGPT a question and handle the response.

    Args:
        prompt: The question/prompt to send.
        output_mode: What to do with the response.
            - "speak": Read it aloud via TTS
            - "notepad": Write to Notepad
            - "file": Save to a .md file in bella_outputs/
            - "return": Just return the text (caller handles it)

    Returns:
        The response text.
    """
    speak("Sending your prompt to ChatGPT. Please don't use the keyboard for a moment.")

    response = send_prompt(prompt)

    if not response:
        return None

    if output_mode == "speak":
        # For long responses, truncate for TTS but still return full text
        if len(response) > 500:
            speak(f"ChatGPT responded with a detailed answer. Here's the summary: {response[:400]}")
        else:
            speak(f"ChatGPT says: {response}")

    elif output_mode == "notepad":
        from skills.notepad import write_to_notepad
        write_to_notepad(response)
        speak("ChatGPT's response is written to Notepad.")

    elif output_mode == "file":
        import os
        output_dir = os.path.join(os.path.expanduser("~"), "bella_outputs")
        os.makedirs(output_dir, exist_ok=True)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(output_dir, f"chatgpt_response_{timestamp}.md")
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"# ChatGPT Response\n\n{response}")
        speak(f"ChatGPT's response saved to {filepath}")
        return response  # Caller may want the path too

    elif output_mode == "return":
        pass  # Caller handles it

    return response
