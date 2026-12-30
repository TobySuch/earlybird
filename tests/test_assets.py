import os

import pytest

from app import assets
from app.routers import auth, ui


@pytest.fixture
def static_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "STATIC_DIR", tmp_path)
    return tmp_path


def test_url_changes_when_content_changes(static_dir):
    asset = static_dir / "app.js"
    asset.write_text("old")
    os.utime(asset, ns=(1_000, 1_000))
    before = assets.asset_url("app.js")

    asset.write_text("new")
    os.utime(asset, ns=(2_000, 2_000))

    assert before.startswith("/static/app.js?v=")
    assert assets.asset_url("app.js") != before


def test_missing_file_gets_unversioned_url(static_dir):
    assert assets.asset_url("nope.js") == "/static/nope.js"


@pytest.mark.parametrize("router", [ui, auth])
def test_base_template_links_versioned_assets(static_dir, router):
    names = ("css/main.css", "js/htmx.min.js", "js/alpine.min.js")
    for name in names:
        (static_dir / name).parent.mkdir(exist_ok=True)
        (static_dir / name).write_text(name)

    html = router.templates.env.get_template("base.html").render()

    for name in names:
        assert assets.asset_url(name) in html
