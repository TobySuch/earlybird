"""Build the configured newsletter source."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.config import get_db_config, get_settings

logger = logging.getLogger(__name__)


def get_mail_source(db: Session) -> str:
    """Return the configured mail source: "imap" or "gmail" (deprecated).

    Installs that predate the setting have no saved value; they stay on Gmail
    if they have completed its OAuth flow, and everyone else gets IMAP.
    """
    from app.gmail_auth import TOKEN_PATH

    saved = get_db_config(db, "mail.source", default="")
    if saved:
        return saved
    return "gmail" if TOKEN_PATH.exists() else "imap"


def build_source(db: Session):
    """Return the NewsletterSource selected in settings."""
    if get_mail_source(db) == "gmail":
        from app.pipeline.sources.gmail import GmailSource

        logger.warning(
            "The Gmail API source is deprecated and will be removed in a future release. "
            "Switch to IMAP in Settings."
        )
        return GmailSource(
            db=db,
            cfg={
                "label": get_db_config(db, "gmail.label"),
                "processed_label": get_db_config(db, "gmail.processed_label"),
                "lookback_days": int(get_db_config(db, "mail.lookback_days")),
            },
        )

    from app.pipeline.sources.imap import ImapSource

    return ImapSource(
        db=db,
        cfg={
            "host": get_db_config(db, "imap.host"),
            "port": int(get_db_config(db, "imap.port")),
            "security": get_db_config(db, "imap.security"),
            "username": get_db_config(db, "imap.username"),
            "password": get_settings().imap_password,
            "folder": get_db_config(db, "imap.folder"),
        },
    )
