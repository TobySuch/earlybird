"""IMAP newsletter source.

The mailbox is only ever opened read-only: which emails have been handled is
recorded in the processed_emails table, not with flags or labels on the server.
"""

from __future__ import annotations

import base64
import email
import hashlib
import imaplib
import logging
import re
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from email import policy
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.models import ProcessedEmail
from app.pipeline.sources.base import SourceItem
from app.pipeline.sources.content import (
    _clean_content,
    _extract_first_url,
    _parse_date_header,
    _strip_html,
)

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30
_HEADER_BATCH = 200
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_UID = re.compile(rb"\bUID (\d+)")


class ImapSource:
    """Fetches newsletters from a folder on an IMAP server."""

    def __init__(self, db: Session, cfg: dict) -> None:
        """
        Args:
            db:  SQLAlchemy session, used to track processed emails.
            cfg: host, port, security ("ssl" | "starttls"), username,
                 password and folder.
        """
        self._db = db
        self._cfg = cfg
        self._pending_keys: list[str] = []

    def __repr__(self) -> str:
        return f"ImapSource(host={self._cfg['host']!r}, folder={self._cfg['folder']!r})"

    # ── Public interface ──────────────────────────────────────────────────

    def fetch(self, since: datetime) -> list[SourceItem]:
        """Return all unprocessed newsletter items since *since*.

        Nothing is recorded here — call mark_processed() after the full
        pipeline succeeds so that a mid-run error does not consume emails.
        """
        items: list[SourceItem] = []
        keys: list[str] = []
        with self._connect() as conn:
            for uid, key in self._unprocessed(conn, since):
                raw = self._fetch_message(conn, uid)
                if raw is None:
                    continue
                try:
                    item = _parse_to_source_item(raw)
                except Exception:
                    # One malformed email must not block every future run
                    logger.warning("Could not parse message UID %s", uid, exc_info=True)
                    continue
                items.append(item)
                keys.append(key)
                logger.info("Fetched item: %s", item.title)
        self._pending_keys = keys
        return items

    def count_unprocessed(self, since: datetime) -> int:
        """Return the number of unprocessed messages without fetching bodies."""
        with self._connect() as conn:
            return len(self._unprocessed(conn, since))

    def mark_processed(self) -> None:
        """Record every message returned by the last fetch() as processed."""
        if not self._pending_keys:
            return
        for key in self._pending_keys:
            self._db.merge(ProcessedEmail(message_key=key))
        self._db.commit()
        logger.info("Marked %d message(s) as processed", len(self._pending_keys))
        self._pending_keys = []

    # ── Private helpers ───────────────────────────────────────────────────

    @contextmanager
    def _connect(self) -> Iterator[imaplib.IMAP4]:
        """Yield a logged-in connection with the folder selected read-only."""
        host = self._cfg["host"]
        if not (host and self._cfg["username"] and self._cfg["password"]):
            raise RuntimeError(
                "IMAP is not configured. Set the server and username in Settings "
                "and IMAP_PASSWORD in your environment."
            )
        context = ssl.create_default_context()
        if self._cfg["security"] == "starttls":
            conn = imaplib.IMAP4(host, self._cfg["port"], timeout=TIMEOUT_SECONDS)
        else:
            conn = imaplib.IMAP4_SSL(
                host, self._cfg["port"], ssl_context=context, timeout=TIMEOUT_SECONDS
            )
        try:
            if self._cfg["security"] == "starttls":
                conn.starttls(ssl_context=context)
            conn.login(self._cfg["username"], self._cfg["password"])
            folder = self._cfg["folder"]
            status, _ = conn.select(_quote_folder(folder), readonly=True)
            if status != "OK":
                raise RuntimeError(f"IMAP folder {folder!r} could not be opened")
            yield conn
        finally:
            try:
                conn.logout()
            except (imaplib.IMAP4.error, OSError):
                logger.debug("IMAP logout failed", exc_info=True)

    def _unprocessed(self, conn, since: datetime) -> list[tuple[str, str]]:
        """Return (uid, message_key) for unprocessed messages received since *since*."""
        date = f"{since.day:02d}-{_MONTHS[since.month - 1]}-{since.year}"
        status, data = conn.uid("SEARCH", "SINCE", date)
        if status != "OK":
            raise RuntimeError("IMAP search failed")
        uids = data[0].decode().split() if data and data[0] else []
        logger.info("Found %d message(s) since %s", len(uids), date)

        found: dict[str, str] = {}  # message_key -> uid, dropping duplicate copies
        for i in range(0, len(uids), _HEADER_BATCH):
            batch = ",".join(uids[i : i + _HEADER_BATCH])
            status, data = conn.uid(
                "FETCH", batch, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM DATE SUBJECT)])"
            )
            if status != "OK":
                raise RuntimeError("IMAP header fetch failed")
            for uid, header in _parse_fetch(data):
                found.setdefault(_message_key(header), uid)

        keys = list(found)
        done: set[str] = set()
        for i in range(0, len(keys), _HEADER_BATCH):
            rows = self._db.query(ProcessedEmail.message_key).filter(
                ProcessedEmail.message_key.in_(keys[i : i + _HEADER_BATCH])
            )
            done.update(row.message_key for row in rows)
        return [(uid, key) for key, uid in found.items() if key not in done]

    def _fetch_message(self, conn, uid: str) -> bytes | None:
        """Fetch a full message without setting its \\Seen flag."""
        status, data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
        if status != "OK":
            raise RuntimeError(f"IMAP fetch failed for UID {uid}")
        # No literal means the message was removed since the search
        return next((part[1] for part in data if isinstance(part, tuple)), None)


# ── Module-level pure functions ───────────────────────────────────────────────


def _parse_fetch(data: list) -> Iterator[tuple[str, bytes]]:
    """Yield (uid, literal) pairs from an imaplib FETCH response.

    Servers may put the UID before the literal or after it.
    """
    for index, part in enumerate(data):
        if not isinstance(part, tuple):
            continue
        match = _UID.search(part[0])
        if not match and index + 1 < len(data) and isinstance(data[index + 1], bytes):
            match = _UID.search(data[index + 1])
        if match:
            yield match.group(1).decode(), part[1]


def _message_key(header: bytes) -> str:
    """Return a stable identity for a message: its Message-ID, else a header hash.

    UIDs are not used because they change when a message moves between folders.
    """
    message_id = email.message_from_bytes(header).get("Message-ID", "")
    message_id = str(message_id).strip()
    if message_id:
        return message_id[:1000]
    return "sha256:" + hashlib.sha256(header).hexdigest()


def _quote_folder(name: str) -> str:
    """Encode a folder name as quoted modified UTF-7 (RFC 3501 section 5.1.3)."""
    out: list[str] = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            raw = "".join(pending).encode("utf-16-be")
            out.append("&" + base64.b64encode(raw).decode().rstrip("=").replace("/", ",") + "-")
            pending.clear()

    for char in name:
        if 0x20 <= ord(char) <= 0x7E:
            flush()
            out.append("&-" if char == "&" else char)
        else:
            pending.append(char)
    flush()
    escaped = "".join(out).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _part_text(part: EmailMessage) -> str:
    try:
        return part.get_content()
    except (LookupError, ValueError):  # unknown or broken charset
        return (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")


def _parse_to_source_item(raw: bytes) -> SourceItem:
    """Turn a raw RFC 5322 message into a SourceItem."""
    message = email.message_from_bytes(raw, policy=policy.default)
    part = message.get_body(preferencelist=("plain", "html"))
    body = ""
    if part is not None:
        body = _part_text(part)
        if part.get_content_type() == "text/html":
            body = _strip_html(body)
    body = _clean_content(body.replace("\r\n", "\n"))
    date = message.get("Date")

    return SourceItem(
        title=str(message.get("Subject") or "(no subject)"),
        raw_content=body,
        source_type="imap",
        url=_extract_first_url(body),
        published_at=_parse_date_header(str(date) if date else None),
    )
