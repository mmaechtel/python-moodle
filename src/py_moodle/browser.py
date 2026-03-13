# src/py_moodle/browser.py
"""Extract Moodle session cookies from local browser stores.

Currently supports Firefox on macOS.
"""

import configparser
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse


class BrowserCookieError(Exception):
    """Raised when cookie extraction fails."""


def _firefox_profiles_dir() -> Path:
    """Return the Firefox profiles directory on macOS."""
    return Path.home() / "Library" / "Application Support" / "Firefox" / "Profiles"


def _find_firefox_default_profile() -> Path:
    """Find the default-release Firefox profile with a cookies.sqlite.

    Prefers the profile marked as Default in profiles.ini, falls back
    to the most recently modified profile that contains cookies.sqlite.

    Returns:
        Path to the profile directory.

    Raises:
        BrowserCookieError: If no suitable profile is found.
    """
    ff_dir = Path.home() / "Library" / "Application Support" / "Firefox"
    profiles_ini = ff_dir / "profiles.ini"

    # Try profiles.ini to find the default profile
    if profiles_ini.exists():
        config = configparser.ConfigParser()
        config.read(profiles_ini)
        for section in config.sections():
            if config.get(section, "Default", fallback="0") == "1":
                path = config.get(section, "Path", fallback=None)
                is_relative = config.get(section, "IsRelative", fallback="1") == "1"
                if path:
                    profile_dir = ff_dir / path if is_relative else Path(path)
                    if (profile_dir / "cookies.sqlite").exists():
                        return profile_dir

    # Fallback: most recently modified profile with cookies.sqlite
    profiles_dir = _firefox_profiles_dir()
    if not profiles_dir.exists():
        raise BrowserCookieError(
            f"Firefox profiles directory not found: {profiles_dir}"
        )

    candidates = sorted(
        (p for p in profiles_dir.iterdir() if (p / "cookies.sqlite").exists()),
        key=lambda p: (p / "cookies.sqlite").stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise BrowserCookieError(
            "No Firefox profile with cookies.sqlite found. Is Firefox installed?"
        )
    return candidates[0]


def get_firefox_cookie(moodle_url: str) -> str:
    """Extract the MoodleSession cookie for a Moodle URL from Firefox.

    Firefox locks cookies.sqlite while running, so we work on a temporary
    copy of the database.

    Args:
        moodle_url: Base URL of the Moodle instance (e.g. ``https://moodle.example.com``).

    Returns:
        The MoodleSession cookie value.

    Raises:
        BrowserCookieError: If no matching cookie is found or Firefox data
            is inaccessible.
    """
    host = urlparse(moodle_url).hostname
    if not host:
        raise BrowserCookieError(f"Cannot parse hostname from URL: {moodle_url}")

    profile_dir = _find_firefox_default_profile()
    cookies_db = profile_dir / "cookies.sqlite"

    # Copy DB to temp file (Firefox holds a lock on the original)
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        shutil.copy2(cookies_db, tmp_path)

        conn = sqlite3.connect(str(tmp_path))
        try:
            # Match host exactly or as subdomain (.host)
            cursor = conn.execute(
                "SELECT value FROM moz_cookies "
                "WHERE name = 'MoodleSession' "
                "AND (host = ? OR host = ?) "
                "ORDER BY lastAccessed DESC LIMIT 1",
                (host, f".{host}"),
            )
            row = cursor.fetchone()
        finally:
            conn.close()
    finally:
        tmp_path.unlink(missing_ok=True)

    if row:
        return row[0]

    # Fallback: session cookies live in recovery.jsonlz4 while Firefox is running
    recovery = profile_dir / "sessionstore-backups" / "recovery.jsonlz4"
    if recovery.exists():
        try:
            import lz4.block

            with open(recovery, "rb") as f:
                f.read(8)  # skip mozLz40\0 magic
                data = lz4.block.decompress(f.read())
            session_data = json.loads(data)
            for cookie in session_data.get("cookies", []):
                if (
                    cookie.get("name") == "MoodleSession"
                    and cookie.get("host") in (host, f".{host}")
                ):
                    return cookie["value"]
        except ImportError:
            pass  # lz4 not installed, skip fallback

    raise BrowserCookieError(
        f"No MoodleSession cookie found in Firefox for host '{host}'. "
        f"Log in to {moodle_url} in Firefox first."
    )


__all__ = ["BrowserCookieError", "get_firefox_cookie"]
