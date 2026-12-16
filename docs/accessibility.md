# Accessibility of the web app: audit and statement (V7)

An audit of the V7 web app against **WCAG 2.1 level AA** (with the 2.2 AA
additions), done on 2026-12-05, and what was changed because of it. It
lists what was measured, what is ours and what is Streamlit's, how this
compares with commercial process mining tools, what is still open, and
the statement that follows from it.

This is an engineering audit, not a certification and not legal advice.

## 1. Why it matters

No accessibility law clearly binds a free research tool. The laws bind
the organisations that would adopt it, and they all point at the same
standard:

| Region | Rule | Standard |
|---|---|---|
| Ontario | AODA, for public-sector bodies (universities included) and large organisations | WCAG 2.0 AA |
| Canada, federal | Accessible Canada Act | EN 301 549 (WCAG 2.1 AA) |
| European Union | Web Accessibility Directive (public sector); European Accessibility Act (consumer services) | EN 301 549 (WCAG 2.1 AA) |
| United States | ADA Title II rule (state and local government); Section 508 (federal purchases) | WCAG 2.1 AA; WCAG 2.0 AA |

A public body that deploys or buys the tool will ask for a conformance
report. Section 6 is a first, honest version of one.

## 2. Method

Two passes, the same day:

1. **Audit**, on commit `fac823c` (0.10.0a3): nine views (start page,
   *Open…*, Model, *Filter the log…*, *Save…*, Scenarios, Family,
   Organisation, Dashboards).
2. **Rescan after the fixes**, on the branch that carries them: start
   page, Model, Family, Dashboards, and the dashboard page alone in each
   of its three palettes and two themes.

Both on Streamlit 1.57, run locally, sample *ClaimsPaymentLog*.

- **Scanner**: axe-core 4.10.3, rules tagged WCAG 2.0, 2.1 and 2.2 A/AA,
  injected into the page and into every frame, in Edge 158 at 1366 × 850.
- **Keyboard**: 25 to 90 presses of Tab per view, recording what takes
  focus, whether it has a name, whether a focus ring is drawn (outline or
  box shadow) and whether focus enters the embedded frames.
- **Reflow** (first pass): the Model view at 320 CSS px wide (1280 px at
  400 % zoom).

**Not tested**: a screen reader; Shift+Tab and operating each control;
drag and drop by keyboard; the app's dark theme; contrast inside the
model picture and of chart marks (axe could not decide for about 130
text items over SVG); colour-vision simulation; `prefers-reduced-motion`
in the app; the family report; Streamlit 1.68, which Streamlit Community
Cloud runs. A scanner finds a minority of real problems, so a clean row
below means "nothing found", not "conforms".

## 3. Findings

### Ours: fixed

| # | Finding | WCAG | Measured before | What changed | After |
|---|---|---|---|---|---|
| A1 | Small grey text too faint (rail, log summary, dashboard counts and sub-lines, captions, the *Did you know?* label, the viewer's buttons) | 1.4.3 | 3.66, 3.19 and 2.6 to 2.8 : 1; captions 3.63; viewer buttons 2.84 | The two grey tokens darkened in the app and the dashboards; captions use the app's grey; the tip's label is in the page's ink; the viewer's buttons are no longer at 55 % opacity | No contrast finding left in our markup; every text pair of every dashboard palette and theme is at least 4.5 : 1 |
| A4 | Widget tools were small targets | 2.5.8 (2.2) | 14 to 17 px, 27 of them | Minimum 24 × 24 px | None found |
| A5 | Selects without a name | 4.1.2 | The dashboard switcher | The switcher, the notation select and the new palette select are named | None found |
| A6 | Frames without language or title | 3.1.1, 2.4.2 | Three frames | Language and title on the model viewer and both bridge frames | None found |
| A7 | Primary colour: white text on Streamlit's red | 1.4.3 | 3.3 : 1; as text on the rail 2.87 : 1 | Light theme: `primaryColor = "#8f001a"` (over 9 : 1) | None found in the light theme. The dark theme keeps Streamlit's default: no single colour carries white text and also reads as text on a dark page |
| — | *At risk* label in dashboards | 1.4.3 | 4.44 : 1 | Darkened | Over 4.5 : 1 |
| A8 | Model toolbar, narrow: *Height*, *Export* and *Pin* had no name (found by an external scan on Streamlit 1.68, 2026-12-08) | 4.1.2 | Three buttons at 320 px | The words, dropped below 760 px so that they do not wrap one letter per line, are hidden from sight only and still name the buttons | Named at 1440, 900 and 320 px, each label on one line; a browser journey holds both |
| A9 | Pictures drawn by the app had no text alternative (same scan) | 1.1.1 | 8 on the start page, 1 in Model | The gallery's pictures are marked decorative (the text beside each describes it); the overlay preview and the decomposition outline are described | None on the start page and the Model view in the journey's browser; not rescanned on Streamlit 1.68 |

### Ours: improved, not closed

| # | Finding | WCAG | What changed | What is left |
|---|---|---|---|---|
| A2 | The model picture had no name and no text alternative | 1.1.1 | The frame, each picture and the scrollable area are labelled with what the picture shows ("BPMN process model of ClaimsPaymentLog.zip: 25 activities, 6 maps") | **No text alternative**, and none is planned (§5): nothing says in words or in a table what the picture says (which activity follows which, with what numbers) |
| A3 | The model viewer could not be driven from the keyboard | 2.1.1, 1.4.13 | The scrollable area takes the focus: arrow keys scroll, + and − zoom, 0 fits. Stub links are named and show their explanation on focus | The explanation of an activity or an edge still needs the mouse: only links take the focus. The same holds for the dynamic-stub picker |

### New: colour as a choice

Beyond AA, and what readers with low or atypical colour vision ask for
first.

- **Dashboards**: *Default colours*, *Colour-deficiency safe* (met blue, at
  risk amber, missed vermilion; a blue accent and ramp) and *High
  contrast* (black and white, strong borders), in the header of the
  dashboard and of every exported page, in both themes, saved with the
  project. See [`dashboards.md`](dashboards.md) §9.
- **The model's heat-map**: *Standard* (red, blue, brown), *Colour-deficiency
  safe* (one yellow-to-navy ramp for every kind of metric) and
  *Greyscale*, in *Performance overlay…*. Thickness carries the value in
  all three. The BPMN file and the hand-over network keep the standard
  colours.

### What already held

- **Dashboards are reachable by keyboard**: in the first pass 39 of 89
  Tab stops were inside the dashboard, all named, including add, edit,
  remove and the filter controls. Its charts carry `role="img"` and a
  described label.
- **Target states are not colour alone**: MET, AT RISK and MISSED are
  written out.
- **The family report** uses the Okabe-Ito colour-deficiency-safe palette.
- **The heat-map** pairs colour with line thickness.
- **Dialogs** close on Escape (*Filter the log…*, *Save…*).
- **Reflow**: no horizontal scrolling at 320 px wide. The view bar is not
  drawn at that width; whether its replacement is complete was not
  checked.
- **Every Tab stop in Streamlit's part of the page had a name.**
- The dashboards honour `prefers-reduced-motion` and light and dark
  themes.

### Streamlit's, not fixable here

Still reported after the fixes:

| Finding | WCAG | Seen |
|---|---|---|
| `aria-expanded` on elements that may not carry it (sidebar, popovers) | 4.1.2 | every view |
| The steppers of a number input have no name | 4.1.2 | Family |
| The file uploader's input has no label | 1.3.1, 4.1.2 | *Open…* |
| A multiselect's inner input: contrast and a target under 24 px | 1.4.3, 2.5.8 | Family |
| No focus ring found on some stops (*Fullscreen*, select boxes, the sidebar) | 2.4.7 | every view; our detection is rough, to be confirmed by eye |
| Labels of **disabled** controls are faint (2.2 : 1) | — | exempt: WCAG excludes inactive controls |

Streamlit publishes no conformance report that we could find. Its issue
tracker has an accessibility label with 26 issues, 5 open at the time of
writing, among them the dataframe menu not reachable by keyboard.

### Not found, but not proven absent

Drag to reorder dashboard widgets has a labelled grip; whether there is
a way to reorder without dragging (2.5.7) was not tested.

## 4. Compared with commercial process mining tools

Researched on 2026-12-05 from public pages; "read" means the document
itself was read.

| Product | Public conformance report | What it says |
|---|---|---|
| UiPath Process Mining | Yes, read (VPAT 2.5, December 2025, WCAG 2.0 to 2.2 AA) | Keyboard, colour and text alternatives rated *Supports*; contrast, focus order and names *Partially Supports*; reflow *Does Not Support*. Sampled scenarios only; the process graph is not discussed. |
| ServiceNow Process Mining | Yes, read (VPAT 2.5 INT, June 2026) | Structure and focus order *Does Not Support*, naming the process graph: its numbers are not announced and it has no table. "Without vision" *Does Not Support*. Reflow *Does Not Support*. |
| Celonis | Stated on a UK procurement listing (audited, WCAG 2.2 AA), document not found | — |
| SAP Signavio | On request or behind a login | — |
| Microsoft (Power Automate Process Mining, Power BI) | Platform-level reports; none specific to process mining found | Power BI documents high contrast, keyboard navigation and a data table behind each chart. |
| IBM, Pega | Platform-level reports; nothing specific to process mining confirmed | — |
| Apromore, Fluxicon Disco, ARIS, QPR | Nothing public found | — |
| PM4Py, ProM, bupaR | Nothing | — |

The pattern: two of eleven commercial products publish a report one can
read, and neither claims full AA. Where the process graph is mentioned,
it is the weak point, for the same reason as here: a picture with no
table behind it and no complete keyboard path through it. No vendor was
found advertising keyboard navigation of the graph, a colour-deficiency-safe
palette for it, or a table alternative.

PM4Py-UCM is **not worse on the hard part**. After the fixes it is level
with the two readable reports on contrast and names, and offers a
colour-deficiency-safe palette for the graph, which none of them advertises. A
table alternative to the model would put it ahead of what those reports
describe.

## 5. What is left

| # | Change | Closes | Size |
|---|---|---|---|
| 1 | Activities and edges focusable in the viewer, with their explanation on focus; the stub picker from the keyboard | A3 | Medium |
| 2 | The heat-map palette in the BPMN file and the hand-over network; the dashboard palette in the session report | consistency | Small |
| 3 | A screen-reader pass, the dark theme, Streamlit 1.68, and reordering widgets without dragging | the untested list | A day of testing |

Done from the first list: contrast, labels, frame titles and larger
tools; the line at the foot of the rail; the picture's name; the two
palette choices; the primary colour.

### Decided against: the model as a table or an outline

The first audit listed, as the first thing left, a text form of the
model beside the picture: a table or an outline of the activities, their
order, counts and times (A2, WCAG 1.1.1). It was considered again in
December 2026 and will not be built (issue #268).

A text form that is **faithful** is not readable at the sizes that
matter, and one that is **readable** is not faithful:

- A flat table has one row per step. It loses the nesting, and the
  nesting is the model: what runs in parallel, what a loop returns to,
  what sits inside a sub-map, which plug-ins a dynamic stub chooses
  between, which performers cut across all of it.
- An outline keeps the nesting. For a mined model it can even be exact,
  because the model comes from a process tree. But a real model has over
  a hundred nodes, several levels deep: its outline is a wall of
  indentation, no easier to follow than the picture, and a `.jucm` edited
  by hand does not have a tree behind it at all.

On a model of ten activities either form reads well, and there the
picture is simply better. The limit is the complexity of the maps, not
the format.

What exists instead, and is named in the statement below: the
per-activity figures in the dashboards (the Activity axis), the
hand-over and performer tables of the Organisation view, the per-activity
and per-choice tables of the family report, the process tree in Python,
and the `.jucm` and BPMN files. None of them is the model in words. A
sortable list of the model's transitions with their counts and waits
would be a useful lookup of its own; it would be that, not a text
alternative, and is not planned either.

## 6. Accessibility statement

> PM4Py-UCM aims to meet WCAG 2.1 level AA and **does not yet fully**.
> It was audited on 2026-12-05 with an automated scanner and a keyboard
> pass, not with a screen reader.
>
> **Works**: the controls reached in the keyboard pass have names, and a
> dashboard can be edited from the keyboard; the app's own text meets
> the contrast minimum in the light theme; dashboards offer a colour-deficiency-safe and a
> high-contrast palette, and the model's heat-map a colour-deficiency-safe and
> a greyscale one; charts in dashboards have text descriptions; target
> states are written out, not only coloured; the model picture is named,
> and its view scrolls and zooms from the keyboard; the page reflows at
> 400 % zoom; dialogs close with Escape.
>
> **Known limits**: the process model is a picture with no text
> alternative, and none is planned: at the size of real models a table
> or an outline of it would be no easier to follow (§5); the explanation of an activity or an edge in it appears on
> mouse hover only; a few controls drawn by the Streamlit framework lack
> names, use ARIA incorrectly or show no clear focus ring; in the dark
> theme, primary buttons keep the framework's colours, which are below
> the contrast minimum.
>
> **Alternatives**: the figures the model carries are also in tables:
> per activity in the dashboards, per performer and per hand-over in the
> Organisation view, per member in the family report. The same analysis
> can be run from Python, where the model is also available as a process
> tree, and the model, the hand-over network and the filtered log can be
> exported (`.jucm`, BPMN, CSV).
>
> Tell us what blocks you: open an issue on the project's GitHub page.
