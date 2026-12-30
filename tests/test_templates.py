"""Guards against htmx 2 syntax, which htmx 4 silently ignores."""

from pathlib import Path

import pytest

TEMPLATES = sorted((Path(__file__).parent.parent / "templates").rglob("*.html"))
REMOVED_HTMX_2_SYNTAX = ("hx-disabled-elt", "after-request", "detail.successful", "hx-ext=")


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.name)
def test_no_htmx_2_syntax(path):
    html = path.read_text()
    assert [s for s in REMOVED_HTMX_2_SYNTAX if s in html] == []
