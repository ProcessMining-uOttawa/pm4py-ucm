"""Names from a log are text in every picture: never markup, nor a link."""
from __future__ import annotations

import shutil
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

import pm4py_ucm

needs_dot = pytest.mark.skipif(shutil.which("dot") is None,
                               reason="Graphviz is not installed")

LINK = ('<<TABLE HREF="https://example.invalid/x"><TR><TD>u</TD></TR>'
        '</TABLE>>')
NAMES = [LINK, "<b>bold</b>", "<script>alert(1)</script>", r"a\Nb\l", "<>",
         'q" onload="x', "a & b < c", "<img src=x>"]


def _log(activity="Do", role="Clerk", site="A"):
    rows = []
    for c in range(8):
        for i, act in enumerate(("In", activity, "Out")):
            rows.append({
                "case:concept:name": str(c), "concept:name": act,
                "time:timestamp": pd.Timestamp("2024-01-01", tz="UTC")
                + pd.Timedelta(hours=c * 30 + i),
                "org:role": role, "case:site": site if c % 2 else "B"})
    return pd.DataFrame(rows)


def _texts(svg):
    return "".join("".join(t.itertext()) for t in ET.fromstring(svg).iter(
        "{http://www.w3.org/2000/svg}text"))


@needs_dot
@pytest.mark.parametrize("style", ["bpmn", "ucm"])
@pytest.mark.parametrize("where", ["activity", "role", "site"])
def test_a_name_is_drawn_as_text(tmp_path, where, style):
    pytest.importorskip("mcp")
    from pm4py_ucm.mcp.exports import checked_svg
    for name in NAMES:
        log = _log(**{where: name})
        params = {"resource_attribute": "org:role"}
        ucm = (pm4py_ucm.discover_ucm_by_attribute(
            log, "case:site", parameters=params) if where == "site"
            else pm4py_ucm.discover_ucm_inductive(log, parameters=params))
        file = tmp_path / "m.svg"
        pm4py_ucm.save_vis_ucm(ucm, str(file), style=style)
        svg = file.read_bytes()
        checked_svg(svg)
        # Written in full, whatever the wrapping of the lines.
        assert "".join(name.split()) in "".join(
            _texts(svg).replace("\xa0", " ").split()), name


@pytest.mark.parametrize("inside", [
    "<script>x</script>", "<foreignObject/>", '<g onclick="x"/>',
    '<a href="https://example.invalid"/>', '<image href="data:image/png,x"/>',
    '<a xlink:href="javascript:x"/>', '<use href="other.svg#a"/>',
    "<style>@import 'x.css';</style>", '<g style="fill:url(//x.invalid)"/>',
    r"<style>a{b:\75rl(x)}</style>", '<g fill="url( &quot;http://x&quot; )"/>',
    '<animate attributeName="href" to="x"/>', "<set/>",
    '<x:div xmlns:x="http://www.w3.org/1999/xhtml"/>',
    '<a xml:base="https://example.invalid/p.svg" xlink:href="#m"/>',
    '<a xlink:href="#elsewhere"/>', "<style>body{display:none}</style>",
    "<style>text:target{fill:red} *{opacity:0}</style>", "<?run it?>"])
def test_what_runs_or_reaches_out_is_refused(inside):
    pytest.importorskip("mcp")
    from pm4py_ucm.mcp.exports import checked_svg
    page = ('<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:xlink="http://www.w3.org/1999/xlink">%s</svg>')
    checked_svg((page % '<a xlink:href="#m"><g id="m" fill="url(#g)"/></a>'
                        "<style>text:target{fill:red}</style>").encode())
    with pytest.raises(ValueError, match="would hold"):
        checked_svg((page % inside).encode())


@pytest.mark.parametrize("before", [
    '<?xml-stylesheet type="text/css" href="https://example.invalid/s.css"?>',
    '<!DOCTYPE svg SYSTEM "https://example.invalid/x.dtd">',
    '<!DOCTYPE svg [<!ENTITY a "b">]>'])
def test_nothing_stands_before_the_drawing(before):
    pytest.importorskip("mcp")
    from pm4py_ucm.mcp.exports import checked_svg
    page = '<svg xmlns="http://www.w3.org/2000/svg"><text>%s</text></svg>'
    said = "see https://example.invalid (a\\b), &lt;?xml-stylesheet?&gt;"
    checked_svg(('<?xml version="1.0" encoding="UTF-8"?>\n'
                 + page % said).encode())
    with pytest.raises(ValueError, match="would hold"):
        checked_svg((before + page % said).encode())
