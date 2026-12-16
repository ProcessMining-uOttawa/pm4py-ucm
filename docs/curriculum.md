# The curriculum: what is taught, and where

PM4Py-UCM teaches in two places: the **missions** of the web app's
tutorial ([tutorial.md](tutorial.md)) and the **exercises** of the
notebooks in `demo/`. They overlap, and nothing used to link them, so one
could change without the other being looked at.

[`curriculum/topics.toml`](../curriculum/topics.toml) is that link. It
lists topics; each topic names the missions and the notebook exercises
that teach it. Every mission and every exercise is in at least one topic
(#307, #310). Beside it,
[`curriculum/capabilities.toml`](../curriculum/capabilities.toml) lists
what the tool can do and how each capability is taught.
[curriculum_topics.md](curriculum_topics.md) is the index generated from
both: the topics with what teaches each, and the capabilities by how
they are taught, those not taught yet included.

## What it is, and is not

- **It owns the links and nothing else.** Each environment keeps its own
  text, its own examples and its own numbers. The app does not read the
  file, and neither does the library.
- **A link does not promise equal numbers.** Each notebook link says how
  the exercise relates to the topic's missions:

  | Relationship | Means |
  | --- | --- |
  | `equivalent` | The same task, inputs, settings and expected result. |
  | `complementary` | Another exercise on the same concept. |
  | `extension` | Goes further than the missions. |
  | `environment-specific` | Only makes sense in a notebook. |

  Only `equivalent` is a promise that both sides give the same result,
  and a test holds each such link to it: the working-time case file's
  first question and Exercise 1 of the costs notebook use the same two
  timestamps, the same week and the same library call. The hand-over
  link is `complementary`: Exercise 6 of the main notebook explains
  on four hand-made cases that hand-overs are counted along the model,
  while the case file *Who waits for whom?* reads the claims sample and
  ranks only its four most frequent hand-overs.
- **Links are many to many.** A mission or an exercise may appear under
  several topics.

## A topic

```toml
[[topic]]
id = "handover"                 # stable, lower case, never reused
title = "Hand-over of work"
objectives = ["…", "…"]         # what a learner can do afterwards
prerequisites = []              # ids of topics to take first (optional)
missions = ["case_handover"]    # ids in the tutorial's catalogue

[[topic.notebook]]              # one per notebook exercise
path = "demo/pm4py_ucm_tutorial.ipynb"
cell = "ex-main-6-q"            # the id of the exercise's question cell
relationship = "complementary"
note = "…"                      # why that relationship (optional)
```

An exercise is linked by the **id of its question cell**, not by its
heading: rewording the heading keeps the link, and removing the cell
breaks it. Four rules keep a link meaning one thing:

- the path starts at the repository's root and stays inside it, so that
  the link works on every machine;
- the cell is the exercise's question: a Markdown cell whose id is
  `ex-…-q`, found once in the notebook;
- an exercise has one link, so one relationship, in a topic (it may be
  linked from several topics);
- an `equivalent` link needs a mission in the same topic to be equivalent
  to. When an exercise is equivalent to one of several missions, give
  that pair a topic of its own.

A link that passes leads to the right cell. Whether the exercise still
teaches the topic is for a reader to judge.

## Capabilities, and how each is taught

A new feature could ship with no mission and no exercise, and nothing
noticed. The register gives each capability a stable id and a **teaching
disposition**, so that "not taught on purpose" is told from "not taught
yet":

| Disposition | Means | Must give |
| --- | --- | --- |
| `both` | Taught in the app's tutorial and in a notebook. | Topics: one with a mission, one with an exercise. |
| `web` | In the app's tutorial only. | A topic with a mission. |
| `notebook` | In a notebook exercise only. | A topic with an exercise. |
| `documentation` | Explained in a document, not exercised. | `doc`, a file that exists. |
| `deferred` | Worth teaching, not taught yet. | `reason`. |
| `none` | No educational impact. | `reason`. |

A capability's `sources` say where the app itself announces it: a card of
Next steps (`rule:<id>`) or a line of a view's features
(`view:<View>/<id>`, the ids being `guide.VIEW_FEATURE_IDS`). Every card
and every feature line must be a source of at least one capability. So a
card or a line added to the app fails the suite until someone decides how
it is taught; `deferred` with a reason is a decision. One line may cover
several capabilities (the Model view's export line is four), and a
capability may have no source (the business calendar has no card).

A test cannot see a capability nobody registered. The pull-request
template asks for it: *which learning objectives, missions, notebooks,
Next steps cards and sample logs does this change affect?*

## Three kinds of check

They are kept apart, since each can be right while another is wrong:

- **Structural**: ids, prerequisites, references, coverage, dispositions.
  This is what `tools/curriculum.py --check` does.
- **Across the two environments**, for links declared `equivalent`: the
  link records the library call both sides use, their inputs and the
  expected result, and a test reads both sides and compares them. A link
  declared equivalent without such a test fails
  (`EQUIVALENT_CHECKS` in the test file).
- **Of meaning**, for selected missions: an expected result worked out by
  hand on a small log, with the calculation written beside the test. A
  shared call keeps the two environments in step, but both would agree on
  a wrong value if the call were wrong. So far: the working-time case
  file (`tests/test_tutorial.py`, the two-clock log).

## Keeping it sound

[`tests/test_curriculum.py`](../tests/test_curriculum.py) checks the file
on every run of the suite, through
[`tools/curriculum.py`](../tools/curriculum.py):

```
python tools/curriculum.py            # list the topics
python tools/curriculum.py --check    # exit 1 on any problem
python tools/curriculum.py --docs     # write docs/curriculum_topics.md
```

It checks that topic ids are unique and well formed, that prerequisites
name topics and do not go in a circle, that every mission, notebook and
cell named exists, and that each link has one of the four relationships.
Each problem is one sentence that names the topic and says what to change.
A slip while editing gets a message too, not a traceback: one pair of
brackets where two are needed, a single id where a list is, a file that
is not valid TOML.
For a cell that is gone, it lists the notebook's question cells, so that
the link can be pointed at the exercise that replaced it.

## The exercises

The exercises are in the six notebooks of `demo/` (the main tutorial,
dashboards, model families, scenario synthesis, sessions and costs), at
least two per notebook and seven in the main one. Each is three cells
whose ids share a stem: the question `ex-…-q` with its answer folded in
`<details>`, the inputs `ex-…-setup`, and a hidden cell `ex-…-answer` that
asserts the answer and was run, so that a change of result fails the
notebook run (`tools/run_notebooks.py`). The notebook gate,
`tests/test_notebook_coverage.py`, holds that shape.

## When you change a mission or an exercise

Step-by-step instructions, for missions, exercises, capabilities, Next
steps cards and tips, are in [maintaining.md](maintaining.md). In short:


- **Renaming or removing a mission, or removing an exercise**: the suite
  fails and says which topic to edit.
- **Changing what one teaches**: nothing fails. Open the topic that names
  it and look at the other side of its links; that is what the catalogue
  is for.
- **Adding one**: add it to a topic, or add a topic; the suite fails
  until it is in one. Then run `python tools/curriculum.py --docs`.
- **Adding a card to Next steps or a line to a view's features**: give a
  line its id in `guide.VIEW_FEATURE_IDS`, and name the source in a
  capability with its disposition.

The file is read with `tomllib` (Python 3.11 and later) or the `tomli`
package (Python 3.10, installed by the `dev` extra there).
