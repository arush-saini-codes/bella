"""
skills/youtube.py — Bella YouTube Navigation Skill

High-level helpers for YouTube-specific tasks.
Uses core/executor.py and skills/browser.py for all physical actions.
UI-TARS handles the actual coordinate resolution for clicks.
"""

import logging
import time
import urllib.parse

from core import executor
from skills import browser

logger = logging.getLogger(__name__)

YOUTUBE_BASE      = "https://www.youtube.com"
PAGE_LOAD_WAIT    = 3.0
SEARCH_RESULT_WAIT= 2.0


# ── Navigation ─────────────────────────────────────────────────────────────────

def open_youtube() -> None:
    """Open YouTube in the browser."""
    logger.info("Opening YouTube.")
    browser.open_url(YOUTUBE_BASE)


def search_youtube(query: str) -> None:
    """
    Search YouTube for a query.

    Args:
        query: Search term (e.g. "Harish Garg mathematics")
    """
    logger.info(f"Searching YouTube: '{query}'")
    encoded = urllib.parse.quote_plus(query)
    browser.open_url(f"{YOUTUBE_BASE}/results?search_query={encoded}")
    time.sleep(SEARCH_RESULT_WAIT)


def open_channel(channel_name: str) -> None:
    """
    Search for and open a YouTube channel.

    Searches for "<channel_name> channel" and expects UI-TARS to click
    the correct channel result.

    Args:
        channel_name: Channel name as spoken (e.g. "Harish Garg")
    """
    logger.info(f"Opening channel: '{channel_name}'")
    search_youtube(f"{channel_name} channel official")


def open_channel_by_handle(handle: str) -> None:
    """
    Navigate directly to a YouTube channel by handle.

    Args:
        handle: YouTube handle without @ (e.g. "harishgarg")
    """
    logger.info(f"Opening channel by handle: @{handle}")
    browser.open_url(f"{YOUTUBE_BASE}/@{handle}")


def go_to_playlists_tab() -> None:
    """
    Click the 'Playlists' tab on a channel page.
    UI-TARS will handle finding the correct tab position.
    """
    logger.info("Navigating to Playlists tab.")
    # This step will be resolved by UI-TARS in the vision loop
    # Providing as a structured step for brain.py to include
    executor.hotkey("ctrl", "f")
    time.sleep(0.3)
    executor.type_text("Playlists")
    time.sleep(0.5)
    executor.press_key("escape")
    time.sleep(0.2)
    # UI-TARS will click the actual Playlists tab


def play_video_by_index(index: int) -> None:
    """
    Scroll to and play a video at a given index in a playlist or search results.
    Uses scroll + UI-TARS to find and click the correct video thumbnail.

    Args:
        index: 1-based video number (e.g. 89 for video 89 in a playlist)
    """
    logger.info(f"Attempting to navigate to video #{index}")

    if index <= 0:
        index = 1

    # Scroll down progressively to load more videos
    # YouTube lazy-loads playlist videos — scroll enough to reveal video #index
    scrolls_needed = max(1, (index // 5))   # ~5 videos per viewport
    logger.info(f"Scrolling {scrolls_needed} times to reach video #{index}")

    for _ in range(scrolls_needed):
        browser.scroll_down(clicks=5)
        time.sleep(0.8)   # allow lazy load

    # UI-TARS will find and click the video at this point


def search_and_play(channel: str, playlist: str, video_number: int) -> list[dict]:
    """
    Return a structured action plan for finding a specific video.
    This plan is passed to vision.py for execution.

    Args:
        channel:      Channel name
        playlist:     Playlist name or description
        video_number: 1-based video index in the playlist

    Returns:
        List of action step dicts compatible with brain.py output format.
    """
    steps = [
        {"action": "navigate",    "target": YOUTUBE_BASE,                    "value": ""},
        {"action": "click",       "target": "YouTube search bar",            "value": ""},
        {"action": "type",        "target": "search bar",                    "value": f"{channel} {playlist}"},
        {"action": "hotkey",      "target": "enter",                         "value": ""},
        {"action": "wait",        "target": "2",                             "value": ""},
        {"action": "click",       "target": f"channel or playlist result for {channel}", "value": ""},
        {"action": "wait",        "target": "2",                             "value": ""},
        {"action": "click",       "target": "Playlists tab on channel page", "value": ""},
        {"action": "wait",        "target": "1",                             "value": ""},
        {"action": "click",       "target": f"playlist named {playlist}",    "value": ""},
        {"action": "wait",        "target": "2",                             "value": ""},
        {"action": "scroll",      "target": "down",                          "value": str(max(1, video_number // 5) * 3)},
        {"action": "click",       "target": f"video number {video_number} in the playlist", "value": ""},
    ]
    return steps


def play_pause() -> None:
    """Toggle play/pause on the current YouTube video (press K)."""
    executor.press_key("k")


def mute_unmute() -> None:
    """Toggle mute (press M)."""
    executor.press_key("m")


def fullscreen() -> None:
    """Toggle fullscreen (press F)."""
    executor.press_key("f")


def skip_forward(seconds: int = 10) -> None:
    """Skip forward in the video using L key (10s) or arrow keys."""
    logger.info(f"Skipping forward ~{seconds}s")
    presses = max(1, seconds // 10)
    for _ in range(presses):
        executor.press_key("l")
        time.sleep(0.1)


def skip_backward(seconds: int = 10) -> None:
    """Skip backward in the video using J key (10s)."""
    logger.info(f"Skipping backward ~{seconds}s")
    presses = max(1, seconds // 10)
    for _ in range(presses):
        executor.press_key("j")
        time.sleep(0.1)


def set_playback_speed(speed: str = "1") -> None:
    """
    Set YouTube playback speed via the settings menu.
    Uses UI-TARS to click the settings gear icon.

    Args:
        speed: Speed as string e.g. "1.5", "2", "0.75"
    """
    logger.info(f"Setting playback speed to {speed}x")
    # These steps will be handled by vision.py + UI-TARS
    # Return as step list for the brain to include
    return [
        {"action": "click",  "target": "settings/gear icon in YouTube player", "value": ""},
        {"action": "wait",   "target": "0.5",                                  "value": ""},
        {"action": "click",  "target": "Playback speed option",                "value": ""},
        {"action": "wait",   "target": "0.5",                                  "value": ""},
        {"action": "click",  "target": f"speed option {speed}",                "value": ""},
    ]


def search_and_play_first(query: str) -> bool:
    """
    Search YouTube for a query and click the first video result.
    Uses direct mouse click on the predictable position of the first video thumbnail.
    """
    import time
    import pyautogui
    import pyperclip
    import logging
    from core.tts import speak
    
    try:
        # Step 1: Focus the search box using YouTube's / shortcut
        time.sleep(2)  # Wait for YouTube page to fully load
        pyautogui.press('/')  # YouTube shortcut to focus search box
        time.sleep(0.5)
        
        # Step 2: Clear any existing search text
        pyautogui.hotkey('ctrl', 'a')
        time.sleep(0.1)
        
        # Step 3: Type the search query via clipboard (handles all characters)
        pyperclip.copy(query)
        pyautogui.hotkey('ctrl', 'v')
        time.sleep(0.5)
        
        # Step 4: Press Enter to search
        pyautogui.press('enter')
        time.sleep(4)  # Wait for search results to fully load (including ads)
        
        # Step 5: Click the first video result
        screen_w, screen_h = pyautogui.size()
        
        # Click the first video title/thumbnail area
        click_x = int(screen_w * 0.42)  # Thumbnail area (left-center of main content)
        click_y = int(screen_h * 0.42)  # Below search bar + filter chips
        
        logger.info(f"YouTube: clicking first result at ({click_x}, {click_y})")
        pyautogui.click(click_x, click_y)
        time.sleep(3)  # Wait for video page to load
        
        speak(f"Playing {query} on YouTube.")
        logger.info(f"YouTube: search and play completed for '{query}'")
        return True
        
    except Exception as e:
        logger.error(f"YouTube search_and_play failed: {e}", exc_info=True)
        try:
            speak("I had trouble playing the video on YouTube.")
        except Exception:
            pass
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("YouTube skill test — opening YouTube in 2 seconds...")
    time.sleep(2)
    open_youtube()

