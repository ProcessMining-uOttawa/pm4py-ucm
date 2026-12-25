"""Now in the library: :mod:`pm4py_ucm.project.privacy` (#164).

This name stands for the same module, so the app, its tests and anything
that replaces one of its functions reach the one copy."""
import sys

from pm4py_ucm.project import privacy

sys.modules[__name__] = privacy
