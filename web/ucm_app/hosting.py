"""Where the app runs, and what that means for an uploaded log.

No Streamlit import: the cache expiry and the upload notice are plain
functions, tested headless (``tests/test_hosted_privacy.py``).
"""
from __future__ import annotations

import math
import os


def _running_on_streamlit_cloud() -> bool:
    """Best-effort detection of Streamlit Community Cloud.

    Community Cloud sets ``HOSTNAME`` to something like
    ``streamlit-abc123`` and runs apps from ``/mount/src/…``. Either
    fingerprint alone is enough; both being absent means we're on
    someone's laptop / private VM."""
    if os.environ.get("HOSTNAME", "").startswith("streamlit"):
        return True
    return os.path.isdir("/mount/src")


#: How long the public deployment keeps what it computed from a log.
_HOSTED_CACHE_MINUTES = 120

#: The environment variable that sets the expiry on any deployment, in
#: minutes; ``0`` means never (a single-user machine).
_CACHE_TTL_ENV = "PM4PY_UCM_CACHE_TTL_MINUTES"


def _cache_ttl_minutes(environ=None, hosted=None):
    """Minutes after which a cached result expires, or ``None`` for never.

    Every ``st.cache_data`` of the app holds the uploaded log's bytes (as
    part of its key) and what was derived from them, in the server's
    memory, for every visitor. On a machine of one's own that is the
    point. On a shared server it is somebody's data kept with no end, so
    the public deployment expires it; a team's own server sets the
    variable. An unreadable value falls back to the deployment's default
    rather than to "never"."""
    environ = os.environ if environ is None else environ
    hosted = _running_on_streamlit_cloud() if hosted is None else hosted
    default = _HOSTED_CACHE_MINUTES if hosted else None
    raw = str(environ.get(_CACHE_TTL_ENV, "")).strip()
    if not raw:
        return default
    try:
        minutes = float(raw)
    except ValueError:
        return default
    if not math.isfinite(minutes) or minutes < 0:   # NaN, inf, negative
        return default
    return minutes or None


_CACHE_TTL_MINUTES = _cache_ttl_minutes()
#: The ``ttl`` of every ``st.cache_data`` in the app, in seconds.
_CACHE_TTL = None if _CACHE_TTL_MINUTES is None else _CACHE_TTL_MINUTES * 60


def _minutes_text(minutes) -> str:
    """``120`` -> ``2 hours``, ``90`` -> ``90 minutes``."""
    if minutes >= 60 and float(minutes) % 60 == 0:
        hours = int(minutes // 60)
        return f"{hours} hour{'s' if hours != 1 else ''}"
    shown = int(minutes) if float(minutes).is_integer() else round(minutes, 1)
    return f"{shown} minute{'s' if shown != 1 else ''}"


# On `next` until 0.10 is released, as the guide's link to the same page.
_RUN_LOCALLY_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                    "blob/next/web/README.md")
_PRIVACY_DOC_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                    "blob/next/docs/privacy.md")


def _upload_privacy_note(hosted: bool, ttl_minutes) -> str:
    """What happens to an uploaded log, said where it is uploaded."""
    kept = ("It is held in the server's memory, and in temporary files "
            "deleted as soon as they are read; it is not stored or sent "
            "anywhere else")
    if ttl_minutes is not None:
        kept += (f"; what is computed from it expires after "
                 f"{_minutes_text(ttl_minutes)}")
    if hosted:
        return (
            "**Your log leaves your computer.** This public app runs on "
            "Streamlit Community Cloud, in the United States. " + kept + ". "
            "For personal or confidential data, run the app on your own "
            f"machine ([how]({_RUN_LOCALLY_URL})), or upload a log that is "
            f"already pseudonymised ([how]({_PRIVACY_DOC_URL})).")
    if ttl_minutes is not None:
        return ("Your log is sent to the server this app runs on. " + kept
                + f". [Sharing without names]({_PRIVACY_DOC_URL}).")
    return ("Your log stays on the machine this app runs on. Before "
            f"sharing results, see [pseudonymising]({_PRIVACY_DOC_URL}).")
