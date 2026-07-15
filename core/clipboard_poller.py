"""
core/clipboard_poller.py — Clipboard-based AI response completion detector

How it works:
1. After sending a prompt to any AI platform, start polling every 3 seconds
2. Each poll: Ctrl+A (select all) → Ctrl+C (copy to clipboard)
3. Compare current clipboard text to previous poll
4. If identical across 2 consecutive polls (stable for 6+ seconds) → generation is done
5. Return the final clipboard content

Why clipboard and not screenshots:
- Works on ANY app (ChatGPT, Claude, Gemini, Notepad, anything with text)
- Zero dependency on screen layout, resolution, DPI, dark mode, themes
- Works headlessly if remote desktop is connected
- Deterministic — no ML inference, no pixel matching
"""

import time
import pyautogui
import pyperclip
import logging

logger = logging.getLogger(__name__)


def take_snapshot() -> str:
    """Select all text in the active window and copy to clipboard. Returns clipboard content."""
    pyautogui.hotkey('ctrl', 'a')
    time.sleep(0.3)
    pyautogui.hotkey('ctrl', 'c')
    time.sleep(0.3)
    pyautogui.press('escape')  # Deselect to avoid accidentally overwriting
    time.sleep(0.2)
    return pyperclip.paste()


def wait_for_stable_response(
    timeout_seconds: int = 120,
    poll_interval: float = 3.0,
    stable_count_required: int = 2,
    min_response_length: int = 10,
) -> str:
    """
    Poll clipboard until content stabilizes (AI finished generating).

    Args:
        timeout_seconds: Max time to wait before giving up.
        poll_interval: Seconds between each poll.
        stable_count_required: How many consecutive identical polls = "done".
        min_response_length: Minimum clipboard length to consider valid.

    Returns:
        The stable clipboard content (full conversation text).
    """
    previous_content = ""
    stable_count = 0
    elapsed = 0.0

    logger.info(f"Clipboard polling started (timeout={timeout_seconds}s, interval={poll_interval}s)")

    while elapsed < timeout_seconds:
        time.sleep(poll_interval)
        elapsed += poll_interval

        current_content = take_snapshot()

        if (
            current_content == previous_content
            and len(current_content) >= min_response_length
        ):
            stable_count += 1
            logger.debug(f"Stable poll #{stable_count} at {elapsed:.0f}s ({len(current_content)} chars)")

            if stable_count >= stable_count_required:
                logger.info(f"Response stabilized after {elapsed:.0f}s ({len(current_content)} chars)")
                return current_content
        else:
            stable_count = 0

        previous_content = current_content

    logger.warning(f"Polling timed out after {timeout_seconds}s. Returning last captured content.")
    return previous_content


def extract_new_response(before_snapshot: str, after_snapshot: str) -> str:
    """
    Extract only the new AI response by subtracting the before-snapshot from the after-snapshot.

    Args:
        before_snapshot: Clipboard content captured BEFORE sending the prompt.
        after_snapshot: Clipboard content captured AFTER response completed.

    Returns:
        The new response text only.
    """
    if after_snapshot.startswith(before_snapshot):
        return after_snapshot[len(before_snapshot):].strip()

    # If exact prefix match fails (formatting shifts, whitespace differences),
    # try to find the divergence point
    min_len = min(len(before_snapshot), len(after_snapshot))
    diverge_at = 0
    for i in range(min_len):
        if before_snapshot[i] != after_snapshot[i]:
            diverge_at = i
            break
    else:
        diverge_at = min_len

    # Take everything from divergence point onward
    response = after_snapshot[diverge_at:].strip()

    if not response:
        logger.warning("Could not extract response via subtraction. Returning full after-snapshot.")
        return after_snapshot.strip()

    return response
