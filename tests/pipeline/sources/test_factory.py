"""Tests for choosing the mail source from settings."""

from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import set_db_config
from app.database import Base
from app.pipeline.sources.factory import build_source, get_mail_source
from app.pipeline.sources.gmail import GmailSource
from app.pipeline.sources.imap import ImapSource


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def token_path(tmp_path):
    path = tmp_path / "token.json"
    with patch("app.gmail_auth.TOKEN_PATH", path):
        yield path


def test_new_install_defaults_to_imap(db, token_path):
    assert get_mail_source(db) == "imap"
    assert isinstance(build_source(db), ImapSource)


def test_existing_gmail_install_stays_on_gmail(db, token_path):
    token_path.write_text("{}")
    assert isinstance(build_source(db), GmailSource)


def test_saved_setting_wins_over_token(db, token_path):
    token_path.write_text("{}")
    set_db_config(db, "mail.source", "imap")
    assert isinstance(build_source(db), ImapSource)
