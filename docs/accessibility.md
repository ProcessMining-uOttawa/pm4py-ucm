# Accessibility of the web app: audit and statement (V7)

An audit of the V7 web app against **WCAG 2.1 level AA** (with the 2.2 AA
additions), done on 2026-12-05. It lists what was measured, what is ours
to fix and what is Streamlit's, how this compares with commercial process
mining tools, and the changes that would pay off first. Nothing was fixed
as part of the audit.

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

- **App**: `web/streamlit_app_v7.py` at commit `fac823c` (0.10.0a3), run
  locally on Streamlit 1.57, sample *ClaimsPaymentLog*. The views have not
  changed in ways that matter here since, but it is not 0.10.0rc1, and
  Streamlit Community Cloud runs a newer Streamlit.
- **Scanner**: axe-core 4.10.3, rules tagged WCAG 2.0, 2.1 and 2.2 A/AA,
  injected into the page and into every frame, in Edge 158 at 1366 × 850.
- **Views**: start page, *Open…*, Model, *Filter the log…*, *Save…*,
  Scenarios, Family, Organisation, Dashboards.
- **Keyboard**: 25 to 90 presses of Tab per view, recording what takes
  focus, whether it has a name, whether a focus ring is drawn (outline or
  box shadow) and whether focus enters the embedded frames.
- **Reflow**: the Model view at 320 CSS px wide (1280 px at 400 % zoom).

**Not tested**: a screen reader; Shift+Tab, arrow keys and operating each
control; drag and drop by keyboard; the dark theme; contrast of the model
picture and of chart marks (axe could not decide for about 130 text
items over SVG); colour-vision simulation; `prefers-reduced-motion` in
the app; the family report and the exported dashboards page; Streamlit
1.68. A scanner finds a minority of real problems, so a clean row below
means "nothing found", not "conforms".

## 3. Findings

### Ours to fix

| # | Finding | Where | WCAG | Measured | Fix | Size |
|---|---|---|---|---|---|---|
| A1 | Small grey text is too faint | Rail byline and log summary, dashboard counts and KPI sub-lines, the viewer's *Fit* label | 1.4.3 | `#8a857c` on white 3.66 : 1, on the rail 3.19 : 1; `#a09b91` 2.6 to 2.8 : 1; *Fit* 2.84 : 1 (4.5 : 1 needed) | Darken the two tokens `--muted` and `--faint` (app CSS and `dash-styles.css`) and the *Fit* label | Small |
| A2 | The model picture has no name and no text alternative | Model, Organisation (hand-over network) | 1.1.1 | 7 SVGs in the model viewer, none with `role="img"` and a label; no table or list says what the picture says | Label the SVG with a one-line summary; offer the model as a table (activities, order, counts, times) | Small, then medium |
| A3 | The model viewer cannot be driven from the keyboard | Model, Organisation | 2.1.1, 1.4.13 | The pan and zoom area is scrollable but not focusable; the explanations appear on mouse hover only; 13 Tab stops land on links with no name | Make the stage focusable, with arrow keys and + / − to pan and zoom; show an element's explanation on focus; name the links | Medium |
| A4 | Widget tools are small targets | Dashboards | 2.5.8 (2.2) | Drag grip 14 × 17 px, edit 17 × 17, remove 15 × 17 (24 × 24 needed); 27 of them on the sample dashboard | Padding on `.pm-w__tool` and `.pm-w__grip` | Small |
| A5 | The dashboard picker has no label | Dashboards | 4.1.2 | `.pm-head > select` has no name | `aria-label` | Trivial |
| A6 | Embedded frames have no language or title | Model viewer, the two bridge components | 3.1.1, 2.4.2 | `lang` and `<title>` missing in three frames | Add both to the three HTML templates | Trivial |
| A7 | Primary buttons use Streamlit's default red | Everywhere | 1.4.3 | White on `#ff4b4b` 3.3 : 1; `#ff4b4b` text on the rail 2.87 : 1 | Set `primaryColor` in `.streamlit/config.toml` to a darker colour (the dashboards' garnet `#8f001a` gives over 9 : 1) | Trivial, but it changes the look |

### What already holds

- **Dashboards are reachable by keyboard**: 39 of 89 Tab stops were
  inside the dashboard, all named, including add, edit, remove and the
  filter controls. Its charts carry `role="img"` and a described label
  (4 of 4 large charts).
- **Target states are not colour alone**: MET, AT RISK and MISSED are
  written out.
- **The family report** uses the Okabe-Ito colour-blind-safe palette.
- **The heat-map** pairs colour with line thickness.
- **Dialogs** close on Escape (*Filter the log…*, *Save…*).
- **Reflow**: no horizontal scrolling at 320 px wide. The view bar is not
  drawn at that width; whether its replacement is complete was not
  checked.
- **Every Tab stop in Streamlit's part of the page had a name.**
- The dashboards honour `prefers-reduced-motion` and light and dark
  themes.

### Streamlit's, not fixable here

| Finding | WCAG | Seen |
|---|---|---|
| `aria-expanded` on elements that may not carry it (sidebar, popovers) | 4.1.2 | every view |
| The steppers of a number input have no name | 4.1.2 | Family |
| The file uploader's input has no label | 1.3.1, 4.1.2 | *Open…* |
| No focus ring found on some stops (*Fullscreen*, select boxes, the sidebar) | 2.4.7 | every view; our detection is rough, to be confirmed by eye |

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
table behind it and no keyboard path through it. No vendor was found
advertising keyboard navigation of the graph, a colour-blind palette for
it, or a table alternative.

So PM4Py-UCM is **not worse on the hard part**, and is behind the best of
them on the easy parts (contrast, labels, a published statement), which
are the cheap ones. A table alternative to the model and a keyboard-driven
viewer would put it ahead of what the two readable reports describe.

## 5. What to do first

| # | Change | Closes | Size |
|---|---|---|---|
| 1 | Darken `--muted` and `--faint`; label the dashboard picker; `lang` and `<title>` on the frames; larger widget tools | A1, A4, A5, A6 | Small: CSS and a few attributes, one PR |
| 2 | A line at the foot of the rail: provided as is (GPL-3.0), with links to the privacy and accessibility pages | the missing statement | **Done with this page** |
| 3 | Name the model picture: `role="img"` and a generated one-line summary | part of A2 | Small |
| 4 | **Selectable colour palettes for dashboards**: the dashboards take every colour from CSS variables and already switch between light and dark, so a palette is one more set of variables (*Default*, *Colour-blind safe*, *High contrast*) chosen in the dashboard header and saved with the project | beyond AA; what users with low vision ask for first | Medium |
| 5 | The same choice for the model's heat-map ramp (a ramp that survives colour-vision loss and greyscale printing) | 1.4.1 margin | Medium |
| 6 | The model as a table, beside the picture | A2 | Medium |
| 7 | Keyboard pan, zoom and explanations in the model viewer | A3 | Medium |
| 8 | `primaryColor` | A7 | Trivial; a design decision |

Items 1 to 3 are an afternoon. Items 4 to 7 are features.

## 6. Draft accessibility statement

> PM4Py-UCM aims to meet WCAG 2.1 level AA and **does not yet**. It was
> audited on 2026-12-05 with an automated scanner and a keyboard pass,
> not with a screen reader.
>
> **Works**: the controls of the app and of the dashboards that the
> keyboard pass reached have names, and the dashboard can be edited
> from the keyboard; charts in dashboards have
> text descriptions; target states are written out, not only coloured;
> the page reflows at 400 % zoom; dialogs close with Escape.
>
> **Known limits**: the process model is a picture with no text
> alternative, and its pan, zoom and hover explanations need a mouse;
> some small grey text is below the contrast minimum; some dashboard
> tools are smaller than 24 px; a few controls drawn by the Streamlit
> framework lack names or use ARIA incorrectly.
>
> **Alternatives**: the same analysis can be run from Python, and the
> model, the hand-over network and the filtered log can be exported
> (`.jucm`, BPMN, CSV).
>
> Tell us what blocks you: open an issue on the project's GitHub page.
