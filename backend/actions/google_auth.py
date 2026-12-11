"""
actions/google_auth.py

OAuth for the official Gmail and Google Calendar APIs.

Setup (once): create a Google Cloud project, enable the Gmail API and the
Google Calendar API, create an OAuth client ID of type "Desktop app", and save
its JSON as config/google_credentials.json. The first use opens your browser
to grant access; the token is stored in config/google_token.json.
"""

import threading

from config import settings
from utils.logger import logger

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",       # read, label, send
    "https://www.googleapis.com/auth/calendar.events",    # read/create events
]
_lock = threading.Lock()

SETUP_HELP = (
    "The Google API isn't set up yet. Follow the 'Google APIs' section of the "
    "README to save config/google_credentials.json, then ask again."
)


def is_configured() -> bool:
    return settings.GOOGLE_CREDENTIALS_FILE.exists() or settings.GOOGLE_TOKEN_FILE.exists()


def get_credentials(interactive: bool = True):
    """Return valid credentials, running the browser consent flow if allowed."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    with _lock:
        creds = None
        if settings.GOOGLE_TOKEN_FILE.exists():
            try:
                creds = Credentials.from_authorized_user_file(
                    str(settings.GOOGLE_TOKEN_FILE), SCOPES
                )
            except (ValueError, OSError) as exc:
                logger.warning(f"[google] Token file unreadable: {exc}")
        if creds and creds.valid:
            return creds
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                settings.GOOGLE_TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
                return creds
            except Exception as exc:
                logger.warning(f"[google] Token refresh failed: {exc}")
        if not interactive or not settings.GOOGLE_CREDENTIALS_FILE.exists():
            return None

        from google_auth_oauthlib.flow import InstalledAppFlow

        logger.info("[google] Opening browser for Google sign-in consent…")
        flow = InstalledAppFlow.from_client_secrets_file(
            str(settings.GOOGLE_CREDENTIALS_FILE), SCOPES
        )
        creds = flow.run_local_server(port=0, open_browser=True)
        settings.GOOGLE_TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        return creds


def build_service(api: str, version: str, interactive: bool = True):
    """Build a Google API client (new per call: clients aren't thread-safe)."""
    from googleapiclient.discovery import build

    creds = get_credentials(interactive=interactive)
    if creds is None:
        return None
    return build(api, version, credentials=creds, cache_discovery=False)
