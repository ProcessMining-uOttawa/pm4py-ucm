"""The Rename activities… window (out of the app script with #312).

The script opens it with the log's activities; what it applies is the
session's ``rename_map_applied``. Nothing of the script is read, and
nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Dict

import pandas as pd
import streamlit as st

from ucm_app import guide_ui as _guideui
from ucm_app.logdata import _parse_rename_upload


# Activity-rename editor, shown in a modal so it does not crowd the rail and
# so edits only re-mine on "Apply" (re-mining on every keystroke is too slow).
# The committed map lives in ``st.session_state["rename_map_applied"]``.
@st.dialog("Rename activities", width="large")
def _rename_dialog(orig_acts, applied_map, seed_suffix):
    import json
    act_set = set(orig_acts)
    st.caption(
        "Relabel activities **before mining**. Applies to every view (Model, "
        "Scenarios, Family, Compare, Dashboards) and every export, including "
        "the exported log. Two activities given the same new name merge into "
        "one. Blank = unchanged. Edit the table, then click **Apply**.")
    up = st.file_uploader(
        "Load a mapping (optional)", type=["csv", "json"],
        key="rename_dialog_upload",
        help="CSV rows of `original,new` (an initial `original,new` or `old,new` "
             "header is skipped, ignoring case) or a JSON "
             "`{\"original\": \"new\"}` object. Only names that match an "
             "activity in the log are used. Seeds the table below.")
    seed = dict(applied_map)
    if up is not None:
        try:
            parsed = _parse_rename_upload(up)
        except Exception as exc:
            parsed = None
            st.error(
                "Could not read that mapping file. Expected a **JSON object** "
                "like `{\"Old activity\": \"New name\"}`, or a **CSV** with "
                f"rows `original,new`. Details: {exc}")
        if parsed is not None:
            matched = {k: v for k, v in parsed.items() if k in act_set}
            unmatched = sorted(k for k in parsed if k not in act_set)
            seed.update(matched)
            if unmatched:
                st.warning(
                    f"{len(unmatched)} name(s) in the file don't match any "
                    "activity in the log and were ignored — activity names "
                    "are **case-sensitive** and must match exactly. Ignored: "
                    + ", ".join(f"`{u}`" for u in unmatched[:15])
                    + (" …" if len(unmatched) > 15 else ""))
            elif not matched:
                st.info("The file contained no usable renames.")
    up_id = f"{up.name}:{up.size}" if up is not None else "none"
    seed_df = pd.DataFrame({
        "activity": list(orig_acts),
        "new name": [seed.get(a, "") for a in orig_acts]})
    # The editor lives in a form so that clicking Apply captures an in-progress
    # cell edit too — a plain button can miss a not-yet-committed edit, because
    # a data_editor only submits a cell when it loses focus. The form re-keys
    # on the upload id so a new upload re-seeds it.
    with st.form(f"rename_form::{seed_suffix}::{up_id}", border=False):
        edited = st.data_editor(
            seed_df, hide_index=True, width="stretch",
            disabled=["activity"],
            column_config={
                "new name": st.column_config.TextColumn(
                    "new name", default="")},
            key=f"rename_dialog_editor::{seed_suffix}::{up_id}")
        submitted = st.form_submit_button(
            "Apply", type="primary", width="stretch")
    # Build the map from the editor state, treating a cleared cell
    # (None / NaN / blank) as "no rename" so deleting a new name un-renames
    # that activity.
    new_map: Dict[str, str] = {}
    for _a, _n in zip(edited["activity"], edited["new name"]):
        if _n is None or (isinstance(_n, float) and pd.isna(_n)):
            _n = ""
        else:
            _n = str(_n).strip()
        if _n and _n != str(_a):
            new_map[str(_a)] = _n
    if submitted:
        st.session_state["rename_map_applied"] = new_map
        st.rerun()
    st.caption(
        f"**{len(new_map)}** activit{'y' if len(new_map) == 1 else 'ies'} "
        "currently mapped.")
    st.download_button(
        "⬇ Export mapping (JSON)",
        data=json.dumps(new_map, indent=2, ensure_ascii=False),
        file_name="activity_rename.json", mime="application/json",
        disabled=not new_map, width="stretch",
        help="The current map, in the same JSON format the loader accepts.")
    if st.button("Cancel", width="stretch"):
        st.rerun()
    _guideui.inline("rename", here="rename")
