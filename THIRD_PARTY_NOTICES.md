# Third-party notices

pm4py-ucm is distributed under the **GNU General Public License, version 3
or (at your option) any later version** (GPL-3.0-or-later; see `LICENSE`
and `LICENSES/GPL-3.0-or-later.txt`).

Some files adapt code of **PM4Py**, which is distributed under the **GNU
Affero General Public License, version 3 or any later version**
(AGPL-3.0-or-later; `LICENSES/AGPL-3.0-or-later.txt`). Those files remain
under the AGPL, as their headers say. Section 13 of both licences allows the
combination: each part keeps its own terms, and the AGPL's condition on
network use applies to the combined work. Anyone who offers the web app to
users over a network must therefore offer them its corresponding source.
The app footer offers a **Source code and licences** link
(`web/ucm_app/source_offer.py`): the commit the app runs from, with a
caveat when the checkout has source changes or the commit is unpublished;
or the deployment's own `PM4PY_UCM_SOURCE_URL`; or, without git, the release
tag, flagged as unverified because it can differ from the deployed code.
Before publishing a deployment, verify it with
`python tools/check_source_offer.py --open --compare`.

The wheel and the source distribution carry this file and both licence
texts. The package's licence expression is
`GPL-3.0-or-later AND AGPL-3.0-or-later`: both sets of terms apply to the
package as distributed.

This file records where the adapted code comes from. It is a technical
provenance record, not legal advice.

## PM4Py — the fast inductive miner

- **Upstream:** PM4Py 2.7.23.17,
  [git commit 035cf45](https://github.com/process-intelligence-solutions/pm4py/tree/035cf45457d4b6f66d0324111a2350a6fd52ae06)
  (14 December 2026), directory `pm4py/algo/discovery/inductive/`, and
  `pm4py/discovery.py`.
- **Rights holder:** Process Intelligence Solutions GmbH ("PM4Py – A Process
  Mining Library for Python, Copyright (C) 2026 Process Intelligence
  Solutions GmbH"). The source files carry the AGPL-3.0-or-later notice
  reproduced in each adapted file below.
- **Adapted on 2026-12-16** for pm4py-ucm, on branch `feat/fast-miner`.
  Also checked against PM4Py 2.7.23.18, whose miner is unchanged.
  These files are new in pm4py-ucm; PM4Py itself is not modified, and
  pm4py-ucm still uses PM4Py's own miner unless the fast one is chosen.

| pm4py-ucm file | Licence | Adapted from (PM4Py) | What is PM4Py's, what was changed |
|---|---|---|---|
| `pm4py_ucm/algo/discovery/inductive_fast/variants.py` | AGPL-3.0-or-later | `variants/im.py`, `variants/imf.py` | `IMUVCL.apply` and `IMFUVCL.apply` follow PM4Py's control flow closely: the empty-trace frequencies, the conditional recursion, the second filtering pass and the fall-through. Only the empty-trace step and the cut and fall-through factories are replaced. |
| `pm4py_ucm/algo/discovery/inductive_fast/cuts.py` | AGPL-3.0-or-later | `cuts/xor.py`, `cuts/sequence.py`, `cuts/concurrency.py`, `cuts/loop.py`, `cuts/factory.py` | PM4Py's: the strict sequence refinement (`StrictSequenceCutUVCL.holds`), the concurrency cut's start/end merge, the loop projection's control flow, the cut order and the `Parameters` enum, and the XOR tie rule. New: union-find XOR components; sequence groups from strongly connected components and reachability bit sets; concurrency groups as components of the complement; the loop's forced-body search; single-pass projections; the direct sequence projection on ordered full graphs. |
| `pm4py_ucm/algo/discovery/inductive_fast/fall_through.py` | AGPL-3.0-or-later | `fall_through/empty_traces.py`, `activity_concurrent.py`, `activity_once_per_trace.py`, `strict_tau_loop.py`, `tau_loop.py`, `flower.py`, `factory.py` | PM4Py's: the results of the empty-trace, tau-loop and flower fall-throughs, the activity-concurrent projection and the fall-through order. New: candidate tests on derived graphs (run bridges indexed once per node) and the reuse of full graphs. |
| `pm4py_ucm/algo/discovery/inductive_fast/algorithm.py` | AGPL-3.0-or-later | `algorithm.py` (`apply`), `pm4py/discovery.py` (`discover_process_tree_inductive`) | PM4Py's: the parameter handling, the variant choice, the folding and sorting, and the facade's checks (mirrored so that both miners take the same arguments). New: the version gate, the fallbacks to PM4Py, and the check for missing labels. |
| `pm4py_ucm/algo/discovery/inductive_fast/dfg.py` | GPL-3.0-or-later | — | Written independently. It returns the same graph as `pm4py.util.compression.util.discover_dfg_uvcl` (a one-pass rewrite), and marks full graphs. |
| `pm4py_ucm/algo/discovery/inductive_fast/__init__.py`, `pm4py_ucm/algo/discovery/miner.py` | GPL-3.0-or-later | — | pm4py-ucm's package description, version gate and miner selection. |
| `tests/test_fast_inductive_pm4py_ports.py` (not in the wheel) | AGPL-3.0-only | `tests/inductive_test.py`, `test_xor_projection_ties_are_independent_of_component_order` | PM4Py's fixture and expected projection, run on the fast cut. PM4Py's test files carry no notice of their own; its repository is under AGPL version 3, so no "or later" grant is assumed. |
| `tools/fast_miner_check.py` (not in the wheel) | AGPL-3.0-only | `tests/inductive_test.py`, `test_receipt_imf_is_independent_of_hash_seed` | The receipt scenario, its three settings and its expected results (74, 69 and 38 transitions; the four T11–T14 labels). The comparison over logs and seeds is new. |
| `tests/test_fast_inductive.py` (not in the wheel) | GPL-3.0-or-later | — | Written independently. It compares the fast miner with PM4Py's classes, which it imports. |

Of 71 selected PM4Py tests, 68 exercised fast code, two used the stock
DFG fallback and one exercised the parser. Separate comparisons checked
ordered trees on PM4Py's test logs. They are evidence of technical
compatibility only; they say nothing about copyright.

## PM4Py — the process-tree aligner

- **Upstream:** the same PM4Py release and commit as above, files
  `pm4py/algo/conformance/alignments/process_tree/util/search_graph_pt_replay_semantics.py`
  and `pm4py/algo/conformance/alignments/process_tree/variants/search_graph_pt.py`.
- **Rights holder:** Process Intelligence Solutions GmbH, as above; both
  files carry the AGPL-3.0-or-later notice reproduced in each adapted file.
- **Adapted on 2026-12-17** for pm4py-ucm, on branch `feat/fast-miner`. PM4Py
  itself is not modified. The alignment repair uses this port only on the
  PM4Py releases it was checked on, and PM4Py's aligner on any other.

| pm4py-ucm file | Licence | Adapted from (PM4Py) | What is PM4Py's, what was changed |
|---|---|---|---|
| `pm4py_ucm/algo/tree_alignment_fast/semantics.py` | AGPL-3.0-or-later | `util/search_graph_pt_replay_semantics.py` | PM4Py's: every function, its control flow, its paths and its results. Changed: the functions update the model state they are given in place instead of copying it (`transform_tree` copied it at every level of its recursion, now an explicit pre-order walk); the choice between the branches of an XOR or OR gives each branch its own copy. |
| `pm4py_ucm/algo/tree_alignment_fast/search.py` | AGPL-3.0-or-later | `variants/search_graph_pt.py` (`SGASearchState`, `align_variant` and its helpers) | PM4Py's: the search state and its ordering, the search loop and its heap operations, the update of a state found again, the log-move test and the result. New: the open and closed states indexed by (index, model state), with PM4Py's scans as the fallback; the candidate leaves by label and the choice nodes listed once per alignment. |
| `pm4py_ucm/algo/tree_alignment_fast/__init__.py` | GPL-3.0-or-later | — | pm4py-ucm's package description and version gate. |
| `tests/test_tree_alignment_fast.py` (not in the wheel) | GPL-3.0-or-later | — | Written independently. It compares the port with PM4Py's aligner, which it imports, on random trees and a mined tree. |

## PM4Py — test cases of the process-tree aligner

- **Upstream:** the same PM4Py release and commit as above, files
  `tests/additional_coverage_test.py` (`test_process_tree_alignment_variants`)
  and `tests/remaining_algorithms_coverage_test.py`
  (`test_process_tree_alignment_entry_points_and_boundaries`).
- **Ported on 2026-12-16** to `tests/test_alignment_snapshot_pm4py_ports.py`
  (not in the wheel; AGPL-3.0-only, for the reason given in the table
  above). PM4Py's: the process trees and traces of those two tests. New:
  aligning each case on pm4py-ucm's read-only snapshot
  (`pm4py_ucm/algo/_alignment_snapshot.py`, GPL-3.0-or-later, written
  independently: it subclasses PM4Py's `ProcessTree` and copies no PM4Py
  code), the exhaustive short traces, and the language-distance optimum
  both aligners are held to. Since 2026-12-17 each case is also
  aligned by the port of the aligner above, on the snapshot and on PM4Py's
  tree.

## Ideas, not code

These works informed the fast miner's and the replay's design. No
Promenade implementation or test fixtures are included in pm4py-ucm.

- **Promenade's inductive miner in Rust**
  ([inductive-miner-rs](https://github.com/promenade-pi/plugins/tree/349ed8bca5a0825e73eaf23a1b696a8303d4d93c/inductive-miner-rs),
  MIT licence, Copyright (c) 2026 Promenade Team). Performance experiments
  with it, and the algorithm design it documents, informed the later
  optimisations (the loop cut's predicate, the direct sequence projection,
  the reuse of full graphs). Our Python implementations differ from its
  code: for example, the loop predicate propagates forced body membership
  through adjacency lists, where Promenade merges components, and the
  ordered-sequence shortcut has no counterpart there. Credit is given here
  as a courtesy; no Promenade Rust code is bundled in this Python package.
- **Promenade's alignment and replay in Rust**
  ([alignment-rs](https://github.com/promenade-pi/plugins/blob/349ed8bca5a0825e73eaf23a1b696a8303d4d93c/alignment-rs/src/lib.rs),
  MIT licence, Copyright (c) 2026 Promenade Team). Its index of model
  elements by activity, its grouped scan of cases and its tracking of
  repeated search states informed the replay's choice index, the grouped
  log reading and the failure memos (2026-12-16). No Rust code is ported:
  it aligns on Petri nets and replays tokens, and pm4py-ucm keeps PM4Py's
  tree aligner and its own choice-signature replay.
- **The inductive miner algorithms themselves:** S. J. J. Leemans, D.
  Fahland, W. M. P. van der Aalst, "Discovering Block-Structured Process
  Models from Event Logs — A Constructive Approach", *Petri Nets 2013*,
  LNCS 7927, [doi:10.1007/978-3-642-38697-8_17](https://doi.org/10.1007/978-3-642-38697-8_17)
  (IM); and "Discovering Block-Structured Process Models from Event Logs
  Containing Infrequent Behaviour", *BPM 2013 Workshops*, LNBIP 171,
  [doi:10.1007/978-3-319-06257-0_6](https://doi.org/10.1007/978-3-319-06257-0_6)
  (IMf); and S. J. J. Leemans, *Robust Process Mining with Guarantees*, PhD
  thesis, 2017 (ISBN 978-90-386-4257-4), which PM4Py's cuts cite.

## Optional dependencies

PM4Py itself, Streamlit and the other dependencies are installed by pip
from their own distributions, under their own licences; pm4py-ucm does not
bundle them. The table above is about code adapted *into* pm4py-ucm's files.
