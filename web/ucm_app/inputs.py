"""What the app script hands to the modules that draw or compute for it
(#313, after the second checkpoint of #305).

:class:`OpenLog` is the one record every view and most cached functions
need: the open log and the filter in force. It is held by the records that
say what one consumer needs beyond it (``guide.Run`` for the facts,
``organisation_ui.Inputs`` for that view). It is deliberately small: a
setting, a model or anything one view alone needs goes in that view's own
record, never here. A test holds its list of fields.

No Streamlit and no state: values handed over, nothing kept.
"""
from __future__ import annotations

from typing import Any, NamedTuple, Optional, Tuple


class OpenLog(NamedTuple):
    """The log the script has open, and the filter in force: what a view
    works on, and the arguments most cached functions are keyed on."""
    log_bytes: bytes
    log_kind: str
    #: How a table's columns are read (``None`` for an XES log).
    csv_columns: Any
    #: The log's identity: a hash of its bytes.
    log_hash: str
    log_name: Optional[str]
    #: The filter specification every view is mined from, as pairs.
    filter_spec: Tuple
