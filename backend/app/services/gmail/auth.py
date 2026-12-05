"""Google sign-in for one or more Gmail accounts.

Each connected account has its own OAuth token file (``GmailAccount.token_file``).
The first account keeps the configured ``GMAIL_TOKEN_FILE``; accounts added
later get ``credentials/token-<id>.json`` next to it.
"""

import logging
from pathlib import Path

from sqlalchemy import select

from app.core.config import PROJECT_ROOT, get_settings
from app.database.session import SessionLocal
from app.models import GmailAccount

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


def resolve_path(path_value: str) -> Path:
    path = Path(path_value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def credentials_file() -> Path:
    return resolve_path(get_settings().gmail_credentials_file)


def token_path_for(account: GmailAccount) -> Path:
    return resolve_path(account.token_file)


def new_token_file(account_id: int, *, first: bool) -> str:
    """Where to store a new account's token, relative to the project root."""
    configured = Path(get_settings().gmail_token_file)
    if first:
        return str(configured).replace("\\", "/")
    return str(configured.with_name(f"token-{account_id}.json")).replace("\\", "/")


def has_saved_token() -> bool:
    """True when at least one account has a token on disk."""
    with SessionLocal() as db:
        return any(token_path_for(account).is_file() for account in db.scalars(select(GmailAccount)))


def authenticate_interactively():
    """Run Google's browser sign-in and return the credentials (not saved yet)."""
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
        return flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            timeout_seconds=120,
            # Always offer the account chooser so another account can be added.
            prompt="consent" if GMAIL_MODIFY_SCOPE in scopes else "select_account",
            authorization_prompt_message="Opening your browser to connect Gmail…",
            success_message="MailPilot is connected. You can close this tab and return to the app.",
        )
    except WSGITimeoutError as exc:
        raise GmailAuthenticationError(
            "Google sign-in timed out after 2 minutes. Start Add account again and finish approval in the browser."
        ) from exc


def save_token(path: Path, credentials) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(credentials.to_json(), encoding="utf-8")
    logger.info("Saved Gmail OAuth token at %s", path)


def build_client(credentials):
    from googleapiclient.discovery import build

    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def load_credentials(account_id: int):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    with SessionLocal() as db:
        account = db.get(GmailAccount, account_id)
        if account is None:
            raise GmailAuthenticationError("This Gmail account is no longer connected.")
        path = token_path_for(account)
        email = account.email
    if not path.is_file():
        raise GmailAuthenticationError(f"{email} is not signed in. Reconnect it in Settings.")
    try:
        # Read the granted scopes from the token file. Passing requested scopes
        # here can make an older read-only token appear to have modify access.
        credentials = Credentials.from_authorized_user_file(str(path))
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            path.write_text(credentials.to_json(), encoding="utf-8")
    except Exception as exc:
        raise GmailAuthenticationError(f"The saved sign-in for {email} is invalid. Reconnect it in Settings.") from exc
    if not credentials.valid:
        raise GmailAuthenticationError(f"The sign-in for {email} has expired. Reconnect it in Settings.")
    if GMAIL_MODIFY_SCOPE in _scopes() and not credentials.has_scopes([GMAIL_MODIFY_SCOPE]):
        raise GmailAuthenticationError(f"Archive access is enabled. Reconnect {email} to grant it.")
    return credentials


def gmail_client(account_id: int):
    return build_client(load_credentials(account_id))
