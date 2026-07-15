"""
core/normalizer.py — Post-Whisper STT text cleaner (BUG-06 fix)

Fixes run-together words, camelCase artifacts, and punctuation noise
that Whisper produces before the text reaches the brain planner.
"""

import re


def normalize(text: str) -> str:
    """
    Clean Whisper STT output before passing to brain.plan_task().

    Fixes:
    - CamelCase run-togethers: "JatinBhai" -> "Jatin Bhai"
    - Repeated characters: "hellllo" -> "hello"  (3+ same char)
    - Leading/trailing punctuation noise
    - Multiple spaces
    """
    if not text:
        return text

    # Split camelCase: "JatinBhai" → "Jatin Bhai"
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)

    # Collapse 3+ repeated characters to 2: "hellllo" → "hello" (keeps "ll", "ss" etc.)
    text = re.sub(r'(.)\1{2,}', r'\1\1', text)

    # Collapse multiple spaces
    text = re.sub(r'\s+', ' ', text).strip()

    # Strip leading punctuation noise Whisper sometimes adds
    text = text.lstrip('.,!?-–— ')

    return text


def normalize_contact(name: str) -> str:
    """
    Aggressively clean a contact name extracted from STT output.
    More conservative than normalize() — preserves short names.
    """
    if not name:
        return name

    # Split camelCase
    name = re.sub(r'([a-z])([A-Z])', r'\1 \2', name)

    # Collapse multiple spaces
    name = re.sub(r'\s+', ' ', name).strip()

    # Title-case each word
    name = ' '.join(w.capitalize() for w in name.split())

    return name
