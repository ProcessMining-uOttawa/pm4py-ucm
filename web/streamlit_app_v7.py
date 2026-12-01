"""PM4Py-UCM web app **V7** — entry point (in development, issue #195).

    streamlit run web/streamlit_app_v7.py

A thin launcher: Streamlit re-executes the main script on every rerun, so
this file runs ``ucm_app/app.py`` as a script each time (``runpy``), while the
helper modules of the ``ucm_app`` package are imported once and cached like
any module. The second deployment, which follows the ``next`` branch, uses
this file as its main file.
"""
from pathlib import Path
import runpy
import sys

_WEB = Path(__file__).resolve().parent
if str(_WEB) not in sys.path:
    sys.path.insert(0, str(_WEB))

runpy.run_path(str(_WEB / "ucm_app" / "app.py"), run_name="__main__")
