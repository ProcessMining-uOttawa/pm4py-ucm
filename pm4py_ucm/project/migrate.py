"""Schema migrations (see ``docs/sessions.md`` §10).

Each migration is a tiny pure function ``dict -> dict`` that upgrades a
document from version ``n`` to ``n + 1``. ``migrate`` chains them up to
:data:`~pm4py_ucm.project.schema.SCHEMA_VERSION`. There are none: v1 (the V6 app)
is refused rather than migrated, see ``schema.UNSUPPORTED``. The machinery
stays so a later breaking change can be a one-line addition.
"""
from __future__ import annotations

from typing import Any, Callable, Dict

#: ``{from_version: fn}`` — ``fn`` returns the doc at ``from_version + 1`` and
#: must set ``doc["schema_version"]`` accordingly.
_MIGRATIONS: Dict[int, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}


def migrate(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Upgrade ``doc`` in place to the current schema version."""
    from .schema import SCHEMA_VERSION, ProjectError

    v = int(doc.get("schema_version", SCHEMA_VERSION))
    if v > SCHEMA_VERSION:
        # A newer file: we keep going (unknown keys are preserved on load).
        # Nothing is written into the document — it would be saved back out;
        # the caller reads ``ProjectDoc.from_newer_app`` to warn the user
        # their app may be behind.
        return doc
    while v < SCHEMA_VERSION:
        fn = _MIGRATIONS.get(v)
        if fn is None:
            raise ProjectError(
                f"No migration from schema v{v} to v{v + 1}.")
        doc = fn(doc)
        v = int(doc.get("schema_version", v + 1))
    return doc
