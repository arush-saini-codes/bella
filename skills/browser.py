"""
skills/browser.py — Bella General Browser Control

High-level helper functions for common browser tasks.
Uses core/executor.py for all physical actions.
UI-TARS handles coordinate resolution where needed.
"""

import logging
import time

from core import executor

logger = logging.getLogger(__name__)

# Default wait time for page loads (seconds)
PAGE_LOAD_WAIT = 2.5
ELEMENT_WAIT   = 0.8


def open_url(url: str) -> None:
    """
    Open a URL in the default browser.

    Args:
        url: Full URL including scheme (e.g. "https://www.youtube.com")
    """
    logger.info(f"Opening URL: {url}")
    if not url.startswith("http"):
        url = "https://" + url
    executor.open_url_in_browser(url)
    time.sleep(PAGE_LOAD_WAIT)


def open_new_tab(url: str = "") -> None:
    """Open a new browser tab, optionally navigating to a URL."""
    logger.info(f"Opening new tab: {url or 'blank'}")
    executor.hotkey("ctrl", "t")
    time.sleep(0.5)
    if url:
        executor.type_text(url)
        executor.press_key("enter")
        time.sleep(PAGE_LOAD_WAIT)


def close_tab() -> None:
    """Close the current browser tab."""
    logger.info("Closing current tab.")
    executor.hotkey("ctrl", "w")
    time.sleep(0.3)


def go_back() -> None:
    """Navigate back in the browser history."""
    executor.hotkey("alt", "left")
    time.sleep(ELEMENT_WAIT)


def go_forward() -> None:
    """Navigate forward in the browser history."""
    executor.hotkey("alt", "right")
    time.sleep(ELEMENT_WAIT)


def refresh_page() -> None:
    """Refresh the current page."""
    executor.press_key("f5")
    time.sleep(PAGE_LOAD_WAIT)


def focus_address_bar() -> None:
    """Focus the browser address bar (works in Chrome, Edge, Firefox)."""
    executor.hotkey("ctrl", "l")
    time.sleep(0.3)


def navigate_to(url: str) -> None:
    """Navigate to a URL using the address bar (browser must be open)."""
    focus_address_bar()
    time.sleep(0.2)
    executor.type_text(url)
    executor.press_key("enter")
    time.sleep(PAGE_LOAD_WAIT)


def find_on_page(text: str) -> None:
    """Open the browser's find-in-page (Ctrl+F) and search for text."""
    executor.hotkey("ctrl", "f")
    time.sleep(0.3)
    executor.type_text(text)
    time.sleep(0.5)


def close_find_bar() -> None:
    """Close the browser find bar."""
    executor.press_key("escape")


def scroll_down(clicks: int = 5) -> None:
    """Scroll the page down."""
    executor.scroll("down", clicks)


def scroll_up(clicks: int = 5) -> None:
    """Scroll the page up."""
    executor.scroll("up", clicks)


def scroll_to_top() -> None:
    """Jump to the top of the page."""
    executor.hotkey("ctrl", "home")
    time.sleep(0.3)


def scroll_to_bottom() -> None:
    """Jump to the bottom of the page."""
    executor.hotkey("ctrl", "end")
    time.sleep(0.3)


def copy_page_url() -> str:
    """Copy the current page URL from the address bar and return it."""
    focus_address_bar()
    time.sleep(0.2)
    executor.hotkey("ctrl", "a")
    executor.hotkey("ctrl", "c")
    time.sleep(0.2)
    executor.press_key("escape")

    import pyperclip
    return pyperclip.paste().strip()


def search_google(query: str) -> None:
    """Open Google and search for a query."""
    import urllib.parse
    encoded = urllib.parse.quote_plus(query)
    open_url(f"https://www.google.com/search?q={encoded}")


def open_incognito(url: str = "") -> None:
    """Open an incognito/private window."""
    executor.hotkey("ctrl", "shift", "n")
    time.sleep(1.0)
    if url:
        executor.type_text(url)
        executor.press_key("enter")
        time.sleep(PAGE_LOAD_WAIT)


def switch_tab_next() -> None:
    """Switch to the next browser tab."""
    executor.hotkey("ctrl", "tab")
    time.sleep(0.3)


def switch_tab_prev() -> None:
    """Switch to the previous browser tab."""
    executor.hotkey("ctrl", "shift", "tab")
    time.sleep(0.3)


def zoom_in() -> None:
    executor.hotkey("ctrl", "+")


def zoom_out() -> None:
    executor.hotkey("ctrl", "-")


def zoom_reset() -> None:
    executor.hotkey("ctrl", "0")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("Browser skill test — opening example.com in 2 seconds...")
    time.sleep(2)
    open_url("https://example.com")
