"""The packages beside the app that it can run without (out of the app
script with #314): ``sessions`` (projects), and the two browser bridges,
for the dashboards and for the recent projects.

Each is imported under a guard, and a flag says whether it is there: a
packaging problem then turns a feature off instead of stopping the app.
The script and the modules that open, save and restore projects read the
names from here, so that they agree on what is available.
"""
from __future__ import annotations

# Project save/share/resume (web/sessions/, on sys.path for the app). Guarded
# so a packaging hiccup disables Save/Load rather than breaking the app.
try:
    import sessions as _sessions
    _SESSIONS_OK = True
except Exception:  # pragma: no cover
    _sessions = None
    _SESSIONS_OK = False

# The dashboards bridge (web/dashboards_bridge/): a bidirectional component that
# reads the Dashboards island's localStorage back to Python (to fold into a
# saved project) and writes a restored registry back on resume. Guarded on its
# own — if it fails to load, Save/Load still works, just without dashboards.
try:
    from dashboards_bridge import sync_dashboards as _sync_dashboards
    _BRIDGE_OK = _SESSIONS_OK
except Exception:  # pragma: no cover
    _sync_dashboards = None
    _BRIDGE_OK = False

# Recent projects kept in this browser (web/recent_bridge/, #188): the Open…
# window lists them. Guarded like the dashboards bridge.
try:
    import recent_bridge as _recent
    _RECENT_OK = _SESSIONS_OK
except Exception:  # pragma: no cover
    _recent = None
    _RECENT_OK = False
