"""The primary deployment path serves the **V7** app — the code lives in
``streamlit_app_v7.py`` (the view bar, the rail of windows, Next steps and
the in-app tutorial; ``ucm_app/`` holds its modules).

This shim keeps the primary Streamlit Cloud deployment
(https://pm4py-ucm.streamlit.app/, whose *Main file path* setting says
``web/streamlit_app.py``) on the latest code without touching its
configuration. It moved from V6 to V7 at the 0.10.0 cut-over. V6, V5, V3
and V2 are still present and are **deprecated** (see ``web/README.md``);
V4/V1 remain in git history. Note: ``streamlit_app_v2.py`` is NOT a shim —
it is the V2 scenarios app itself.
"""
from pathlib import Path
import runpy

runpy.run_path(
    str(Path(__file__).with_name("streamlit_app_v7.py")),
    run_name="__main__",
)
