# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file adapts code of PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06, github.com/process-intelligence-
# solutions/pm4py), pm4py/algo/discovery/inductive/algorithm.py (apply) and discovery.py
#   (discover_process_tree_inductive)
# which carries this notice (reproduced verbatim):
#
#   PM4Py – A Process Mining Library for Python
#   Copyright (C) 2026 Process Intelligence Solutions GmbH
#
#   This program is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with this program.  If not, see this software project's root or
#   visit <https://www.gnu.org/licenses/>.
#
#   Website: https://processintelligence.solutions
#   Contact: info@processintelligence.solutions
#
# (pm4py/discovery.py carries the same notice, with the contact line
# "Contact: contact@processintelligence.solutions".)
#
# Modified for pm4py-ucm on 2026-12-16 (see THIRD_PARTY_NOTICES.md):
#   kept the parameter handling, variant choice, folding and sorting of the two
#   entry points; added the version gate, the fallbacks to PM4Py and the
#   check for missing labels.
"""
Entry points of the fast inductive miner.

:func:`apply` mirrors :func:`pm4py.algo.discovery.inductive.algorithm.apply`
and :func:`discover_process_tree_inductive` mirrors
:func:`pm4py.discover_process_tree_inductive`: same parameters, same
process tree (folded and sorted). They fall back to PM4Py's own miner, with
the same arguments, when the fast miner does not apply:

* the installed PM4Py is not one of :data:`TESTED_PM4PY_VERSIONS` (the fast
  miner extends PM4Py's internal classes, which may change between
  releases; a warning says so);
* the input is a directly-follows graph (IMd);
* multiprocessing is requested (PM4Py's parallel candidate search may pick
  a different activity than its sequential search; the fast miner is always
  sequential).
"""

import warnings
from collections import Counter
from enum import Enum
from typing import Any, Dict, Optional, Union

import pandas as pd
from pm4py import util as pmutil
from pm4py.algo.discovery.inductive import algorithm as pm4py_inductive
from pm4py.algo.discovery.inductive.algorithm import Variants as Variants
from pm4py.objects.dfg.obj import DFG
from pm4py.objects.log.obj import EventLog
from pm4py.objects.process_tree.obj import ProcessTree
from pm4py.objects.process_tree.utils import generic as pt_util
from pm4py.objects.process_tree.utils.generic import tree_sort
from pm4py.util import constants, exec_utils
from pm4py.util import xes_constants as xes_util
from pm4py.util.compression import util as comut

from . import TESTED_PM4PY_VERSIONS as TESTED_PM4PY_VERSIONS


class Parameters(Enum):
    ACTIVITY_KEY = constants.PARAMETER_CONSTANT_ACTIVITY_KEY
    TIMESTAMP_KEY = constants.PARAMETER_CONSTANT_TIMESTAMP_KEY
    CASE_ID_KEY = constants.PARAMETER_CONSTANT_CASEID_KEY
    MULTIPROCESSING = "multiprocessing"


def pm4py_version() -> str:
    """
    The installed PM4Py release.
    """
    import pm4py

    return str(getattr(pm4py, "__version__", ""))


def is_supported(version: Optional[str] = None) -> bool:
    """
    Tells whether the fast miner was checked on a PM4Py release.

    :param version: a PM4Py release (default: the installed one)
    :rtype: ``bool``
    """
    if version is None:
        version = pm4py_version()
    return version in TESTED_PM4PY_VERSIONS


def _warn_unsupported() -> None:
    warnings.warn(
        f"The fast inductive miner was not checked on PM4Py "
        f"{pm4py_version()} (checked: {', '.join(TESTED_PM4PY_VERSIONS)}); "
        "PM4Py's own inductive miner is used instead.",
        stacklevel=3,
    )


def apply(
    obj: Union[EventLog, pd.DataFrame, DFG, Counter],
    parameters: Optional[Dict[Any, Any]] = None,
    variant: Variants = Variants.IM,
) -> ProcessTree:
    """
    Discovers a process tree with the inductive miner (IM or IMf).

    :param obj: event log, dataframe, or variant-compressed log (``Counter``
        of trace tuples); a directly-follows graph goes to PM4Py's IMd
    :param parameters: as for PM4Py's inductive miner (activity, timestamp
        and case id keys, ``noise_threshold``, ``multiprocessing``,
        ``disable_fallthroughs``, ``disable_strict_sequence_cut``)
    :param variant: ``Variants.IM`` or ``Variants.IMf``
    :rtype: ``ProcessTree``
    """
    if parameters is None:
        parameters = {}
    multiprocessing = exec_utils.get_param_value(
        Parameters.MULTIPROCESSING,
        parameters,
        constants.ENABLE_MULTIPROCESSING_DEFAULT,
    )
    if not isinstance(variant, Variants):
        raise ValueError(f"Unknown inductive variant: {variant!r}")
    supported = is_supported()
    if not supported:
        _warn_unsupported()
    if (
        type(obj) is DFG
        or multiprocessing
        or not supported
        or variant is Variants.IMd
    ):
        if isinstance(obj, Counter):
            # PM4Py 2.7.23.17 tests type(obj) against a typing alias and
            # otherwise accesses obj.loc. Use its native weighted-log API.
            if variant is Variants.IMd:
                raise ValueError("For IMd, pass a DFG instead of a Counter.")
            from pm4py.algo.discovery.inductive.dtypes.im_ds import (
                IMDataStructureUVCL,
            )
            from pm4py.algo.discovery.inductive.variants.im import (
                IMUVCL as StockIM,
            )
            from pm4py.algo.discovery.inductive.variants.imf import (
                IMFUVCL as StockIMF,
            )

            stock = StockIMF if variant is Variants.IMf else StockIM
            tree = stock(parameters).apply(
                IMDataStructureUVCL(obj), parameters
            )
            tree = pt_util.fold(tree)
            tree_sort(tree)
            return tree
        return pm4py_inductive.apply(
            obj, parameters=parameters, variant=variant
        )

    from .dfg import im_data_structure
    from .variants import IMFUVCL, IMUVCL

    if isinstance(obj, Counter):
        uvcl = obj
    else:
        ack = exec_utils.get_param_value(
            Parameters.ACTIVITY_KEY, parameters, xes_util.DEFAULT_NAME_KEY
        )
        tk = exec_utils.get_param_value(
            Parameters.TIMESTAMP_KEY,
            parameters,
            xes_util.DEFAULT_TIMESTAMP_KEY,
        )
        cidk = exec_utils.get_param_value(
            Parameters.CASE_ID_KEY,
            parameters,
            pmutil.constants.CASE_CONCEPT_NAME,
        )
        uvcl = comut.get_variants(
            comut.project_univariate(
                obj, key=ack, df_glue=cidk, df_sorting_criterion_key=tk
            )
        )
    # Missing labels cannot be ordered reliably. A non-reflexive label
    # such as NaN would also defeat equality-based component searches.
    for trace in uvcl:
        for label in trace:
            if label is None or label is pd.NA or label != label:
                raise ValueError("Missing activity label in the event log")
    miner_parameters = dict(parameters)
    miner_parameters[Parameters.MULTIPROCESSING.value] = False
    miner = (
        IMFUVCL(miner_parameters)
        if variant is Variants.IMf
        else IMUVCL(miner_parameters)
    )
    process_tree = miner.apply(im_data_structure(uvcl), miner_parameters)
    process_tree = pt_util.fold(process_tree)
    tree_sort(process_tree)
    return process_tree


def discover_process_tree_inductive(
    log: Union[EventLog, pd.DataFrame, DFG],
    noise_threshold: float = 0.0,
    multi_processing: bool = constants.ENABLE_MULTIPROCESSING_DEFAULT,
    activity_key: str = "concept:name",
    timestamp_key: str = "time:timestamp",
    case_id_key: str = "case:concept:name",
    disable_fallthroughs: bool = False,
) -> ProcessTree:
    """
    Discovers a process tree with the inductive miner, like
    :func:`pm4py.discover_process_tree_inductive` (same parameters, same
    tree), with the fast cuts and fall-throughs.

    :param log: event log, dataframe or directly-follows graph
    :param noise_threshold: noise threshold; IMf above 0, IM otherwise
    :param multi_processing: PM4Py's multiprocessing (falls back to PM4Py)
    :param activity_key: attribute to be used for the activity
    :param timestamp_key: attribute to be used for the timestamp
    :param case_id_key: attribute to be used as case identifier
    :param disable_fallthroughs: keep only the empty-trace and flower
        fall-throughs
    :rtype: ``ProcessTree``
    """
    import pm4py

    if isinstance(log, DFG) or multi_processing or not is_supported():
        if not is_supported():
            _warn_unsupported()
        return pm4py.discover_process_tree_inductive(
            log,
            noise_threshold=noise_threshold,
            multi_processing=multi_processing,
            activity_key=activity_key,
            timestamp_key=timestamp_key,
            case_id_key=case_id_key,
            disable_fallthroughs=disable_fallthroughs,
        )

    from pm4py.util.pandas_utils import (
        check_is_pandas_dataframe,
        check_pandas_dataframe_columns,
    )
    from pm4py.utils import __event_log_deprecation_warning, get_properties

    __event_log_deprecation_warning(log)

    if check_is_pandas_dataframe(log):
        check_pandas_dataframe_columns(
            log,
            activity_key=activity_key,
            timestamp_key=timestamp_key,
            case_id_key=case_id_key,
        )
    parameters = get_properties(
        log,
        activity_key=activity_key,
        timestamp_key=timestamp_key,
        case_id_key=case_id_key,
    )
    parameters["noise_threshold"] = noise_threshold
    parameters["multiprocessing"] = multi_processing
    parameters["disable_fallthroughs"] = disable_fallthroughs
    variant = Variants.IMf if noise_threshold > 0 else Variants.IM
    return apply(log, parameters=parameters, variant=variant)
