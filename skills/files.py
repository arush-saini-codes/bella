"""
skills/files.py — Bella File Search & Management

Natural-language file finding, opening, and management.
Uses pathlib for all path operations — no hardcoded paths.
"""

import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Iterator

from skills.notepad import write_to_notepad

logger = logging.getLogger(__name__)

# ── Common search locations ────────────────────────────────────────────────────
USER_HOME   = Path.home()
SEARCH_DIRS = [
    USER_HOME / "Downloads",
    USER_HOME / "Documents",
    USER_HOME / "Desktop",
    USER_HOME / "Pictures",
    USER_HOME / "Videos",
    USER_HOME / "Music",
    Path("D:/Bella/documents"),      # Bella's personal document store
]

MAX_SEARCH_RESULTS = 20
MAX_DEPTH          = 4    # don't recurse too deep


# ── Fuzzy file search ──────────────────────────────────────────────────────────

def find_files(query: str, search_dirs: list[Path] | None = None) -> list[Path]:
    """
    Find files matching a natural-language query across common user directories.

    Matching is case-insensitive substring matching on the file name.
    Results are sorted by modification time (newest first).

    Args:
        query:       Natural language description (e.g. "resume", "aadhaar pdf")
        search_dirs: Override the default search locations.

    Returns:
        List of matching Path objects (up to MAX_SEARCH_RESULTS).
    """
    dirs = search_dirs or [d for d in SEARCH_DIRS if d.exists()]
    keywords = _extract_keywords(query)
    logger.info(f"Searching for files matching {keywords} in {len(dirs)} directories...")

    matches: list[tuple[float, Path]] = []

    for directory in dirs:
        for path in _walk_limited(directory, max_depth=MAX_DEPTH):
            if path.is_file() and _matches(path.name, keywords):
                mtime = path.stat().st_mtime
                matches.append((mtime, path))
                if len(matches) >= MAX_SEARCH_RESULTS * 2:
                    break

    # Sort by modification time (newest first) and deduplicate
    matches.sort(key=lambda t: t[0], reverse=True)
    seen = set()
    results = []
    for _, path in matches:
        if path not in seen:
            seen.add(path)
            results.append(path)
            if len(results) >= MAX_SEARCH_RESULTS:
                break

    logger.info(f"Found {len(results)} matching file(s).")
    return results


def find_and_report(query: str) -> list[Path]:
    """
    Find files matching query. If multiple results, write them to Notepad
    and return the list. If one result, return it directly.

    Args:
        query: Natural language file description.

    Returns:
        List of matching Path objects.
    """
    results = find_files(query)

    if not results:
        msg = f"No files found matching: '{query}'\nSearched in: {[str(d) for d in SEARCH_DIRS]}"
        write_to_notepad(msg, label="FILES")
        return []

    if len(results) == 1:
        logger.info(f"Single match: {results[0]}")
        return results

    # Multiple matches — write to Notepad for user review
    lines = [f"Found {len(results)} file(s) matching '{query}':\n"]
    for i, path in enumerate(results, 1):
        size_kb = path.stat().st_size / 1024
        lines.append(f"  [{i}] {path.name}")
        lines.append(f"       Path: {path}")
        lines.append(f"       Size: {size_kb:.1f} KB\n")
    write_to_notepad("\n".join(lines), label="FILES")
    return results


def open_file(path: Path | str) -> bool:
    """
    Open a file with its default Windows application.

    Args:
        path: Path to the file.

    Returns:
        True if launched successfully, False otherwise.
    """
    path = Path(path)
    if not path.exists():
        logger.error(f"File not found: {path}")
        return False

    logger.info(f"Opening file: {path}")
    try:
        os.startfile(str(path))
        time.sleep(1.5)
        return True
    except OSError as e:
        logger.error(f"Failed to open {path}: {e}")
        return False


def open_folder(path: Path | str) -> bool:
    """
    Open a folder in Windows Explorer.

    Args:
        path: Path to the folder.

    Returns:
        True if launched successfully.
    """
    path = Path(path)
    if not path.exists():
        # Try common shortcuts
        path = _resolve_folder_shortcut(str(path))

    if not path or not path.exists():
        logger.error(f"Folder not found: {path}")
        return False

    logger.info(f"Opening folder: {path}")
    subprocess.Popen(["explorer.exe", str(path)])
    time.sleep(1.5)
    return True


def find_and_open(query: str) -> bool:
    """
    Find a file matching query and open it. If multiple matches,
    write list to Notepad and ask user to choose.

    Returns:
        True if exactly one match was found and opened.
    """
    results = find_and_report(query)
    if len(results) == 1:
        return open_file(results[0])
    return False


# ── Helpers ────────────────────────────────────────────────────────────────────

def _extract_keywords(query: str) -> list[str]:
    """
    Extract meaningful keywords from a natural language query.
    Removes stop words and short tokens.
    """
    stop_words = {
        "the", "a", "an", "my", "find", "open", "show", "get", "with",
        "in", "on", "at", "file", "document", "for", "me", "please",
    }
    tokens = query.lower().replace(".", " ").replace(",", " ").split()
    keywords = [t for t in tokens if t not in stop_words and len(t) > 1]
    return keywords if keywords else [query.lower()]


def _matches(filename: str, keywords: list[str]) -> bool:
    """Return True if any keyword appears in the filename (case-insensitive)."""
    name_lower = filename.lower()
    return any(kw in name_lower for kw in keywords)


def _walk_limited(directory: Path, max_depth: int = 3) -> Iterator[Path]:
    """Recursively yield file paths up to max_depth levels deep."""
    try:
        for entry in directory.iterdir():
            yield entry
            if entry.is_dir() and max_depth > 1:
                yield from _walk_limited(entry, max_depth - 1)
    except PermissionError:
        pass
    except OSError as e:
        logger.debug(f"OS error walking {directory}: {e}")


def _resolve_folder_shortcut(name: str) -> Path | None:
    """Resolve common folder names to actual paths."""
    shortcuts = {
        "downloads":  USER_HOME / "Downloads",
        "documents":  USER_HOME / "Documents",
        "desktop":    USER_HOME / "Desktop",
        "pictures":   USER_HOME / "Pictures",
        "videos":     USER_HOME / "Videos",
        "music":      USER_HOME / "Music",
        "bella":      Path("D:/Bella/documents"),
    }
    return shortcuts.get(name.lower().strip())


def list_folder(folder_name: str) -> list[Path]:
    """
    List files in a named folder and write the listing to Notepad.

    Args:
        folder_name: Common name like "downloads" or an absolute path.

    Returns:
        List of Path objects in the folder.
    """
    path = _resolve_folder_shortcut(folder_name)
    if path is None:
        path = Path(folder_name)

    if not path.exists():
        write_to_notepad(f"Folder not found: {folder_name}", label="FILES")
        return []

    files = sorted(path.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    lines = [f"Contents of: {path}", f"Total: {len(files)} items\n"]
    for f in files[:50]:   # limit to 50 items
        size = f"{f.stat().st_size / 1024:.1f} KB" if f.is_file() else "[folder]"
        lines.append(f"  {f.name:<40}  {size}")

    write_to_notepad("\n".join(lines), label="FILES")
    return [f for f in files if f.is_file()]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    results = find_files("resume")
    print(f"Found {len(results)} files:")
    for r in results:
        print(f"  {r}")
