"""Tests for ImapSource — fake IMAP connection, no live server."""

import re
from datetime import datetime, timezone
from email.message import EmailMessage
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import ProcessedEmail
from app.pipeline.sources.imap import (
    ImapSource,
    _message_key,
    _parse_fetch,
    _parse_to_source_item,
    _quote_folder,
)

_CFG = {
    "host": "imap.example.com",
    "port": 993,
    "security": "ssl",
    "username": "me@example.com",
    "password": "app-password",
    "folder": "Newsletters",
}
_SINCE = datetime(2024, 1, 5, tzinfo=timezone.utc)


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _raw(subject="Test", body="Hello https://example.com/a", message_id="<1@example.com>"):
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = "news@example.com"
    message["Date"] = "Mon, 08 Jan 2024 09:00:00 +0100"
    if message_id:
        message["Message-ID"] = message_id
    message.set_content(body)
    return message.as_bytes()


class FakeImap:
    """Just enough of imaplib.IMAP4_SSL for ImapSource."""

    def __init__(self, messages: dict[str, bytes]):
        self.messages = messages
        self.commands: list[tuple] = []
        self.selected: tuple | None = None
        self.logged_out = False

    def login(self, user, password):
        return "OK", []

    def select(self, folder, readonly=False):
        self.selected = (folder, readonly)
        return "OK", [b"1"]

    def logout(self):
        self.logged_out = True

    def uid(self, command, *args):
        self.commands.append((command, *args))
        if command == "SEARCH":
            return "OK", [" ".join(self.messages).encode()]
        uid_set, query = args
        data: list = []
        for uid in uid_set.split(","):
            raw = self.messages[uid]
            if "HEADER" in query:
                raw = re.split(rb"\r?\n\r?\n", raw)[0] + b"\n\n"
            data += [(f"1 (UID {uid} BODY[] {{{len(raw)}}}".encode(), raw), b")"]
        return "OK", data


def _source(db, fake, **overrides):
    patcher = patch("app.pipeline.sources.imap.imaplib.IMAP4_SSL", return_value=fake)
    patcher.start()
    return ImapSource(db=db, cfg={**_CFG, **overrides}), patcher


@pytest.fixture(autouse=True)
def stop_patches():
    yield
    patch.stopall()


def test_fetch_returns_items_read_only(db):
    fake = FakeImap({"7": _raw()})
    source, _ = _source(db, fake)

    [item] = source.fetch(_SINCE)

    assert item.title == "Test"
    assert item.source_type == "imap"
    assert item.url == "https://example.com/a"
    assert item.published_at == datetime(2024, 1, 8, 8, 0)
    assert fake.selected == ('"Newsletters"', True)
    assert fake.commands[0] == ("SEARCH", "SINCE", "05-Jan-2024")
    assert all("PEEK" in c[2] for c in fake.commands if c[0] == "FETCH")
    assert fake.logged_out


def test_emails_are_only_consumed_by_mark_processed(db):
    fake = FakeImap({"1": _raw()})
    source, _ = _source(db, fake)

    source.fetch(_SINCE)
    assert db.query(ProcessedEmail).count() == 0
    assert source.count_unprocessed(_SINCE) == 1

    source.mark_processed()
    source.mark_processed()
    assert db.query(ProcessedEmail).count() == 1
    assert source.count_unprocessed(_SINCE) == 0
    assert source.fetch(_SINCE) == []


def test_processed_email_is_recognised_under_a_new_uid(db):
    fake = FakeImap({"1": _raw()})
    source, _ = _source(db, fake)
    source.fetch(_SINCE)
    source.mark_processed()

    fake.messages = {"99": _raw()}
    assert source.fetch(_SINCE) == []


def test_duplicate_copies_are_fetched_once(db):
    source, _ = _source(db, FakeImap({"1": _raw(), "2": _raw()}))
    assert len(source.fetch(_SINCE)) == 1


def test_messages_without_message_id_are_tracked(db):
    fake = FakeImap({"1": _raw("A", message_id=None), "2": _raw("B", message_id=None)})
    source, _ = _source(db, fake)

    assert len(source.fetch(_SINCE)) == 2
    source.mark_processed()
    assert source.fetch(_SINCE) == []


def test_unparseable_message_is_skipped_and_not_marked(db):
    fake = FakeImap({"1": _raw(message_id="<bad@x>"), "2": _raw(message_id="<ok@x>")})
    source, _ = _source(db, fake)
    good = _parse_to_source_item(fake.messages["2"])

    with patch(
        "app.pipeline.sources.imap._parse_to_source_item", side_effect=[ValueError("bad"), good]
    ):
        assert len(source.fetch(_SINCE)) == 1
    source.mark_processed()

    assert [row.message_key for row in db.query(ProcessedEmail)] == ["<ok@x>"]


@pytest.mark.parametrize("missing", ["host", "username", "password"])
def test_missing_configuration_raises(db, missing):
    source = ImapSource(db=db, cfg={**_CFG, missing: ""})
    with pytest.raises(RuntimeError, match="not configured"):
        source.fetch(_SINCE)


def test_unknown_folder_raises_and_logs_out(db):
    fake = FakeImap({})
    fake.select = lambda folder, readonly=False: ("NO", [b"nope"])
    source, _ = _source(db, fake)

    with pytest.raises(RuntimeError, match="could not be opened"):
        source.fetch(_SINCE)
    assert fake.logged_out


def test_starttls_upgrades_before_login(db):
    calls = []
    fake = FakeImap({})
    fake.starttls = lambda ssl_context: calls.append("starttls")
    fake.login = lambda user, password: calls.append("login")
    with patch("app.pipeline.sources.imap.imaplib.IMAP4", return_value=fake):
        ImapSource(db=db, cfg={**_CFG, "security": "starttls", "port": 143}).fetch(_SINCE)

    assert calls == ["starttls", "login"]


def test_html_email_is_stripped():
    message = EmailMessage()
    message["Subject"] = "Héllo"
    message.set_content("<style>p {}</style><p>Body text</p>", subtype="html")

    item = _parse_to_source_item(message.as_bytes())

    assert item.title == "Héllo"
    assert item.raw_content == "Body text"


def test_plain_text_preferred_over_html():
    message = EmailMessage()
    message.set_content("Plain part")
    message.add_alternative("<p>HTML part</p>", subtype="html")

    assert _parse_to_source_item(message.as_bytes()).raw_content == "Plain part"


def test_unknown_charset_does_not_fail():
    raw = b'Subject: x\nContent-Type: text/plain; charset="nonsense"\n\nStill readable'
    assert _parse_to_source_item(raw).raw_content == "Still readable"


def test_parse_fetch_accepts_uid_after_literal():
    data = [(b"1 (BODY[] {3}", b"abc"), b" UID 42)"]
    assert list(_parse_fetch(data)) == [("42", b"abc")]


def test_message_key_uses_message_id():
    assert _message_key(b"Message-ID: <abc@x>\n\n") == "<abc@x>"


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Newsletters", '"Newsletters"'),
        ('My "news"', '"My \\"news\\""'),
        ("News & Views", '"News &- Views"'),
        ("Entwürfe", '"Entw&APw-rfe"'),
    ],
)
def test_quote_folder(name, expected):
    assert _quote_folder(name) == expected
