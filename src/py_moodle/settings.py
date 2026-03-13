# src/moodle/settings.py
"""Single source of truth for configuration.

Reads environment variables following the pattern
``MOODLE_<ENV>_URL`` / ``USERNAME`` / ``PASSWORD`` and supports
environment-specific CAS URLs and predefined webservice tokens.
"""

import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Settings:
    """Holds all configuration for a specific Moodle environment."""

    env_name: str
    url: str
    username: str
    password: str
    use_cas: bool
    cas_url: Optional[str]
    webservice_token: Optional[str]
    session_cookie: Optional[str] = None


def load_settings(env: Optional[str] = None) -> Settings:
    """Load settings for the requested environment.

    Args:
        env: Environment key (``"local"``, ``"staging"``, ``"prod"``, etc.).
            Falls back to the ``MOODLE_ENV`` variable if omitted.

    Returns:
        Settings: Configuration object populated for the selected environment.

    Raises:
        ValueError: If any required core variable (URL, USERNAME, PASSWORD) is missing.
    """
    env_name = (env or os.getenv("MOODLE_ENV", "local")).lower()
    prefix = f"MOODLE_{env_name.upper()}"

    # --- Load URL first (always required) ---
    url_key = f"{prefix}_URL"
    url = os.getenv(url_key)
    if not url:
        raise ValueError(f"Missing required environment variable: {url_key}")

    # --- Load session cookie (bypasses username/password login) ---
    session_cookie_raw = os.getenv(f"{prefix}_SESSION_COOKIE")
    if session_cookie_raw and session_cookie_raw.lower() == "firefox":
        from .browser import get_firefox_cookie

        session_cookie = get_firefox_cookie(url)
    else:
        session_cookie = session_cookie_raw

    username = os.getenv(f"{prefix}_USERNAME", "")
    password = os.getenv(f"{prefix}_PASSWORD", "")

    if not session_cookie and (not username or not password):
        missing = []
        if not username:
            missing.append(f"{prefix}_USERNAME")
        if not password:
            missing.append(f"{prefix}_PASSWORD")
        raise ValueError(
            f"Missing required environment variable(s): {', '.join(missing)} "
            f"(set {prefix}_SESSION_COOKIE as alternative)"
        )

    # --- Load environment-specific CAS URL ---
    cas_url_key = f"{prefix}_CAS_URL"
    cas_url = os.getenv(cas_url_key)
    use_cas = bool(cas_url)

    # --- Load environment-specific pre-defined Webservice Token ---
    ws_token_key = f"{prefix}_WS_TOKEN"
    ws_token = os.getenv(ws_token_key)

    return Settings(
        env_name=env_name,
        url=url,
        username=username,
        password=password,
        use_cas=use_cas,
        cas_url=cas_url,
        webservice_token=ws_token,
        session_cookie=session_cookie,
    )


__all__ = ["Settings", "load_settings"]
