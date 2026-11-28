import logging
from pathlib import Path

from app.core.config import PROJECT_ROOT, get_settings

logger = logging.getLogger(__name__)
GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_MODIFY_SCOPE = "https://www.googleapis.com/auth/gmail.modify"


def _scopes() -> list[str]:
    scopes = [GMAIL_READONLY_SCOPE]
    if get_settings().enable_gmail_modifications:
        scopes.append(GMAIL_MODIFY_SCOPE)
    return scopes


class GmailAuthenticationError(RuntimeError):
    pass


def _configured_path(path_value: str) -> Path:
    path = Path(path_value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def credentials_file() -> Path:
    return _configured_path(get_settings().gmail_credentials_file)


def token_file() -> Path:
    return _configured_path(get_settings().gmail_token_file)


def has_saved_token() -> bool:
    return token_file().is_file()


def authenticate_interactively():
    from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError

    client_file = credentials_file()
    if not client_file.is_file():
        raise GmailAuthenticationError(
            f"Google OAuth client file was not found at {client_file}. "
            "Create a Desktop app OAuth client in Google Cloud and place its JSON file there."
        )

    scopes = _scopes()
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), scopes)
    try:
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            timeout_seconds=120,
            prompt="consent" if GMAIL_MODIFY_SCOPE in scopes else "select_account",
            authorization_prompt_message="Opening your browser to connect Gmail…",
            success_message="MailPilot is connected. You can close this tab and return to the app.",
        )
    except WSGITimeoutError as exc:
        raise GmailAuthenticationError(
            "Google sign-in timed out after 2 minutes. Start Connect Gmail again and finish approval in the browser."
        ) from exc
    path = token_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(credentials.to_json(), encoding="utf-8")
    logger.info("Saved local Gmail OAuth token at %s", path)
    return credentials


def load_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = token_file()
    if not path.is_file():
        raise GmailAuthenticationError("Gmail is not connected yet. Connect an account first.")
    try:
        # Read the granted scopes from the token file. Passing requested scopes
        # here can make an older read-only token appear to have modify access.
        credentials = Credentials.from_authorized_user_file(str(path))
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            path.write_text(credentials.to_json(), encoding="utf-8")
    except Exception as exc:
        raise GmailAuthenticationError("The saved Gmail authorization is invalid. Reconnect Gmail in Settings.") from exc
    if not credentials.valid:
        raise GmailAuthenticationError("Gmail authorization has expired. Reconnect Gmail in Settings.")
    if GMAIL_MODIFY_SCOPE in _scopes() and not credentials.has_scopes([GMAIL_MODIFY_SCOPE]):
        raise GmailAuthenticationError("Gmail archive access is enabled. Reconnect Gmail to grant the requested modification scope.")
    return credentials


def gmail_client():
    from googleapiclient.discovery import build

    return build("gmail", "v1", credentials=load_credentials(), cache_discovery=False)
