"""
Bella Desktop — Configuration Module

Manages server URLs, device identity, and persistent settings
stored in bella_config.json alongside the application.
"""

import json
import os
import sys

# ---------------------------------------------------------------------------
# Server URL constants
# ---------------------------------------------------------------------------
LOCAL_URL = "http://YOUR_LOCAL_IP:8000"
FUNNEL_URL = "https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net"

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
DEFAULT_DEVICE_ID = "laptop-app"
CONFIG_FILENAME = "bella_config.json"

# Resolve config path next to the running script (or CWD fallback)
if getattr(sys, 'frozen', False):
    _script_dir = os.path.dirname(sys.executable)
else:
    _script_dir = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(_script_dir, CONFIG_FILENAME)

DEFAULT_CONFIG = {
    "local_url": LOCAL_URL,
    "funnel_url": FUNNEL_URL,
    "device_id": DEFAULT_DEVICE_ID,
}


# ---------------------------------------------------------------------------
# Load / Save helpers
# ---------------------------------------------------------------------------

def load_config() -> dict:
    """Load config from disk, falling back to defaults for missing keys."""
    config = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                stored = json.load(f)
            config.update(stored)
        except (json.JSONDecodeError, OSError):
            pass  # corrupted file → use defaults
    return config


def save_config(config: dict) -> None:
    """Persist config dict to bella_config.json."""
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
    except OSError:
        pass  # non-critical — settings won't persist this session
