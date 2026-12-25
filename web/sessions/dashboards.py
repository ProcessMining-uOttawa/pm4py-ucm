"""Now in the library: :mod:`pm4py_ucm.project.dashboards` (#164).

This name stands for the same module, so the app, its tests and anything
that replaces one of its functions reach the one copy."""
import sys

from pm4py_ucm.project import dashboards

sys.modules[__name__] = dashboards
