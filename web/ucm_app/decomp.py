"""The Decomposition setting of the rail and its *Custom* window (#193).

Pure helpers — no Streamlit — so the spec building, the project restore and
the preview are tested without the app:

* the rail's choices (off · auto · two pre-sets · Custom) and the spec each
  one yields (:func:`candidate`), in the cache-friendly tuple form the
  mining functions take;
* the committed Custom values and operator rules, kept in plain session keys
  that no widget owns (the window edits drafts of them, see
  :mod:`ucm_app.windows`);
* :func:`restore`, which maps a saved project's spec back onto those keys;
* :func:`outline_svg` / :func:`summary`, the window's preview of the maps.

The four operator rules (``on_root_sequence`` … ``on_loop``) left the app:
they are always on unless a loaded project turned one off, which is honoured
(and named in the rail and the window). The API keeps them.
"""
from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Mapping, MutableMapping, Optional, Tuple

AUTO_DIM = "auto"          # pm4py_ucm…decomposition.AUTO_DIM (no import)
BALANCE = 0.2

#: Fixed-dimension pre-sets: (max_leaves_per_map, min_leaves_to_decompose).
PRESETS: Dict[str, Tuple[int, int]] = {
    "Pre-set: Max=8/Min=4": (8, 4),
    "Pre-set: Max=6/Min=3": (6, 3),
}
OPTIONS: List[str] = ["off", "auto"] + list(PRESETS) + ["Custom"]

#: The operator rules, and how the rail names a rule that is off.
OPS: Tuple[str, ...] = ("on_root_sequence", "on_parallel",
                        "on_alternative", "on_loop")
OP_WORDS = {"on_root_sequence": "the top-level steps",
            "on_parallel": "parallel branches",
            "on_alternative": "choice branches",
            "on_loop": "loops"}

#: The committed Custom values (plain session keys) and their defaults.
MX, MN, BR = "decomp_custom_mx", "decomp_custom_mn", "decomp_custom_br"
CUSTOM_DEFAULTS: Dict[str, Any] = {MX: 8, MN: 4, BR: BALANCE}
#: Every setting the window edits (drafts are seeded for all of them).
WINDOW_DEFAULTS: Dict[str, Any] = {
    **CUSTOM_DEFAULTS, **{f"decomp_{k}": True for k in OPS}}

_KEEP = "_keep::"


def _get(state: Mapping[str, Any], key: str, default: Any) -> Any:
    if key in state:
        return state[key]
    return state.get(_KEEP + key, default)


def _set(state: MutableMapping[str, Any], key: str, value: Any) -> None:
    state[key] = value
    state[_KEEP + key] = value


def ops(state: Mapping[str, Any]) -> Dict[str, bool]:
    """The operator rules in force (all on unless a project said otherwise)."""
    return {k: bool(_get(state, f"decomp_{k}", True)) for k in OPS}


def ops_off(state: Mapping[str, Any]) -> List[str]:
    return [k for k, on in ops(state).items() if not on]


def custom_dims(state: Mapping[str, Any]) -> Dict[str, Any]:
    return {"max_leaves_per_map": int(_get(state, MX, 8)),
            "min_leaves_to_decompose": int(_get(state, MN, 4)),
            "balance_ratio": float(_get(state, BR, BALANCE))}


def dims_for(choice: str, state: Mapping[str, Any]) -> Dict[str, Any]:
    if choice == "Custom":
        return custom_dims(state)
    if choice in PRESETS:
        mx, mn = PRESETS[choice]
        return {"max_leaves_per_map": mx, "min_leaves_to_decompose": mn,
                "balance_ratio": BALANCE}
    return {"max_leaves_per_map": AUTO_DIM,
            "min_leaves_to_decompose": AUTO_DIM, "balance_ratio": BALANCE}


def spec_of(rules: Mapping[str, bool], dims: Mapping[str, Any]) -> Tuple:
    return tuple(sorted({**rules, **dims}.items()))


def candidate(state: Mapping[str, Any], choice: str) -> Any:
    """The spec the rail's current choice asks for: ``"off"`` or a sorted
    tuple of (key, value) pairs (hashable, for the mining caches)."""
    if choice == "off":
        return "off"
    return spec_of(ops(state), dims_for(choice, state))


def restore(state: MutableMapping[str, Any], spec: Any) -> str:
    """Apply a saved project's ``decomposition`` value to the session.

    Sets ``applied_decomp`` and the operator rules, commits the Custom values
    when they are not auto or a pre-set, and returns the rail's choice (the
    caller writes it to the selectbox key).
    """
    if spec in (None, "off", "") or not spec:
        state["applied_decomp"] = "off"
        return "off"
    dd = {str(k): v for k, v in (tuple(p) for p in spec)}
    state["applied_decomp"] = tuple(sorted(dd.items()))
    for k in OPS:
        _set(state, f"decomp_{k}", bool(dd.get(k, True)))
    mx = dd.get("max_leaves_per_map")
    mn = dd.get("min_leaves_to_decompose")
    br = dd.get("balance_ratio", BALANCE)
    if mx == AUTO_DIM or mn == AUTO_DIM:
        return "auto"
    for label, (pmx, pmn) in PRESETS.items():
        if (mx, mn, br) == (pmx, pmn, BALANCE):
            return label
    if isinstance(mx, int):
        _set(state, MX, int(mx))
    if isinstance(mn, int):
        _set(state, MN, int(mn))
    try:
        _set(state, BR, float(br))
    except (TypeError, ValueError):
        pass
    return "Custom"


# ---------------------------------------------------------------------------
# The window's preview
# ---------------------------------------------------------------------------

def summary(outline: Optional[List[Dict[str, Any]]]) -> str:
    """One line: *Root map + 5 plug-ins · largest 8 activities · 2 levels*."""
    if not outline:
        return "No map to preview."
    n = len(outline) - 1
    big = max(o["activities"] for o in outline)
    if n == 0:
        return (f"One map, nothing cut off · {big} "
                f"activit{'y' if big == 1 else 'ies'}")
    levels = max(o["depth"] for o in outline)
    return (f"Root map + {n} plug-in{'s' if n != 1 else ''} · largest "
            f"{big} activit{'y' if big == 1 else 'ies'} · {levels} "
            f"level{'s' if levels != 1 else ''}")


def _ems(text: str) -> float:
    """Rough width in average letters: capitals and digits are wider."""
    return sum(1.3 if (c.isupper() or c.isdigit() or c in "MW_") else 1.0
               for c in text)


def _short(name: str, room: int) -> str:
    """``name`` cut to about ``room`` average letters, with an ellipsis."""
    if _ems(name) <= room:
        return name
    cut = name
    while cut and _ems(cut) > room - 1:
        cut = cut[:-1]
    return (cut or name[:1]) + "…"


def outline_svg(outline: List[Dict[str, Any]], *,
                max_columns: int = 14,
                min_width: int = 640) -> Optional[str]:
    """The map tree as an SVG: one box per map (*name · activities*), the
    largest map(s) tinted. ``None`` when it is too wide to read (more than
    ``max_columns`` maps side by side); show :func:`outline_lines` then.

    The canvas is at least ``min_width`` wide with the tree centred in it,
    so a narrow tree (one map per level) shown at the window's width keeps
    the box size of a wide one instead of being blown up."""
    if not outline:
        return None
    kids: Dict[int, List[int]] = {i: [] for i in range(len(outline))}
    for i, o in enumerate(outline):
        if o["parent"] is not None:
            kids[o["parent"]].append(i)
    leaves = [i for i in kids if not kids[i]]
    if len(leaves) > max_columns:
        return None
    # Tidy enough: leaves in pre-order get consecutive columns, a parent
    # sits over the middle of its children.
    x: Dict[int, float] = {}
    col = 0

    def place(i: int) -> float:
        nonlocal col
        if not kids[i]:
            x[i] = col
            col += 1
        else:
            xs = [place(c) for c in kids[i]]
            x[i] = (xs[0] + xs[-1]) / 2
        return x[i]

    place(0)
    bw, bh, gx, gy, pad = 132, 30, 14, 34, 10
    depth = max(o["depth"] for o in outline)
    w = int(col * (bw + gx) - gx + 2 * pad)
    shift = max(0.0, (min_width - w) / 2)
    w = max(w, min_width)
    h = int((depth + 1) * (bh + gy) - gy + 2 * pad + 16)
    big = max(o["activities"] for o in outline)

    def cx(i: int) -> float:
        return shift + pad + x[i] * (bw + gx) + bw / 2

    def top(i: int) -> float:
        return pad + outline[i]["depth"] * (bh + gy)

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" '
             f'height="{h}" viewBox="0 0 {w} {h}" font-family="sans-serif">',
             f'<rect width="{w}" height="{h}" rx="8" fill="#fbfaf7"/>']
    for i, o in enumerate(outline):
        if o["parent"] is not None:
            p = o["parent"]
            parts.append(
                f'<line x1="{cx(p):.1f}" y1="{top(p) + bh:.1f}" '
                f'x2="{cx(i):.1f}" y2="{top(i):.1f}" stroke="#9a968c" '
                'stroke-width="1.2"/>')
    for i, o in enumerate(outline):
        name = "Root map" if o["parent"] is None else o["name"]
        tail = f" · {o['activities']}"
        label = _short(name, 21 - len(tail)) + tail
        hot = o["activities"] == big and len(outline) > 1
        fill, stroke = ("#fde3df", "#d9534f") if hot else ("#ffffff", "#444")
        parts.append(
            f'<g><title>{escape(name)}: {o["activities"]} activities on the '
            f'map, {o["stubs"]} plug-in(s)</title>'
            f'<rect x="{cx(i) - bw / 2:.1f}" y="{top(i):.1f}" width="{bw}" '
            f'height="{bh}" rx="5" fill="{fill}" stroke="{stroke}"/>'
            f'<text x="{cx(i):.1f}" y="{top(i) + bh / 2 + 4:.1f}" '
            f'font-size="11" text-anchor="middle" fill="#222">'
            f'{escape(label)}</text></g>')
    parts.append(f'<text x="{w - pad}" y="{h - 6}" font-size="9" '
                 'text-anchor="end" fill="#777">· n = activities on the '
                 'map</text></svg>')
    return "".join(parts)


def svg_width(svg: str) -> int:
    """The width of an :func:`outline_svg` drawing, in pixels."""
    import re
    m = re.search(r'width="(\d+)"', svg or "")
    return int(m.group(1)) if m else 0


def outline_lines(outline: List[Dict[str, Any]]) -> str:
    """The map tree as an indented Markdown list (for wide trees)."""
    return "\n".join(
        "  " * o["depth"] + "- "
        + ("**Root map**" if o["parent"] is None else o["name"])
        + f" · {o['activities']}" for o in outline)


def open_window(state: MutableMapping[str, Any],
                revert_to: str = "Custom") -> None:
    """Ask for the Custom decomposition window: seed its drafts, keep
    the choice to go back to on Cancel, and set the flag the script
    opens the window from. ``state`` is the session."""
    from ucm_app import windows as _win
    state["_decomp_revert"] = revert_to
    _win.open_drafts(state, "decomp", WINDOW_DEFAULTS)
    state["_decomp_requested"] = True
