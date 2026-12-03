# 🧭 Next steps (#194)

An amber **Next steps** button, the view bar's **Guide** group (under the
two view dropdowns on a narrow window), opens a window that suggests what
to try next:

- **the journey** — Suggested now › Open › Prepare › Mine › Explain ›
  Compare › Share; a stage shows ✓ once done, the first one not done is
  highlighted. **Click a stage** to see all of its steps: those suggested
  now (with their evidence), those done (and what was done), and the others
  with when they become useful — each with its button, so every step can be
  entered again and every feature found;
- **suggested now** — up to four cards, each with a title, one sentence,
  its **evidence** (why it is shown, in this log's own numbers) and a
  button that opens the view or window it is about;
- **in this view you can also** — the open view's other features;
- **learn** — the walkthrough, the metrics, privacy.

Plain rules, no AI: deterministic, and every card says why it is there.
The guide never acts by itself: nothing changes until a button is
clicked. Opening the window computes nothing new; it reads what the app
already has (the filtered log's shape, cached per filter; the mined model's
fit and size; which views were opened; what was saved). The split advisor
runs only from its own window; the guide uses its verdict once it has run.

## Changing what it suggests

Everything is in one table, `web/ucm_app/guide.py`:

| To change | Edit |
|---|---|
| the order of the journey | `STAGES` |
| when a stage counts as done | `STAGE_DONE` (a stage with no card to offer also counts as done) |
| a card's text, condition or button | its row in `RULES`: `title`, `why`, `when` (returns the evidence, or `None`), `action` (`view`, `window`, filter `tab`, settings to `set`), `condition` (a few words, for the model and for "Suggested when"), `done` (what was done, for the stage page) |
| the order of the cards | the order of the rows: cards of the stages not done come first, in stage order, then in table order |
| the granularity | add, split or merge rows |
| a threshold | the named constants above the rules (`MANY_ACTIVITIES = 30`, `VARIANT_RATIO = 0.2`, …) |
| the view features, the links | `VIEW_FEATURES`, `LEARN` |

`tests/test_guide.py` checks the table (every action lands on a real view,
window or filter tab; every rule can fire; the rows follow the stages) and
the rules on ClaimsPaymentLog, CitizenJourneys and Procure-to-Pay.

## The journey as a Use Case Map

```
python tools/guide_journey_ucm.py design/194-next-steps
```

generates the journey from the same table: a root map (Open › Analyse ›
Share), an *Analyse* loop of the four analysis stages (a finding sends you
back to the filters), and one plug-in map per stage whose OR-fork has a
branch per card, labelled with the rule's condition. It writes a `.jucm`
for jUCMNav and one SVG per map, so the model always shows what the app
does.

## The rules (as of #194)

| Stage | Card | Shown when |
|---|---|---|
| Open | Open a log | no log open |
| Open | Map the table's columns | table log, columns not mapped |
| Prepare | Keep complete cases | 1–30% of cases start or end with a rare activity |
| Prepare | Collapse repeated events | an activity repeats in a row |
| Prepare | Merge near-duplicate activities | names differing only in case, spaces or punctuation |
| Prepare | Focus on the main activities | more than 30 activities |
| Prepare | Keep the main variants | at least 20 variants, more than 20% of cases |
| Mine | Mine the map | not mined yet |
| Mine | Drop infrequent paths | the map has more than 80 elements |
| Mine | Split the map into sub-maps | one map with more than 60 elements |
| Explain | Look at the cases that do not fit | fitness below 100%, Scenarios not visited |
| Explain | See where time goes | heat-map off |
| Explain | Price the process | cost columns mapped |
| Explain | Who hands work to whom | several performers |
| Explain | Build a dashboard | no dashboard yet |
| Explain | Refine the filters | fitness below 80%, no filter, Scenarios visited |
| Compare | Ask the split advisor | a case attribute with 2–12 values |
| Compare | Split by attribute | the advisor says *split* |
| Compare | Compare a family of models | an attribute with 2–12 values, the advisor does not say *split* |
| Share | Pseudonymise before sharing | several performers, privacy off |
| Share | Save your work | unsaved changes |
| Share | Export the model | saved |
