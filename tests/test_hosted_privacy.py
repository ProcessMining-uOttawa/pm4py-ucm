"""What a shared deployment does with an uploaded log.

Every ``st.cache_data`` of the web app keeps the uploaded log (in its key)
and what was computed from it, in the server's memory and for every
visitor. On the public deployment that must end: each cache carries the
shared expiry, and the windows that take a log say where it goes.
"""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parent.parent / "web" / "ucm_app"


def _hosting():
    spec = importlib.util.spec_from_file_location(
        "_ucm_hosting_under_test", PKG / "hosting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _hosting()


def _cache_decorators():
    for path in sorted(PKG.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if "cache_data" in ast.unparse(dec) \
                        or "cache_resource" in ast.unparse(dec):
                    yield path.name, node.name, dec


def test_every_cache_of_the_app_expires_with_the_shared_ttl():
    found = list(_cache_decorators())
    assert len(found) > 50                     # the scan sees the caches
    without = [
        f"{mod}:{fn}" for mod, fn, dec in found
        if not (isinstance(dec, ast.Call) and any(
            kw.arg == "ttl" and ast.unparse(kw.value) == "_CACHE_TTL"
            for kw in dec.keywords))]
    assert without == []


@pytest.mark.parametrize("env, hosted, minutes", [
    ({}, False, None),                    # one's own machine: kept
    ({}, True, 120),                      # the public deployment: 2 hours
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "30"}, False, 30),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "30"}, True, 30),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "0"}, False, None),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": " 1.5 "}, False, 1.5),
    # An unreadable value never turns the public deployment's expiry off.
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "soon"}, True, 120),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "-5"}, True, 120),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "nan"}, True, 120),
    # Infinity is "never" spelled as a number: refused like any nonsense
    # (rc3 review; float() accepts both spellings).
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "Infinity"}, True, 120),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "1e999"}, True, 120),
    ({"PM4PY_UCM_CACHE_TTL_MINUTES": "soon"}, False, None),
])
def test_cache_expiry_by_deployment_and_setting(env, hosted, minutes):
    assert C._cache_ttl_minutes(env, hosted) == minutes


def test_the_ttl_handed_to_streamlit_is_in_seconds():
    assert C._CACHE_TTL == (None if C._CACHE_TTL_MINUTES is None
                            else C._CACHE_TTL_MINUTES * 60)


def test_the_public_app_says_where_the_log_goes_and_how_long_it_stays():
    note = C._upload_privacy_note(True, 120)
    assert "leaves your computer" in note
    assert "United States" in note
    assert "expires after 2 hours" in note
    assert "own machine" in note and "docs/privacy.md" in note


def test_a_server_of_ones_own_with_an_expiry_says_so():
    note = C._upload_privacy_note(False, 90)
    assert "sent to the server" in note
    assert "expires after 90 minutes" in note


def test_a_local_run_does_not_claim_an_expiry_it_does_not_have():
    note = C._upload_privacy_note(False, None)
    assert "stays on the machine" in note
    assert "expires" not in note


@pytest.mark.parametrize("minutes, text", [
    (120, "2 hours"), (60, "1 hour"), (90, "90 minutes"), (1, "1 minute"),
    (1.5, "1.5 minutes"),
])
def test_minutes_text(minutes, text):
    assert C._minutes_text(minutes) == text


def test_each_window_that_takes_a_log_shows_the_note():
    # The Open window and its steps are projects_ui.py since #314.
    src = (PKG / "projects_ui.py").read_text(encoding="utf-8")
    for uploader_key in ('key=f"open_upload::', 'key="open_wide_upload"',
                         'key=f"open_proj_log::'):
        after = src[src.index(uploader_key):]
        assert "_privacy_note()" in after[:900], uploader_key
