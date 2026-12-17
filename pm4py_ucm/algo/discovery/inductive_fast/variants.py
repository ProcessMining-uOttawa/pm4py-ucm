# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file adapts code of PM4Py 2.7.23.17 (git commit
# 035cf45457d4b6f66d0324111a2350a6fd52ae06, github.com/process-intelligence-
# solutions/pm4py), pm4py/algo/discovery/inductive/variants/ (im.py, imf.py)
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
# Modified for pm4py-ucm on 2026-12-16 (see THIRD_PARTY_NOTICES.md):
#   kept the IM and IMf control flow (IMUVCL.apply, IMFUVCL.apply), unchanged
#   except for the fast empty-trace step and the fast cut and fall-through
#   factories.
"""
IM and IMf on variant-compressed logs, with the fast cuts and fall-throughs.

The classes extend PM4Py's ``IMUVCL`` and ``IMFUVCL`` and keep their control
flow (base cases, then cuts, then fall-throughs; for IMf, the noise filter
before the fall-throughs). Only the cut and fall-through factories and the
empty-trace step are replaced. PM4Py's base cases are used as they are:
every sub-log is a plain :class:`IMDataStructureUVCL`.
"""

from typing import Any, Dict, List, Optional, Tuple

from pm4py.algo.discovery.inductive.dtypes.im_ds import IMDataStructureUVCL
from pm4py.algo.discovery.inductive.variants import im as pm4py_im
from pm4py.algo.discovery.inductive.variants import imf as pm4py_imf
from pm4py.algo.discovery.inductive.variants.abc import InductiveMinerFramework
from pm4py.objects.process_tree.obj import ProcessTree
from pm4py.util import exec_utils

from pm4py_ucm.algo.discovery.inductive_fast.cuts import CutFactory
from pm4py_ucm.algo.discovery.inductive_fast.fall_through import (
    EmptyTracesUVCL,
    FallThroughFactory,
)


class _FastFactories:
    def find_cut(
        self,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        return CutFactory.find_cut(obj, parameters=parameters)

    def fall_through(
        self,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[ProcessTree, List[IMDataStructureUVCL]]]:
        return FallThroughFactory.fall_through(obj, parameters=parameters)


class IMUVCL(_FastFactories, pm4py_im.IMUVCL):
    def apply(
        self,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> ProcessTree:
        empty_traces = EmptyTracesUVCL.apply(obj, parameters=parameters)
        if empty_traces is not None:
            return self._recurse(empty_traces[0], empty_traces[1], parameters)
        return InductiveMinerFramework.apply(self, obj, parameters)


class IMFUVCL(_FastFactories, pm4py_imf.IMFUVCL):
    def apply(
        self,
        obj: IMDataStructureUVCL,
        parameters: Optional[Dict[str, Any]] = None,
        second_iteration: bool = False,
    ) -> ProcessTree:
        noise_threshold = exec_utils.get_param_value(
            pm4py_imf.IMFParameters.NOISE_THRESHOLD, parameters, 0.0
        )
        empty_traces = EmptyTracesUVCL.apply(obj, parameters=parameters)
        if empty_traces is not None and empty_traces[1]:
            number_original_traces = sum(
                y for y in obj.data_structure.values()
            )
            number_filtered_traces = sum(
                y for y in empty_traces[1][1].data_structure.values()
            )
            if (
                number_original_traces - number_filtered_traces
                > noise_threshold * number_original_traces
            ):
                return self._recurse(
                    empty_traces[0], empty_traces[1], parameters
                )
            else:
                obj = empty_traces[1][1]
        tree = self.apply_base_cases(obj, parameters)
        if tree is None:
            cut = self.find_cut(obj, parameters)
            if cut is not None:
                tree = self._recurse(cut[0], cut[1], parameters=parameters)
            if tree is None:
                if not second_iteration:
                    # PM4Py's own noise filter (a private method of IMFUVCL)
                    filtered_ds = self._IMFUVCL__filter_dfg_noise(
                        obj, noise_threshold
                    )
                    tree = self.apply(
                        filtered_ds,
                        parameters=parameters,
                        second_iteration=True,
                    )
                    if tree is None:
                        ft = self.fall_through(obj, parameters)
                        # the flower model always applies
                        assert ft is not None
                        tree = self._recurse(
                            ft[0], ft[1], parameters=parameters
                        )
        return tree
