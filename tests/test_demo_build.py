"""The GitHub Pages demo (PLAN.md F-114) must stay in step with the template, and its
in-browser stand-in server must never reach the real app."""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _build_module():
    spec = importlib.util.spec_from_file_location("build_demo", ROOT / "scripts" / "build_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_demo_page_is_up_to_date():
    expected = _build_module().render()
    actual = (ROOT / "index.html").read_text(encoding="utf-8")
    assert actual == expected, "index.html is stale: run `python scripts/build_demo.py`"


def test_demo_page_loads_stand_in_before_app_and_uses_relative_paths():
    html = _build_module().render()
    assert html.index("static/js/demo-server.js") < html.index("static/js/app.js")
    assert 'src="/static/' not in html and 'href="/static/' not in html
    assert "data-dev-demo" in html


def test_real_app_never_loads_the_stand_in(client):
    page = client.get("/").data
    assert b"demo-server.js" not in page
