// The dashboard metrics engine, browser side.
//
// This is the JS half of a two-implementation engine. The Python half —
// pm4py_ucm/algo/dashboards/engine.py — is the reference; this file must
// return the same numbers from the same contract payload, and
// tests/test_dashboards.py pins the pair against each other on a real
// log rather than trusting that they agree.
//
// It is loaded twice over: by the Dashboards view in the Streamlit app,
// and by the self-contained HTML export. That is the point of computing
// client-side at all — the reader's filter bar recomputes every widget
// offline, with no server, because the export carries this file and the
// same fact table the app used.
//
// Porting notes, i.e. the places where the obvious JS differs from the
// Python and must not:
//
//   * percentiles interpolate linearly (numpy/pandas default, and the
//     convention docs/metrics.md pins for the package). The design
//     prototype's pm-engine.js used nearest-rank; that is NOT what this
//     implements.
//   * ordering of two events is decided by event index, never by
//     comparing timestamps — the fact table stores whole seconds, so
//     genuinely ordered events can share one.
//   * weekday indices are Monday-first.
//   * a missing per-case value is NaN and leaves the denominator; it is
//     never coerced to 0.

const DAY = 86400;
const CONTRACT_VERSION = 1;

export const AGGS = ["avg", "median", "p90", "sum", "min", "max", "share"];

export const STATE_UI = {
  met: { label: "MET", bg: "#e6f4ec", fg: "#166b42" },
  risk: { label: "AT RISK", bg: "#fdf3d7", fg: "#7a6000" },
  missed: { label: "MISSED", bg: "#fbeaec", fg: "#8f001a" },
};

const STATE_ORDER = ["missed", "risk", "met"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const TIME_AXES = ["year", "quarter", "month", "weekday"];
export const SERIES_METRICS = ["wip", "arrivalRate", "completionRate"];
//: metric id → [buffer, kind] for the hand-over metrics (mirrors
//: engine._HANDOVER_METRICS).
const HANDOVER_METRICS = {
  handovers: ["ho_n", "count"],
  handoverKept: ["ho_kept", "count"],
  handoverPerformers: ["ho_perf", "count"],
  handoverSingle: ["ho_n", "single"],
  handoverMaxDelay: ["ho_maxd", "time"],
  handoverTotalDelay: ["ho_sumd", "time"],
};
//: The one axis that does not partition cases: it varies an activity-level
//: metric's `activity` parameter over every activity (see byActivity).
export const ACTIVITY_AXIS = "activity";
const UNIT_BY_TYPE = { time: "d", percent: "%", count: "n", rate: "n",
                       cost: "cost" };

const ARRAY_OF = {
  uint8: Uint8Array, uint16: Uint16Array, uint32: Uint32Array,
  int32: Int32Array, float64: Float64Array,
};
const SENTINEL = {
  uint8: 0xff, uint16: 0xffff, uint32: 0xffffffff,
};

// ---------------------------------------------------------------------
// Decoding
// ---------------------------------------------------------------------

function b64ToBytes(b64) {
  if (typeof atob === "function") {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  return new Uint8Array(Buffer.from(b64, "base64")); // node, for the tests
}

/** Decode a contract payload into the table the rest of this module reads. */
// The page's clock: set by decodePayload (one table per page). On the working
// clock a duration is hours of working time, "26.5 work-h" (a working day
// is not 24 hours). Mirrors fmt_work in engine.py.
let WORKING = false;
export function isWorking() { return WORKING; }

export function decodePayload(payload) {
  if (payload.version !== CONTRACT_VERSION) {
    throw new Error(
      `Unsupported dashboard contract version ${payload.version}; ` +
      `this engine speaks version ${CONTRACT_VERSION}.`
    );
  }
  const buffers = {};
  for (const [key, buf] of Object.entries(payload.buffers)) {
    const Ctor = ARRAY_OF[buf.dtype];
    if (!Ctor) throw new Error(`Unknown buffer dtype ${buf.dtype}`);
    const bytes = b64ToBytes(buf.b64);
    // .slice() so the view owns aligned memory: a base64 payload gives
    // no alignment guarantee, and a misaligned TypedArray view throws.
    buffers[key] = new Ctor(bytes.buffer.slice(
      bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
  }
  const t = {
    logName: payload.log.name,
    nCases: payload.log.n_cases,
    nEvents: payload.log.n_events,
    intervalLog: payload.log.interval,
    sampledFrom: payload.log.sampled_from,
    droppedEvents: payload.log.dropped_events || 0,
    handover: !!payload.log.handover,
    cost: !!payload.log.cost,
    currency: payload.log.currency || "",
    clock: payload.log.clock || "wall",
    activities: payload.activities,
    resources: payload.resources || [],
    attributes: payload.attributes || [],
    buffers,
  };
  t.sampled = t.sampledFrom != null;
  t.off = buffers.off;
  t.starts = buffers.start;
  t.act = buffers.act;
  t.dt = buffers.dt;
  // Durations read the table's clock: working seconds from the case start
  // (wdt / wsdt, computed in Python with the business calendar, #175) on
  // the working clock, else dt / sdt. Dates and event order read dt.
  t.working = t.clock === "working" && !!buffers.wdt;
  t.ddt = t.working ? buffers.wdt : buffers.dt;
  WORKING = t.working;
  t._cache = {};
  return t;
}

export function attributeOf(t, name) {
  return t.attributes.find((a) => a.name === name || a.label === name) || null;
}

// ---------------------------------------------------------------------
// Structure helpers
// ---------------------------------------------------------------------

function caseOfEvent(t) {
  if (t._cache.coe) return t._cache.coe;
  const coe = new Int32Array(t.nEvents);
  for (let i = 0; i < t.nCases; i++) coe.fill(i, t.off[i], t.off[i + 1]);
  return (t._cache.coe = coe);
}

function actCode(t, name) {
  const i = t.activities.indexOf(name);
  return i;
}

/** [nCases] index of each case's first `code` event, or -1. */
function firstOccurrence(t, code) {
  const out = new Int32Array(t.nCases).fill(-1);
  if (code < 0) return out;
  for (let i = 0; i < t.nCases; i++) {
    for (let j = t.off[i]; j < t.off[i + 1]; j++) {
      if (t.act[j] === code) { out[i] = j; break; }
    }
  }
  return out;
}

/**
 * [nCases] index of the first `code` after event `after[i]` in the same
 * case, or -1. Ordering by index, not timestamp — see the header.
 */
function firstFollowing(t, after, code) {
  const out = new Int32Array(t.nCases).fill(-1);
  if (code < 0) return out;
  for (let i = 0; i < t.nCases; i++) {
    if (after[i] < 0) continue;
    for (let j = after[i] + 1; j < t.off[i + 1]; j++) {
      if (t.act[j] === code) { out[i] = j; break; }
    }
  }
  return out;
}

/**
 * Mean of value(j, i) over events where keep(j), per case; NaN if none.
 *
 * This is where case-weighting happens: a case with three occurrences of
 * an activity collapses to one value here, before any cross-case
 * aggregation. Mirrors engine._per_case_mean.
 */
function perCaseMean(t, keep, value) {
  const out = new Float64Array(t.nCases).fill(NaN);
  for (let i = 0; i < t.nCases; i++) {
    let sum = 0, n = 0;
    for (let j = t.off[i]; j < t.off[i + 1]; j++) {
      if (!keep(j)) continue;
      const v = value(j, i);
      if (Number.isFinite(v)) { sum += v; n++; }
    }
    if (n) out[i] = sum / n;
  }
  return out;
}

/** Previous event's duration offset within the case (on the table's
 * clock), NaN at a case's first event. */
function prevDt(t, j, i) {
  return j > t.off[i] ? t.ddt[j - 1] : NaN;
}

/** Start offset of event j on the table's clock (for durations), NaN when
 * absent/invalid. Mirror of engine._sdt(table, durations=True). */
function sdtDurOf(t, j) {
  const b = t.working && t.buffers.wsdt ? t.buffers.wsdt : t.buffers.sdt;
  if (!b) return NaN;
  const v = b[j];
  return v === SENTINEL.uint32 ? NaN : v;
}

/** Start-time delta of event j, or NaN when absent/invalid. */
function sdtOf(t, j) {
  const b = t.buffers.sdt;
  if (!b) return NaN;
  const v = b[j];
  return v === SENTINEL.uint32 ? NaN : v;
}

// ---------------------------------------------------------------------
// Per-case values
// ---------------------------------------------------------------------

export function perCaseValues(t, metric, params) {
  const p = params || {};
  const n = t.nCases;
  const out = new Float64Array(n).fill(NaN);

  switch (metric) {
    case "custom": return customValues(t, p.formula || "");
    case "duration": {
      // dt counts from the case start (the earliest start on an interval
      // log), so the last dt is earliest start to latest completion.
      for (let i = 0; i < n; i++) out[i] = t.ddt[t.off[i + 1] - 1] / DAY;
      return out;
    }
    case "eventCount": {
      for (let i = 0; i < n; i++) out[i] = t.off[i + 1] - t.off[i];
      return out;
    }
    case "caseCost": {
      // The sum of the case's costed events; none → no value.
      const cost = t.buffers.cost;
      if (!cost) return out;
      for (let i = 0; i < n; i++) {
        let sum = 0, any = false;
        for (let j = t.off[i]; j < t.off[i + 1]; j++) {
          if (Number.isFinite(cost[j])) { sum += cost[j]; any = true; }
        }
        if (any) out[i] = sum;
      }
      return out;
    }
    case "actCost": {
      // What the activity cost the case; a case that skips it → no value.
      const cost = t.buffers.cost;
      if (!cost) return out;
      const code = actCode(t, p.activity);
      for (let i = 0; i < n; i++) {
        let sum = 0, any = false;
        for (let j = t.off[i]; j < t.off[i + 1]; j++) {
          if (t.act[j] === code && Number.isFinite(cost[j])) {
            sum += cost[j]; any = true;
          }
        }
        if (any) out[i] = sum;
      }
      return out;
    }
    case "handovers":
    case "handoverKept":
    case "handoverPerformers":
    case "handoverSingle":
    case "handoverMaxDelay":
    case "handoverTotalDelay": {
      // The per-case hand-over columns (docs/handover_dashboard.md): the
      // dtype's maximum is the missing sentinel, delays are seconds.
      const [key, kind] = HANDOVER_METRICS[metric];
      const raw = t.buffers[key];
      if (!raw) return out;
      const missing = SENTINEL[raw.constructor === Uint16Array ? "uint16"
        : raw.constructor === Uint32Array ? "uint32" : "uint8"];
      for (let i = 0; i < n; i++) {
        if (raw[i] === missing) continue;
        if (kind === "time") out[i] = raw[i] / DAY;
        else if (kind === "single") out[i] = raw[i] === 0 ? 1 : 0;
        else out[i] = raw[i];
      }
      return out;
    }
    case "timeBetween": {
      const a = firstOccurrence(t, actCode(t, p.from));
      const b = firstFollowing(t, a, actCode(t, p.to));
      for (let i = 0; i < n; i++) {
        if (a[i] >= 0 && b[i] >= 0) out[i] = (t.ddt[b[i]] - t.ddt[a[i]]) / DAY;
      }
      return out;
    }
    case "rework": {
      for (let i = 0; i < n; i++) {
        const seen = new Set();
        let dup = 0;
        for (let j = t.off[i]; j < t.off[i + 1]; j++) {
          if (seen.has(t.act[j])) { dup = 1; break; }
          seen.add(t.act[j]);
        }
        out[i] = dup;
      }
      return out;
    }
    case "actRework": {
      // Among the cases performing the activity, was it performed more
      // than once? A case that skips it is missing, not zero.
      const code = actCode(t, p.activity);
      for (let i = 0; i < n; i++) {
        let c = 0;
        if (code >= 0) {
          for (let j = t.off[i]; j < t.off[i + 1]; j++) if (t.act[j] === code) c++;
        }
        out[i] = c === 0 ? NaN : (c > 1 ? 1 : 0);
      }
      return out;
    }
    case "actFreq":
    case "actPresence":
    case "actRepeats": {
      const code = actCode(t, p.activity);
      for (let i = 0; i < n; i++) {
        let c = 0;
        if (code >= 0) {
          for (let j = t.off[i]; j < t.off[i + 1]; j++) if (t.act[j] === code) c++;
        }
        out[i] = metric === "actFreq" ? c
          : metric === "actPresence" ? (c > 0 ? 1 : 0)
            : Math.max(c - 1, 0);
      }
      return out;
    }
    case "actSojourn": {
      const code = actCode(t, p.activity);
      return perCaseMeanFor(t, code, (j, i) => (t.ddt[j] - prevDt(t, j, i)) / DAY);
    }
    case "actService": {
      if (!t.buffers.sdt) return out;
      const code = actCode(t, p.activity);
      const own = t.working ? t.buffers.wsvc : null;
      if (own) {
        // Each event's own time on its performer's calendar (#175).
        return perCaseMeanFor(t, code, (j) =>
          own[j] === SENTINEL.uint32 ? NaN : own[j] / DAY);
      }
      return perCaseMeanFor(t, code, (j) => (t.ddt[j] - sdtDurOf(t, j)) / DAY);
    }
    case "actWaiting": {
      if (!t.buffers.sdt) return out;
      const code = actCode(t, p.activity);
      // An activity that started before the previous event finished (two
      // overlapping in a case) waited for nothing: 0, as in the model's
      // edge waits and the hand-over delays.
      return perCaseMeanFor(t, code, (j, i) =>
        Math.max(0, sdtDurOf(t, j) - prevDt(t, j, i)) / DAY);
    }
    case "edgeFreq":
    case "edgeTime":
    case "edgeShare": {
      const src = actCode(t, p.from), tgt = actCode(t, p.to);
      if (src < 0 || tgt < 0) {
        return metric === "edgeFreq" ? new Float64Array(n) : out;
      }
      for (let i = 0; i < n; i++) {
        let count = 0, sum = 0, reached = false;
        for (let j = t.off[i]; j < t.off[i + 1]; j++) {
          if (t.act[j] !== src) continue;
          reached = true;
          if (j + 1 < t.off[i + 1] && t.act[j + 1] === tgt) {
            count++;
            sum += (t.ddt[j + 1] - t.ddt[j]) / DAY;
          }
        }
        if (metric === "edgeFreq") out[i] = count;
        else if (metric === "edgeTime") out[i] = count ? sum / count : NaN;
        // edgeShare: cases that never reach `from` are not in the
        // denominator at all, so they stay NaN rather than becoming 0.
        else out[i] = reached ? (count > 0 ? 1 : 0) : NaN;
      }
      return out;
    }
  }
  if (SERIES_METRICS.includes(metric)) {
    throw new Error(`${metric} is a series metric — call seriesValues()`);
  }
  throw new Error(`Unknown metric ${metric}`);
}

function perCaseMeanFor(t, code, value) {
  if (code < 0) return new Float64Array(t.nCases).fill(NaN);
  return perCaseMean(t, (j) => t.act[j] === code, value);
}

// ---------------------------------------------------------------------
// Aggregation
// ---------------------------------------------------------------------

/** Linear-interpolation percentile — mirrors engine.percentile exactly. */
export function percentile(values, q) {
  const v = Array.from(values).filter(Number.isFinite).sort((a, b) => a - b);
  const n = v.length;
  if (n === 0) return null;
  if (n === 1) return v[0];
  const pos = q * (n - 1);
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  if (lo === hi) return v[lo];
  return v[lo] + (v[hi] - v[lo]) * (pos - lo);
}

export function aggregate(values, kind) {
  const v = Array.from(values).filter(Number.isFinite);
  if (!v.length) return null;
  switch (kind) {
    case "share": return (100 * v.filter((x) => x !== 0).length) / v.length;
    case "sum": return v.reduce((s, x) => s + x, 0);
    case "min": return Math.min(...v);
    case "max": return Math.max(...v);
    case "median": return percentile(v, 0.5);
    case "p90": return percentile(v, 0.9);
    case "avg": return v.reduce((s, x) => s + x, 0) / v.length;
    default: throw new Error(`Unknown aggregation ${kind}`);
  }
}

//: A histogram of ≤ this many equal-width bins for continuous data; an
//: integer metric with a span no wider than HIST_INT_MAX gets one bar per
//: value instead. Kept identical in engine.py so the two agree.
const HIST_BINS = 20;
const HIST_INT_MAX = 40;

/**
 * A histogram of the finite per-case values — mirrors engine._histogram.
 *
 * Returns ``{bins: [{lo, hi, count}], min, max, n, integer}``. Small
 * whole-number metrics (a count with a narrow range) get one bar per
 * value (``lo === hi``); everything else gets ``HIST_BINS`` equal-width
 * bins. All arithmetic is plain IEEE double and the bin index is a
 * ``floor``, so the Python and JS results are identical.
 */
export function histogram(values) {
  const v = Array.from(values).filter(Number.isFinite);
  const n = v.length;
  if (!n) return { bins: [], min: null, max: null, n: 0, integer: false };
  let mn = v[0], mx = v[0];
  for (const x of v) { if (x < mn) mn = x; if (x > mx) mx = x; }
  const allInt = v.every((x) => Number.isInteger(x));

  if (mn === mx) {
    return { bins: [{ lo: mn, hi: mx, count: n }], min: mn, max: mx,
             n, integer: allInt };
  }
  if (allInt && (mx - mn) <= HIST_INT_MAX) {
    const bins = [];
    for (let k = mn; k <= mx; k++) {
      bins.push({ lo: k, hi: k, count: v.filter((x) => x === k).length });
    }
    return { bins, min: mn, max: mx, n, integer: true };
  }
  const binw = (mx - mn) / HIST_BINS;
  const counts = new Array(HIST_BINS).fill(0);
  for (const x of v) {
    let idx = Math.floor((x - mn) / binw);
    if (idx < 0) idx = 0;
    if (idx >= HIST_BINS) idx = HIST_BINS - 1;
    counts[idx]++;
  }
  const bins = counts.map((c, i) => ({
    lo: mn + i * binw, hi: mn + (i + 1) * binw, count: c,
  }));
  return { bins, min: mn, max: mx, n, integer: false };
}

//: Outliers beyond this count are summarised rather than each shipped —
//: a box plot with 4,000 dots is a smear, not a chart.
const BOX_OUTLIER_CAP = 100;

/**
 * Tukey box-plot statistics for the finite per-case values — mirrors
 * engine._box_stats.
 *
 * Returns the five-number summary plus 1.5·IQR fences, the whisker ends
 * (the extreme values *inside* the fences) and the outliers beyond them
 * (capped, with a full count). Quartiles use :func:`percentile`, so they
 * match everywhere the engine reports a median or p90.
 */
export function boxStats(values) {
  const v = Array.from(values).filter(Number.isFinite).sort((a, b) => a - b);
  const n = v.length;
  const empty = {
    n: 0, min: null, q1: null, median: null, q3: null, max: null,
    whiskerLo: null, whiskerHi: null, outliers: [], nOutliers: 0,
  };
  if (!n) return empty;

  const q1 = percentile(v, 0.25), median = percentile(v, 0.5),
        q3 = percentile(v, 0.75);
  const iqr = q3 - q1;
  const loF = q1 - 1.5 * iqr, hiF = q3 + 1.5 * iqr;

  let whiskerLo = v[n - 1], whiskerHi = v[0];
  for (const x of v) if (x >= loF) { whiskerLo = x; break; }
  for (let i = n - 1; i >= 0; i--) if (v[i] <= hiF) { whiskerHi = v[i]; break; }

  const outliers = v.filter((x) => x < loF || x > hiF);
  return {
    n, min: v[0], q1, median, q3, max: v[n - 1],
    whiskerLo, whiskerHi,
    outliers: outliers.slice(0, BOX_OUTLIER_CAP), nOutliers: outliers.length,
  };
}

/**
 * ``[minISODate, maxISODate]`` over the case start timestamps — the
 * bounds the date-range filter's inputs open with. A UI helper (no
 * engine.py mirror): the date *filter* itself already exists in both
 * engines; this only seeds sensible min/max/value for the picker.
 */
export function dateSpan(t) {
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i < t.nCases; i++) {
    const s = t.starts[i];
    if (Number.isFinite(s)) { if (s < lo) lo = s; if (s > hi) hi = s; }
  }
  if (!Number.isFinite(lo)) return [null, null];
  const iso = (sec) => new Date(sec * 1000).toISOString().slice(0, 10);
  return [iso(lo), iso(hi)];
}

// ---------------------------------------------------------------------
// Targets
// ---------------------------------------------------------------------

export function targetState(value, target) {
  if (value == null || !target || !target.on) return null;
  const goal = +target.value;
  const warn = target.warn == null ? goal : +target.warn;
  if (target.dir === ">=") {
    if (value >= goal) return "met";
    return value >= warn ? "risk" : "missed";
  }
  if (value <= goal) return "met";
  return value <= warn ? "risk" : "missed";
}

export function worstState(states) {
  const present = states.filter(Boolean);
  return STATE_ORDER.find((s) => present.includes(s)) || null;
}

// ---------------------------------------------------------------------
// Case-level derived columns
// ---------------------------------------------------------------------

export function caseResource(t) {
  const res = t.buffers.res;
  if (!res) return null;
  const out = new Int32Array(t.nCases);
  for (let i = 0; i < t.nCases; i++) {
    const v = res[t.off[i]];
    out[i] = v === SENTINEL[res.constructor === Uint8Array ? "uint8"
      : res.constructor === Uint16Array ? "uint16" : "uint32"] ? -1 : v;
  }
  return out;
}

function caseEnd(t, i) {
  return t.starts[i] + t.dt[t.off[i + 1] - 1];
}

function variantCodes(t) {
  if (t._cache.variant) return t._cache.variant;
  const keys = [];
  for (let i = 0; i < t.nCases; i++) {
    keys.push(Array.from(t.act.subarray(t.off[i], t.off[i + 1])).join(","));
  }
  const counts = new Map();
  for (const k of keys) counts.set(k, (counts.get(k) || 0) + 1);
  // Rank by descending count, ties broken by the key — same order as the
  // Python engine, so v1 means the same variant in both.
  const ranked = [...counts.keys()].sort(
    (a, b) => (counts.get(b) - counts.get(a)) || (a < b ? -1 : a > b ? 1 : 0));
  const order = new Map(ranked.map((k, i) => [k, i]));
  const codes = new Int32Array(keys.map((k) => order.get(k)));
  const labels = ranked.map((_, i) => `v${i + 1}`);
  const seqs = ranked.map((k) =>
    k.split(",").map((c) => t.activities[+c]).join(" → "));
  return (t._cache.variant = { codes, labels, seqs });
}

// ---------------------------------------------------------------------
// Segmentation
// ---------------------------------------------------------------------

/**
 * The activities most cases start and end with.
 *
 * Used to seed the composer's from/to pickers. Defaulting to the first
 * two activities alphabetically ("Amend Assessment" -> "Amend Claim" on
 * ClaimsPaymentLog) picks a pair that never co-occurs, so the composer
 * opens showing "—" and the user's first impression is of a broken
 * metric. The log's dominant start and end give a real number instead.
 */
export function commonEndpoints(t) {
  if (t._cache.endpoints) return t._cache.endpoints;
  const first = new Map(), last = new Map();
  for (let i = 0; i < t.nCases; i++) {
    if (t.off[i] === t.off[i + 1]) continue;
    const a = t.act[t.off[i]], b = t.act[t.off[i + 1] - 1];
    first.set(a, (first.get(a) || 0) + 1);
    last.set(b, (last.get(b) || 0) + 1);
  }
  const top = (m) => [...m.entries()].sort((x, y) => y[1] - x[1])[0];
  const f = top(first), l = top(last);
  const out = {
    from: f ? t.activities[f[0]] : t.activities[0],
    to: l ? t.activities[l[0]] : t.activities[t.activities.length - 1],
  };
  // A one-activity log, or one where the same activity dominates both
  // ends, would otherwise default from === to (a guaranteed zero).
  if (out.from === out.to && t.activities.length > 1) {
    out.to = t.activities.find((a) => a !== out.from);
  }
  return (t._cache.endpoints = out);
}

export function segmentAxes(t) {
  const axes = TIME_AXES.map((a) => ({
    id: a, label: a[0].toUpperCase() + a.slice(1), group: "time",
  }));
  if (t.buffers.res) {
    axes.push({ id: "resource", label: "Resource (first event)", group: "log" });
  }
  axes.push({ id: "variant", label: "Variant", group: "log" });
  for (const a of t.attributes) {
    axes.push({ id: `attr:${a.name}`, label: a.label, group: "attribute" });
  }
  return axes;
}

const pad2 = (x) => String(x).padStart(2, "0");

export function segmentKeys(t, axis) {
  const n = t.nCases;
  if (!axis || axis === "none") {
    return { codes: new Int32Array(n), labels: ["all"] };
  }
  const codes = new Int32Array(n).fill(-1);

  if (axis === "weekday") {
    for (let i = 0; i < n; i++) {
      // getUTCDay is Sunday-first; the engine's week is Monday-first.
      codes[i] = (new Date(t.starts[i] * 1000).getUTCDay() + 6) % 7;
    }
    return { codes, labels: WEEKDAYS.slice() };
  }

  if (axis === "year" || axis === "month" || axis === "quarter") {
    const keys = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      const d = new Date(t.starts[i] * 1000);
      const y = d.getUTCFullYear(), m = d.getUTCMonth();
      keys[i] = axis === "year" ? y : axis === "month" ? y * 12 + m
        : y * 4 + Math.floor(m / 3);
    }
    const uniq = [...new Set(keys)].sort((a, b) => a - b);
    const pos = new Map(uniq.map((k, i) => [k, i]));
    for (let i = 0; i < n; i++) codes[i] = pos.get(keys[i]);
    const labels = uniq.map((k) =>
      axis === "year" ? String(k)
        : axis === "month" ? `${Math.floor(k / 12)}-${pad2((k % 12) + 1)}`
          : `${Math.floor(k / 4)}-Q${(k % 4) + 1}`);
    return { codes, labels };
  }

  if (axis === "resource") {
    const res = caseResource(t);
    if (!res) return { codes, labels: [] };
    return { codes: res, labels: t.resources.slice() };
  }

  if (axis === "variant") {
    const v = variantCodes(t);
    return { codes: v.codes, labels: v.labels };
  }

  if (axis.startsWith("attr:")) {
    const attr = attributeOf(t, axis.slice(5));
    if (!attr) return { codes, labels: [] };
    const buf = t.buffers[attr.buffer];
    if (!buf) return { codes, labels: [] };
    if (attr.type === "integer") {
      if (!attr.bins || !attr.bins.length) return { codes, labels: [] };
      const bins = attr.bins;
      const lo = bins[0].lo, hi = bins[bins.length - 1].hi;
      for (let i = 0; i < n; i++) {
        const v = buf[i];
        if (!Number.isFinite(v) || v < lo || v > hi) { codes[i] = -1; continue; }
        // Bins are [lo, hi) with the last closed on both ends.
        let k = bins.length - 1;
        for (let b = 0; b < bins.length - 1; b++) {
          if (v < bins[b + 1].lo) { k = b; break; }
        }
        codes[i] = k;
      }
      return { codes, labels: bins.map((b) => b.label) };
    }
    const sent = SENTINEL[buf.constructor === Uint8Array ? "uint8"
      : buf.constructor === Uint16Array ? "uint16" : "uint32"];
    for (let i = 0; i < n; i++) codes[i] = buf[i] === sent ? -1 : buf[i];
    return { codes, labels: (attr.values || []).slice() };
  }

  throw new Error(`Unknown segmentation axis ${axis}`);
}

// ---------------------------------------------------------------------
// Filters
// ---------------------------------------------------------------------

export function applyFilters(t, filters) {
  const mask = new Uint8Array(t.nCases).fill(1);
  for (const f of filters || []) {
    const m = oneFilter(t, f);
    for (let i = 0; i < t.nCases; i++) if (!m[i]) mask[i] = 0;
  }
  return mask;
}

function negate(m, op) {
  if (op !== "not") return m;
  const out = new Uint8Array(m.length);
  for (let i = 0; i < m.length; i++) out[i] = m[i] ? 0 : 1;
  return out;
}

function oneFilter(t, f) {
  const n = t.nCases;
  const field = f.field || "";
  const op = f.op || "is";
  const value = f.value;
  const mask = new Uint8Array(n);

  if (field === "contains") {
    const first = firstOccurrence(t, actCode(t, value));
    for (let i = 0; i < n; i++) mask[i] = first[i] >= 0 ? 1 : 0;
    return negate(mask, op);
  }

  if (field === "date") {
    const [lo, hi] = value || [null, null];
    const loT = lo ? Date.parse(lo + "T00:00:00Z") / 1000 : null;
    // Inclusive of the whole final period, matching the Python engine:
    // "2012-12" means through the end of December.
    const hiT = hi ? endOfPeriod(hi) : null;
    for (let i = 0; i < n; i++) {
      const s = t.starts[i];
      mask[i] = (loT == null || s >= loT) && (hiT == null || s < hiT) ? 1 : 0;
    }
    return mask;
  }

  if (field === "resource") {
    const res = caseResource(t);
    if (!res) return mask.fill(1);
    const wanted = (Array.isArray(value) ? value : [value])
      .map((v) => t.resources.indexOf(v)).filter((i) => i >= 0);
    for (let i = 0; i < n; i++) mask[i] = wanted.includes(res[i]) ? 1 : 0;
    return negate(mask, op);
  }

  if (field === "segment") {
    if (value[0] === ACTIVITY_AXIS) {
      // Drilling into an activity's bar or row: the cases that contain it.
      const first = firstOccurrence(t, actCode(t, value[1]));
      for (let i = 0; i < n; i++) mask[i] = first[i] >= 0 ? 1 : 0;
      return negate(mask, op);
    }
    const { codes, labels } = segmentKeys(t, value[0]);
    const k = labels.indexOf(value[1]);
    if (k < 0) return mask;
    for (let i = 0; i < n; i++) mask[i] = codes[i] === k ? 1 : 0;
    return negate(mask, op);
  }

  if (field.startsWith("attr:")) {
    const attr = attributeOf(t, field.slice(5));
    if (!attr) return mask.fill(1);
    const buf = t.buffers[attr.buffer];
    if (!buf) return mask.fill(1);
    if (attr.type === "integer") {
      for (let i = 0; i < n; i++) {
        const v = buf[i];
        if (!Number.isFinite(v)) { mask[i] = 0; continue; }
        let ok;
        if (op === "between") ok = v >= +value[0] && v <= +value[1];
        else if (op === ">") ok = v > +value;
        else if (op === ">=") ok = v >= +value;
        else if (op === "<") ok = v < +value;
        else if (op === "<=") ok = v <= +value;
        else if (op === "is") ok = v === +value;
        else if (op === "not") ok = v !== +value;
        else throw new Error(`Bad op ${op} for numeric attribute`);
        mask[i] = ok ? 1 : 0;
      }
      return mask;
    }
    const vals = attr.values || [];
    const wanted = (Array.isArray(value) ? value : [value])
      .map((v) => vals.indexOf(String(v))).filter((i) => i >= 0);
    for (let i = 0; i < n; i++) mask[i] = wanted.includes(buf[i]) ? 1 : 0;
    return negate(mask, op);
  }

  throw new Error(`Unknown filter field ${field}`);
}

function endOfPeriod(iso) {
  // "2012" -> end of 2012, "2012-12" -> end of December, else next day.
  const parts = String(iso).split("-");
  const d = new Date(Date.parse(
    parts.length === 1 ? `${parts[0]}-01-01T00:00:00Z`
      : parts.length === 2 ? `${parts[0]}-${pad2(parts[1])}-01T00:00:00Z`
        : `${iso}T00:00:00Z`));
  if (parts.length === 1) d.setUTCFullYear(d.getUTCFullYear() + 1);
  else if (parts.length === 2) d.setUTCMonth(d.getUTCMonth() + 1);
  else d.setUTCDate(d.getUTCDate() + 1);
  return d.getTime() / 1000;
}

// ---------------------------------------------------------------------
// Series metrics
// ---------------------------------------------------------------------

export function seriesValues(t, metric, mask) {
  if (!SERIES_METRICS.includes(metric)) {
    throw new Error(`${metric} is not a series metric`);
  }
  const starts = [], ends = [];
  for (let i = 0; i < t.nCases; i++) {
    if (mask && !mask[i]) continue;
    starts.push(t.starts[i]);
    ends.push(caseEnd(t, i));
  }
  if (!starts.length) return [];

  const lo = new Date(Math.min(...starts) * 1000);
  const hi = new Date(Math.max(...ends) * 1000);
  const months = [];
  const d = new Date(Date.UTC(lo.getUTCFullYear(), lo.getUTCMonth(), 1));
  const last = Date.UTC(hi.getUTCFullYear(), hi.getUTCMonth(), 1);
  while (d.getTime() <= last) {
    months.push(new Date(d.getTime()));
    d.setUTCMonth(d.getUTCMonth() + 1);
  }
  const bounds = months.map((m) => m.getTime() / 1000);

  const out = [];
  if (metric === "wip") {
    const ss = starts.slice().sort((a, b) => a - b);
    const es = ends.slice().sort((a, b) => a - b);
    for (let k = 0; k < bounds.length; k++) {
      out.push({
        label: monthLabel(months[k]),
        value: upperBound(ss, bounds[k]) - upperBound(es, bounds[k]),
      });
    }
    return out;
  }
  const which = (metric === "arrivalRate" ? starts : ends)
    .slice().sort((a, b) => a - b);
  for (let k = 0; k < bounds.length; k++) {
    const nextD = new Date(months[k].getTime());
    nextD.setUTCMonth(nextD.getUTCMonth() + 1);
    const next = nextD.getTime() / 1000;
    out.push({
      label: monthLabel(months[k]),
      value: lowerBound(which, next) - lowerBound(which, bounds[k]),
    });
  }
  return out;
}

const monthLabel = (d) => `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}`;

/** Count of entries <= x in a sorted array (numpy searchsorted 'right'). */
function upperBound(sorted, x) {
  let lo = 0, hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid] <= x) lo = mid + 1; else hi = mid;
  }
  return lo;
}

/** Count of entries < x in a sorted array (numpy searchsorted 'left'). */
function lowerBound(sorted, x) {
  let lo = 0, hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid] < x) lo = mid + 1; else hi = mid;
  }
  return lo;
}

// ---------------------------------------------------------------------
// Formatting
// ---------------------------------------------------------------------

/**
 * Round half away from zero — 5.25 -> 5.3, 1234.5 -> 1235.
 *
 * Mirrors engine.round_half_away. Neither language's default agrees with
 * the other's: Python's round/%.1f round half to even, JS's toFixed
 * rounds half up. Both engines therefore implement this rule explicitly,
 * rather than each printing whatever its runtime happens to do.
 */
export function roundHalfAway(value, digits = 0) {
  if (value == null || !Number.isFinite(value)) return value;
  const m = Math.pow(10, digits);
  return Math.sign(value) * Math.floor(Math.abs(value) * m + 0.5) / m;
}

const withSeparators = (v) => roundHalfAway(v).toLocaleString("en-US");

// A duration given in DAYS, shown in the largest legible unit (days →
// hours → minutes → seconds) so a short duration reads "2.4 h" or "43 m",
// not "0.0 d". Mirrors fmt_days in engine.py.
export function fmtDays(value) {
  if (WORKING) {
    const h = value * 24;
    return Math.abs(h) >= 100
      ? `${withSeparators(h)} work-h`
      : `${roundHalfAway(h, 1).toFixed(1)} work-h`;
  }
  const a = Math.abs(value);
  if (a >= 1) {
    return a >= 100
      ? `${withSeparators(value)} d`
      : `${roundHalfAway(value, 1).toFixed(1)} d`;
  }
  if (a * 24 >= 1) return `${roundHalfAway(value * 24, 1).toFixed(1)} h`;
  if (a * 1440 >= 1) return `${roundHalfAway(value * 1440, 1).toFixed(1)} m`;
  return `${withSeparators(value * 86400)} s`;
}

export function fmt(value, unit) {
  if (value == null || !Number.isFinite(value)) return "—";
  if (unit === "%") return roundHalfAway(value, 1).toFixed(1) + "%";
  if (unit === "d") return fmtDays(value);
  if (unit === "cost") {
    // Money keeps its cents, with thousands separators (engine.fmt).
    return roundHalfAway(value, 2).toLocaleString("en-US", {
      minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return withSeparators(value);
}

/**
 * Garnet heat ramp.
 *
 * This is the one colour the CSS tokens cannot reach — it is a
 * continuous function of the value, not a fixed swatch — so the two
 * themes are spelled out here instead.
 *
 * Light: near-white to garnet, ink text flipping to white past ~55%
 * where the background gets too dark to read against.
 *
 * Dark: the cold end sits just above the card rather than going white
 * (a grid of near-white cells on a dark page is a glare panel, and it
 * would invert the meaning — cold values would shout). The hot end is
 * the true garnet, and light text reads on both ends, so there is no
 * flip.
 */
export const PALETTES = [
  ["default", "Default colours"],
  ["cvd", "Colour-deficiency safe"],
  ["contrast", "High contrast"],
];

/**
 * The ramps of the two alternative palettes, as [cold rgb, hot rgb, the
 * share past which the text flips, text below, text above]. "cvd" stays
 * on the blue-yellow axis, which the common colour-vision deficiencies
 * keep; "contrast" runs between the page's two extremes.
 */
const HEAT_RAMPS = {
  cvd: {
    light: [[253, 246, 205], [0, 45, 110], 0.5, "#1c1b1a", "#fff"],
    dark: [[34, 38, 46], [86, 180, 233], 0.6, "#f0eee9", "#0b0d10"],
  },
  contrast: {
    light: [[255, 255, 255], [0, 0, 0], 0.45, "#000", "#fff"],
    dark: [[0, 0, 0], [255, 255, 255], 0.5, "#fff", "#000"],
  },
};

export function heat(u, dark, palette) {
  const mix = (a, b) => Math.round(a + (b - a) * u);
  const ramp = HEAT_RAMPS[palette];
  if (ramp) {
    const [lo, hi, flip, below, above] = ramp[dark ? "dark" : "light"];
    return {
      bg: `rgb(${mix(lo[0], hi[0])},${mix(lo[1], hi[1])},${mix(lo[2], hi[2])})`,
      fg: u > flip ? above : below,
    };
  }
  if (dark) {
    return {
      bg: `rgb(${mix(34, 143)},${mix(38, 0)},${mix(46, 26)})`,
      fg: "#f0eee9",
    };
  }
  return {
    bg: `rgb(${mix(247, 143)},${mix(236, 0)},${mix(238, 26)})`,
    fg: u > 0.55 ? "#fff" : "#1c1b1a",
  };
}

// ---------------------------------------------------------------------
// The ƒ custom-metric grammar
//
// Mirror of pm4py_ucm/algo/dashboards/formula.py — same tokenizer,
// parser and evaluator, pinned by the parity test. A custom metric is a
// per-case expression over a single value type (number or null); strings
// appear only as the names inside a call. See the Python module's
// docstring for the grammar and the reasoning.
// ---------------------------------------------------------------------

export const FORMULA_FUNCTIONS = {
  duration: 0, contains: 1, count: 1, time_between: 2, timestamp: 1, attr: 1,
  has_value: 1,
  // -1 = one or more arguments (any of these activities).
  starts_with: -1, ends_with: -1,
};
const FORMULA_TIME_FUNCS = new Set(["duration", "time_between", "timestamp"]);
const FORMULA_KEYWORDS = new Set(["where", "and", "or", "not"]);
const FORMULA_CMP = new Set(["==", "!=", ">", ">=", "<", "<="]);

export class FormulaError extends Error {}

function formulaTokenize(text) {
  const toks = [];
  let i = 0;
  const n = text.length;
  const isDigit = (c) => c >= "0" && c <= "9";
  const isAlpha = (c) => /[A-Za-z_]/.test(c);
  while (i < n) {
    const c = text[i];
    if (c === " " || c === "\t" || c === "\r" || c === "\n") { i++; continue; }
    if (c === "(" || c === ")") {
      toks.push({ kind: c === "(" ? "lparen" : "rparen", value: c, pos: i });
      i++; continue;
    }
    if (c === ",") { toks.push({ kind: "comma", value: c, pos: i }); i++; continue; }
    if (c === '"' || c === "'") {
      let j = i + 1;
      while (j < n && text[j] !== c) j++;
      if (j >= n) throw new FormulaError(`Unclosed string starting at position ${i}.`);
      toks.push({ kind: "str", value: text.slice(i + 1, j), pos: i });
      i = j + 1; continue;
    }
    if (isDigit(c) || (c === "." && i + 1 < n && isDigit(text[i + 1]))) {
      let j = i;
      while (j < n && (isDigit(text[j]) || text[j] === ".")) j++;
      const v = Number(text.slice(i, j));
      if (!Number.isFinite(v)) throw new FormulaError(`Bad number ${text.slice(i, j)}.`);
      toks.push({ kind: "num", value: v, pos: i });
      i = j; continue;
    }
    if (isAlpha(c)) {
      let j = i;
      while (j < n && /[A-Za-z0-9_]/.test(text[j])) j++;
      const word = text.slice(i, j);
      toks.push({ kind: FORMULA_KEYWORDS.has(word) ? "kw" : "ident",
        value: word, pos: i });
      i = j; continue;
    }
    const two = text.slice(i, i + 2);
    if (["==", "!=", ">=", "<="].includes(two)) {
      toks.push({ kind: "op", value: two, pos: i }); i += 2; continue;
    }
    if ("+-*/><".includes(c)) { toks.push({ kind: "op", value: c, pos: i }); i++; continue; }
    if (c === "=") throw new FormulaError(`Use == for comparison, not = (position ${i}).`);
    throw new FormulaError(`Unexpected character ${c} at position ${i}.`);
  }
  toks.push({ kind: "end", value: null, pos: text.length });
  return toks;
}

class FormulaParser {
  constructor(toks) { this.toks = toks; this.i = 0; }
  peek() { return this.toks[this.i]; }
  next() { return this.toks[this.i++]; }
  expect(kind, what) {
    const t = this.peek();
    if (t.kind !== kind) {
      throw new FormulaError(`Expected ${what} but found ${t.value == null ? "end of formula" : t.value}.`);
    }
    return this.next();
  }
  parse() {
    let node = this.orExpr();
    if (this.peek().kind === "kw" && this.peek().value === "where") {
      this.next();
      node = { t: "where", e: node, cond: this.orExpr() };
    }
    if (this.peek().kind !== "end") {
      throw new FormulaError(`Unexpected ${this.peek().value} after the formula.`);
    }
    return node;
  }
  orExpr() {
    let node = this.andExpr();
    while (this.peek().kind === "kw" && this.peek().value === "or") {
      this.next(); node = { t: "logic", op: "or", l: node, r: this.andExpr() };
    }
    return node;
  }
  andExpr() {
    let node = this.notExpr();
    while (this.peek().kind === "kw" && this.peek().value === "and") {
      this.next(); node = { t: "logic", op: "and", l: node, r: this.notExpr() };
    }
    return node;
  }
  notExpr() {
    if (this.peek().kind === "kw" && this.peek().value === "not") {
      this.next(); return { t: "not", e: this.notExpr() };
    }
    return this.comparison();
  }
  comparison() {
    const node = this.additive();
    const t = this.peek();
    if (t.kind === "op" && FORMULA_CMP.has(t.value)) {
      this.next(); return { t: "cmp", op: t.value, l: node, r: this.additive() };
    }
    return node;
  }
  additive() {
    let node = this.term();
    while (this.peek().kind === "op" && (this.peek().value === "+" || this.peek().value === "-")) {
      const op = this.next().value; node = { t: "bin", op, l: node, r: this.term() };
    }
    return node;
  }
  term() {
    let node = this.unary();
    while (this.peek().kind === "op" && (this.peek().value === "*" || this.peek().value === "/")) {
      const op = this.next().value; node = { t: "bin", op, l: node, r: this.unary() };
    }
    return node;
  }
  unary() {
    if (this.peek().kind === "op" && this.peek().value === "-") {
      this.next(); return { t: "neg", e: this.unary() };
    }
    return this.primary();
  }
  primary() {
    const t = this.peek();
    if (t.kind === "num") { this.next(); return { t: "num", v: t.value }; }
    if (t.kind === "lparen") {
      this.next(); const node = this.orExpr(); this.expect("rparen", "a closing )");
      return node;
    }
    if (t.kind === "ident") return this.call();
    if (t.kind === "str") {
      // Only meaningful as one side of a categorical == / != against an
      // attr(...); formulaValidate enforces that after the parse.
      this.next(); return { t: "str", v: t.value };
    }
    throw new FormulaError(`Expected a number or a function, found ${t.value == null ? "end of formula" : t.value}.`);
  }
  call() {
    const name = this.next().value;
    if (!(name in FORMULA_FUNCTIONS)) {
      throw new FormulaError(`Unknown function ${name}. Available: ${Object.keys(FORMULA_FUNCTIONS).sort().join(", ")}.`);
    }
    this.expect("lparen", `( after ${name}`);
    const args = [];
    if (this.peek().kind !== "rparen") {
      args.push(this.arg());
      while (this.peek().kind === "comma") { this.next(); args.push(this.arg()); }
    }
    this.expect("rparen", `a closing ) for ${name}(`);
    const want = FORMULA_FUNCTIONS[name];
    if (want < 0) {
      if (!args.length) throw new FormulaError(`${name}() takes at least one activity, got none.`);
    } else if (args.length !== want) {
      throw new FormulaError(`${name}() takes ${want} argument${want === 1 ? "" : "s"}, got ${args.length}.`);
    }
    return { t: "call", fn: name, args };
  }
  arg() {
    const t = this.peek();
    if (t.kind === "str") { this.next(); return { t: "str", v: t.value }; }
    throw new FormulaError('A function argument must be a quoted name like "Payment".');
  }
}

/** The attribute name if `node` is an attr("…") call, else null. */
function formulaAttrName(node) {
  if (node && node.t === "call" && node.fn === "attr" && node.args
      && node.args[0] && node.args[0].t === "str") return node.args[0].v;
  return null;
}

/** [attr_name, string_value] when one side is attr("…") and the other a
 *  quoted string (a categorical equality), else null. */
function formulaCategoricalOperands(l, r) {
  let name = formulaAttrName(l);
  if (name !== null && r && r.t === "str") return [name, r.v];
  name = formulaAttrName(r);
  if (name !== null && l && l.t === "str") return [name, l.v];
  return null;
}

/** Reject a quoted string used anywhere but as the operand of a categorical
 *  == / != . Function-argument strings live in node.args (an array) and are
 *  never visited. Mirror of formula._validate. */
function formulaValidate(node) {
  if (node.t === "cmp" && formulaCategoricalOperands(node.l, node.r)) {
    if (node.op !== "==" && node.op !== "!=") {
      throw new FormulaError(`A quoted value can only be compared with == or !=, not ${node.op}.`);
    }
    for (const child of [node.l, node.r]) if (child.t !== "str") formulaValidate(child);
    return;
  }
  if (node.t === "str") {
    throw new FormulaError(`A quoted value like "${node.v}" is only a value when compared to a categorical attribute with == or !=, e.g. attr("Channel") == "Web".`);
  }
  for (const k of Object.keys(node)) {
    const v = node[k];
    if (v && typeof v === "object" && !Array.isArray(v)) formulaValidate(v);
  }
}

export function parseFormula(text) {
  if (!text || !text.trim()) throw new FormulaError("The formula is empty.");
  const ast = new FormulaParser(formulaTokenize(text)).parse();
  formulaValidate(ast);
  return ast;
}

function formulaReferencesTime(node) {
  if (node.t === "call") return FORMULA_TIME_FUNCS.has(node.fn);
  for (const k of Object.keys(node)) {
    const v = node[k];
    if (v && typeof v === "object" && !Array.isArray(v) && formulaReferencesTime(v)) return true;
  }
  for (const a of node.args || []) if (formulaReferencesTime(a)) return true;
  return false;
}

export function formulaResultType(ast) {
  const top = ast.t === "where" ? ast.e : ast;
  if (top.t === "cmp" || top.t === "logic" || top.t === "not") return "percent";
  if (top.t === "call" && ["contains", "starts_with", "ends_with", "has_value"].includes(top.fn)) return "percent";
  if (formulaReferencesTime(ast)) return "time";
  return "count";
}

function formulaStringArgs(node, fn, out) {
  if (node.t === "call" && node.fn === fn) {
    for (const a of node.args) if (a.t === "str") out.push(a.v);
  }
  for (const k of Object.keys(node)) {
    const v = node[k];
    if (v && typeof v === "object" && !Array.isArray(v)) formulaStringArgs(v, fn, out);
  }
  for (const a of node.args || []) formulaStringArgs(a, fn, out);
  return out;
}

function formulaPairs(node, out) {
  if (node.t === "call" && node.fn === "time_between") {
    const [a, b] = node.args;
    if (a.t === "str" && b.t === "str") out.push([a.v, b.v]);
  }
  for (const k of Object.keys(node)) {
    const v = node[k];
    if (v && typeof v === "object" && !Array.isArray(v)) formulaPairs(v, out);
  }
  for (const a of node.args || []) formulaPairs(a, out);
  return out;
}

/** Names the formula uses that the log lacks — a soft editor warning. */
export function formulaUnknownNames(ast, activities, attributes) {
  const acts = new Set(activities), attrs = new Set(attributes);
  const usedActs = new Set();
  for (const fn of ["contains", "count", "timestamp", "starts_with", "ends_with"]) {
    formulaStringArgs(ast, fn, []).forEach((x) => usedActs.add(x));
  }
  for (const [a, b] of formulaPairs(ast, [])) { usedActs.add(a); usedActs.add(b); }
  const missing = [...usedActs].filter((a) => !acts.has(a)).sort();
  const usedAttrs = new Set([...formulaStringArgs(ast, "attr", []),
    ...formulaStringArgs(ast, "has_value", [])]);
  for (const a of [...usedAttrs].sort()) if (!attrs.has(a)) missing.push(`attr:${a}`);
  return missing;
}

/** Per-case value array for a formula AST; NaN is null. Mirrors evaluate(). */
export function evaluateFormula(ast, base, nCases) {
  const filled = (v) => { const a = new Float64Array(nCases); a.fill(v); return a; };
  const ev = (node) => {
    switch (node.t) {
      case "num": return filled(node.v);
      case "str":
        throw new FormulaError(`A quoted value like "${node.v}" is only a value when compared to a categorical attribute with == or !=, e.g. attr("Channel") == "Web".`);
      case "call": {
        const args = node.args.map((a) => a.v);
        return Float64Array.from(base[node.fn](...args));
      }
      case "neg": { const e = ev(node.e); return e.map((x) => -x); }
      case "bin": {
        const l = ev(node.l), r = ev(node.r), o = new Float64Array(nCases);
        for (let i = 0; i < nCases; i++) {
          const a = l[i], b = r[i];
          let v;
          if (node.op === "+") v = a + b;
          else if (node.op === "-") v = a - b;
          else if (node.op === "*") v = a * b;
          else v = a / b;                       // divide
          o[i] = Number.isFinite(v) ? v : NaN;  // /0 or nan input -> null
        }
        return o;
      }
      case "cmp": {
        // Categorical equality: attr("X") == "value" (either order), resolved
        // through base.attr_eq rather than numerically. Mirror of formula.py.
        const cat = formulaCategoricalOperands(node.l, node.r);
        if (cat) {
          if (node.op !== "==" && node.op !== "!=") {
            throw new FormulaError(`A quoted value can only be compared with == or !=, not ${node.op}.`);
          }
          const eq = Float64Array.from(base.attr_eq(cat[0], cat[1]));
          if (node.op === "!=") {
            const o = new Float64Array(nCases);
            for (let i = 0; i < nCases; i++) o[i] = Number.isNaN(eq[i]) ? NaN : 1 - eq[i];
            return o;
          }
          return eq;
        }
        const l = ev(node.l), r = ev(node.r), o = new Float64Array(nCases);
        for (let i = 0; i < nCases; i++) {
          const a = l[i], b = r[i];
          if (Number.isNaN(a) || Number.isNaN(b)) { o[i] = NaN; continue; }
          o[i] = ({ "==": a === b, "!=": a !== b, ">": a > b, ">=": a >= b,
            "<": a < b, "<=": a <= b })[node.op] ? 1 : 0;
        }
        return o;
      }
      case "logic": {
        const l = ev(node.l), r = ev(node.r), o = new Float64Array(nCases);
        for (let i = 0; i < nCases; i++) {
          const a = l[i], b = r[i];
          if (Number.isNaN(a) || Number.isNaN(b)) { o[i] = NaN; continue; }
          o[i] = (node.op === "and" ? (a !== 0 && b !== 0) : (a !== 0 || b !== 0)) ? 1 : 0;
        }
        return o;
      }
      case "not": {
        const e = ev(node.e), o = new Float64Array(nCases);
        for (let i = 0; i < nCases; i++) o[i] = Number.isNaN(e[i]) ? NaN : (e[i] === 0 ? 1 : 0);
        return o;
      }
      case "where": {
        const val = ev(node.e), cond = ev(node.cond), o = new Float64Array(nCases);
        for (let i = 0; i < nCases; i++) {
          o[i] = (Number.isFinite(cond[i]) && cond[i] !== 0) ? val[i] : NaN;
        }
        return o;
      }
      default: throw new FormulaError(`Cannot evaluate node ${node.t}.`);
    }
  };
  return ev(ast);
}

/** compile_formula's mirror: {ok, ast, resultType, error, unknown}. */
export function compileFormula(text, activities = [], attributes = []) {
  let ast;
  try { ast = parseFormula(text); }
  catch (e) {
    return { ok: false, ast: null, resultType: null,
      error: String(e && e.message || e), unknown: [] };
  }
  return { ok: true, ast, resultType: formulaResultType(ast), error: null,
    unknown: formulaUnknownNames(ast, activities, attributes) };
}

/**
 * The activities and attributes a widget spec names that this log lacks.
 *
 * A saved dashboard definition references activities and attributes by
 * name, so loading it against a different log can leave widgets that
 * cannot bind. This is a static walk of every place a spec can name one
 * — the metric params, the custom formula, the segment axes, and the
 * widget's own filters — so a loader can report "N widgets couldn't
 * bind" before the engine quietly renders them as "—". It is a
 * UI-support check, not a metric, so it has no engine.py mirror.
 *
 * @returns {{activities: string[], attributes: string[]}} sorted, unique
 */
export function unboundRefs(spec, table) {
  const acts = new Set(table.activities);
  const attrNames = new Set();
  for (const a of table.attributes) { attrNames.add(a.name); attrNames.add(a.label); }
  const missAct = new Set(), missAttr = new Set();

  const act = (name) => { if (name && !acts.has(name)) missAct.add(name); };
  const attr = (name) => { if (name && !attrNames.has(name)) missAttr.add(name); };
  const axis = (a) => {
    if (typeof a === "string" && a.startsWith("attr:")) attr(a.slice(5));
  };

  const p = spec.params || {};
  act(p.activity); act(p.from); act(p.to);

  if (spec.metric === "custom" && p.formula) {
    // compileFormula already resolves the names against this log; its
    // `unknown` list prefixes attributes with "attr:".
    for (const m of compileFormula(p.formula, table.activities, [...attrNames]).unknown) {
      if (m.startsWith("attr:")) missAttr.add(m.slice(5)); else missAct.add(m);
    }
  }

  const seg = spec.segment || {};
  axis(seg.rows); axis(seg.cols);

  for (const f of spec.filter || []) {
    const field = f.field || "";
    if (field === "contains") act(f.value);
    else if (field === "segment") axis((f.value || [])[0]);
    else if (field.startsWith("attr:")) attr(field.slice(5));
  }

  return {
    activities: [...missAct].sort(),
    attributes: [...missAttr].sort(),
  };
}

/** The per-case primitives the ƒ functions resolve to — mirror of
 *  engine._formula_base. Reuses perCaseValues so a formula and a catalog
 *  widget agree on what each function means. */
function formulaBase(t) {
  const attrOf = (name) => {
    const attr = attributeOf(t, name);
    const out = new Float64Array(t.nCases).fill(NaN);
    if (!attr || attr.type !== "integer") return out;   // numeric only
    const buf = t.buffers[attr.buffer];
    for (let i = 0; i < t.nCases; i++) out[i] = buf[i];
    return out;
  };
  // attr("X") == "value": 1/0 per case, NaN where the attribute is absent.
  // Mirror of engine._formula_base.attr_eq.
  const attrEq = (name, value) => {
    const attr = attributeOf(t, name);
    const out = new Float64Array(t.nCases).fill(NaN);
    if (!attr) return out;
    const buf = t.buffers[attr.buffer];
    if (!buf) return out;
    if (attr.type === "integer") {
      const x = Number(value);
      const ok = Number.isFinite(x);
      for (let i = 0; i < t.nCases; i++) {
        const v = buf[i];
        out[i] = Number.isFinite(v) ? ((ok && v === x) ? 1 : 0) : NaN;
      }
      return out;
    }
    const vals = attr.values || [];
    const target = vals.indexOf(String(value));   // -1 if the value is unknown
    for (let i = 0; i < t.nCases; i++) {
      const code = buf[i];
      out[i] = (code >= vals.length) ? NaN : (code === target ? 1 : 0);
    }
    return out;
  };
  // Does the case have a value? NaN for an attribute the log lacks.
  // Mirror of engine._formula_base.has_value.
  const hasValue = (name) => {
    const attr = attributeOf(t, name);
    const out = new Float64Array(t.nCases).fill(NaN);
    const buf = attr && t.buffers[attr.buffer];
    if (!buf) return out;
    const n = (attr.values || []).length;
    for (let i = 0; i < t.nCases; i++) {
      out[i] = (attr.type === "integer" ? Number.isFinite(buf[i]) : buf[i] < n) ? 1 : 0;
    }
    return out;
  };
  const timestampOf = (act) => {
    const code = t.activities.indexOf(act);
    const out = new Float64Array(t.nCases).fill(NaN);
    if (code < 0) return out;
    for (let i = 0; i < t.nCases; i++) {
      for (let j = t.off[i]; j < t.off[i + 1]; j++) {
        if (t.act[j] === code) { out[i] = t.starts[i] + t.dt[j]; break; }
      }
    }
    return out;
  };
  // starts_with / ends_with: the events at a case's earliest start (the
  // start timestamp when there is one) or latest completion, ties
  // included. Mirror of engine._endpoint_any.
  const endpointAny = (acts, last) => {
    const out = new Float64Array(t.nCases);
    const codes = new Set(acts.map((a) => t.activities.indexOf(a)).filter((c) => c >= 0));
    if (!codes.size) return out;
    const when = (j) => {
      const d = t.dt[j];
      if (last) return d;
      const s = sdtOf(t, j);
      return (Number.isFinite(s) && s <= d) ? s : d;
    };
    for (let i = 0; i < t.nCases; i++) {
      const a = t.off[i], b = t.off[i + 1];
      if (a >= b) continue;
      let edge = when(a);
      for (let j = a + 1; j < b; j++) {
        const w = when(j);
        if (last ? w > edge : w < edge) edge = w;
      }
      for (let j = a; j < b; j++) {
        if (when(j) === edge && codes.has(t.act[j])) { out[i] = 1; break; }
      }
    }
    return out;
  };
  return {
    starts_with: (...acts) => endpointAny(acts, false),
    ends_with: (...acts) => endpointAny(acts, true),
    duration: () => perCaseValues(t, "duration"),
    contains: (a) => perCaseValues(t, "actPresence", { activity: a }),
    count: (a) => perCaseValues(t, "actFreq", { activity: a }),
    time_between: (a, b) => perCaseValues(t, "timeBetween", { from: a, to: b }),
    timestamp: timestampOf,
    attr: attrOf,
    attr_eq: attrEq,
    has_value: hasValue,
  };
}

/** Per-case values for a custom formula; a bad formula yields all-null. */
export function customValues(t, formula) {
  try {
    return evaluateFormula(parseFormula(formula), formulaBase(t), t.nCases);
  } catch (e) {
    return new Float64Array(t.nCases).fill(NaN);
  }
}

// ---------------------------------------------------------------------
// Widget computation
// ---------------------------------------------------------------------

const CUSTOM_DEFAULT_AGG = { percent: "share", time: "avg", count: "avg" };

/** The metric a widget measures — a catalog entry, or a synthetic one for
 *  a ƒ custom formula. Mirror of engine._resolve_metric. */
function resolveMetric(spec, catalog) {
  if (spec.metric === "custom") {
    const rtype = compileFormula((spec.params || {}).formula || "").resultType
      || "count";
    return { resultType: rtype, defaultAgg: CUSTOM_DEFAULT_AGG[rtype],
      label: spec.title || spec.customName || "custom metric" };
  }
  const m = catalog[spec.metric];
  if (!m) throw new Error(`Unknown metric ${spec.metric}`);
  return m;
}

export function computeWidget(spec, t, catalog, dashboardFilters) {
  const metric = resolveMetric(spec, catalog);

  const filters = [...(dashboardFilters || []), ...(spec.filter || [])];
  const mask = applyFilters(t, filters);
  let nCases = 0;
  for (let i = 0; i < t.nCases; i++) if (mask[i]) nCases++;

  let unit = UNIT_BY_TYPE[metric.resultType];
  let aggKind = spec.agg || metric.defaultAgg;
  if (metric.resultType === "percent") aggKind = "share";

  const out = {
    id: spec.id, title: spec.title || metric.label,
    viz: spec.viz || "kpi", unit, resultType: metric.resultType,
    nCases, agg: aggKind, sampled: t.sampled,
  };
  if (out.viz === "model" || out.viz === "handover") return out;

  if (SERIES_METRICS.includes(spec.metric)) {
    const pts = seriesValues(t, spec.metric, mask);
    out.series = pts;
    out.value = aggregate(pts.map((p) => p.value), aggKind);
    out.text = fmt(out.value, unit);
    out.state = targetState(out.value, spec.target);
    return out;
  }

  const rowsAx = (spec.segment && spec.segment.rows) || "none";
  const colsAx = (spec.segment && spec.segment.cols) || "none";
  const target = spec.target;
  // Every value this widget reports is then a share of cases, whatever
  // the metric measures: the headline, each bar, each cell.
  if (shareMode(target)) unit = out.unit = "%";

  if (rowsAx === ACTIVITY_AXIS || colsAx === ACTIVITY_AXIS) {
    return Object.assign(out, byActivity(
      t, spec, catalog, mask, rowsAx, colsAx, aggKind, unit, target));
  }

  const raw = perCaseValues(t, spec.metric, spec.params);
  const values = new Float64Array(t.nCases);
  for (let i = 0; i < t.nCases; i++) values[i] = mask[i] ? raw[i] : NaN;

  if (rowsAx === "none" && colsAx === "none") {
    Object.assign(out, kpi(values, aggKind, unit, target, nCases));
    // hist/box keep the KPI headline (aggregate + sub) and add the shape
    // of the distribution beneath it — only meaningful unsegmented.
    // The shape is of the metric's own values, so it carries their unit:
    // under a per_case target the headline (unit) is a share in % while
    // the bins and quartiles are still, say, days.
    if (out.viz === "hist") out.hist = histogram(values);
    else if (out.viz === "box") out.box = boxStats(values);
    if (out.viz === "hist" || out.viz === "box") {
      out.valueUnit = UNIT_BY_TYPE[metric.resultType];
    }
    return out;
  }
  if (rowsAx === "none" || colsAx === "none") {
    const axis = rowsAx !== "none" ? rowsAx : colsAx;
    return Object.assign(out, seriesBy(t, values, axis, aggKind, unit, target));
  }
  return Object.assign(out, grid(t, values, rowsAx, colsAx, aggKind, unit, target));
}

/**
 * True when the widget reports the share of cases meeting its target
 * instead of the aggregated metric: a per_case target that is switched
 * on. Mirrors engine._share_mode.
 */
function shareMode(target) {
  return !!(target && target.on && target.mode === "per_case");
}

/** [value, state, distribution] for one group — mirrors engine._score. */
function score(values, aggKind, target) {
  if (!shareMode(target)) {
    const value = aggregate(values, aggKind);
    return [value, targetState(value, target), null];
  }
  const v = Array.from(values).filter(Number.isFinite);
  if (!v.length) return [null, null, null];
  const states = v.map((x) => targetState(x, target));
  const dist = {};
  for (const s of ["met", "risk", "missed"]) {
    dist[s] = (100 * states.filter((x) => x === s).length) / states.length;
  }
  let state = null;
  if (target.shareGoal != null) {
    state = targetState(dist.met, {
      on: true, dir: ">=", value: target.shareGoal,
      warn: target.shareWarn == null ? target.shareGoal : target.shareWarn,
    });
  }
  return [dist.met, state, dist];
}

// Python's {:g}: six significant digits (String(x) printed all seventeen,
// so a goal read differently in the browser and in a scheduled check).
const g = (x) => (Number.isInteger(x) ? String(x) : String(+(+x).toPrecision(6)));

function kpi(values, aggKind, unit, target, nCases) {
  const perCase = shareMode(target); // computeWidget already set the unit
  const [value, state, dist] = score(values, aggKind, target);
  const u = unit;
  const out = { value, text: fmt(value, u), state, unit: u };
  if (dist) out.distribution = dist;
  if (target && target.on) {
    const arrow = target.dir === ">=" ? "≥" : "≤";
    if (perCase) {
      out.sub = target.shareGoal != null
        ? `goal ≥ ${g(target.shareGoal)}%`
        : `per case ${arrow} ${g(target.value)}`;
    } else {
      out.sub = `target ${arrow} ${goalAmount(target.value, u)}`;
    }
  } else {
    out.sub = `${aggKind} over ${nCases.toLocaleString("en-US")} cases`;
  }
  return out;
}

function seriesBy(t, values, axis, aggKind, unit, target) {
  const { codes, labels } = segmentKeys(t, axis);
  const series = [], states = [];
  for (let k = 0; k < labels.length; k++) {
    const sel = [];
    let any = false;
    for (let i = 0; i < t.nCases; i++) {
      if (codes[i] === k && Number.isFinite(values[i])) { sel.push(values[i]); any = true; }
    }
    if (!any) continue; // an empty segment is not a zero bar
    const [value, state] = score(sel, aggKind, target);
    series.push({
      label: labels[k], value, text: fmt(value, unit), state,
      nCases: sel.length,
    });
    states.push(state);
  }
  // The aggregate, or in per_case mode the share over all the cases.
  const overall = score(values, aggKind, target)[0];
  return {
    axis, series, state: worstState(states),
    value: overall, text: fmt(overall, unit),
  };
}

function grid(t, values, rowsAx, colsAx, aggKind, unit, target) {
  const R = segmentKeys(t, rowsAx), C = segmentKeys(t, colsAx);
  const live = (i) => Number.isFinite(values[i]);

  const rUsed = [], cUsed = [];
  for (let k = 0; k < R.labels.length; k++) {
    for (let i = 0; i < t.nCases; i++) {
      if (R.codes[i] === k && live(i)) { rUsed.push(k); break; }
    }
  }
  for (let k = 0; k < C.labels.length; k++) {
    for (let i = 0; i < t.nCases; i++) {
      if (C.codes[i] === k && live(i)) { cUsed.push(k); break; }
    }
  }

  // One pass to bucket cases, rather than nRows x nCols passes.
  const rPos = new Map(rUsed.map((k, i) => [k, i]));
  const cPos = new Map(cUsed.map((k, i) => [k, i]));
  const buckets = rUsed.map(() => cUsed.map(() => []));
  for (let i = 0; i < t.nCases; i++) {
    if (!live(i)) continue;
    const r = rPos.get(R.codes[i]), c = cPos.get(C.codes[i]);
    if (r === undefined || c === undefined) continue;
    buckets[r][c].push(values[i]);
  }

  const cells = [], states = [];
  for (let r = 0; r < rUsed.length; r++) {
    const row = [];
    for (let c = 0; c < cUsed.length; c++) {
      const sel = buckets[r][c];
      if (!sel.length) { row.push({ value: null, text: "—", state: null, nCases: 0 }); continue; }
      const [value, state] = score(sel, aggKind, target);
      row.push({ value, text: fmt(value, unit), state, nCases: sel.length });
      states.push(state);
    }
    cells.push(row);
  }
  const overall = score(values, aggKind, target)[0];
  return {
    rowsAxis: rowsAx, colsAxis: colsAx,
    rows: rUsed.map((k) => R.labels[k]),
    cols: cUsed.map((k) => C.labels[k]),
    cells, state: worstState(states),
    value: overall, text: fmt(overall, unit),
  };
}

/**
 * A widget whose axis is the log's activities — mirror of
 * engine._by_activity. Every other axis partitions the cases; this one
 * varies the metric's own `activity` parameter, so one widget covers every
 * activity. Returns exactly the shape seriesBy / grid return.
 */
function byActivity(t, spec, catalog, mask, rowsAx, colsAx, aggKind, unit, target) {
  const metric = catalog[spec.metric];
  if (!metric || !(metric.params || []).some((p) => p.name === "activity")) {
    throw new Error(
      "The Activity axis needs a metric measured per activity " +
      "(sojourn, service or waiting time, frequency, presence, repeats, " +
      "rework).");
  }
  if (rowsAx === colsAx) {
    throw new Error("Activity cannot be both the row and column axis.");
  }

  const n = t.nCases;
  const perActivity = [];
  for (const name of t.activities) {
    const raw = perCaseValues(
      t, spec.metric, Object.assign({}, spec.params, { activity: name }));
    const v = new Float64Array(n);
    let any = false;
    for (let i = 0; i < n; i++) {
      v[i] = mask[i] ? raw[i] : NaN;
      if (Number.isFinite(v[i])) any = true;
    }
    if (any) perActivity.push([name, v]);
  }

  const other = rowsAx === ACTIVITY_AXIS ? colsAx : rowsAx;
  if (other === "none") {
    const series = [], states = [];
    for (const [name, v] of perActivity) {
      const sel = [];
      for (let i = 0; i < n; i++) if (Number.isFinite(v[i])) sel.push(v[i]);
      const [value, state] = score(sel, aggKind, target);
      series.push({ label: name, value, text: fmt(value, unit), state,
                    nCases: sel.length });
      states.push(state);
    }
    return { axis: ACTIVITY_AXIS, series, state: worstState(states),
             value: null, text: fmt(null, unit) };
  }

  const { codes, labels } = segmentKeys(t, other);
  const live = new Uint8Array(labels.length);
  for (const [, v] of perActivity) {
    for (let i = 0; i < n; i++) {
      if (codes[i] >= 0 && Number.isFinite(v[i])) live[codes[i]] = 1;
    }
  }
  const used = [];
  for (let k = 0; k < labels.length; k++) if (live[k]) used.push(k);
  const pos = new Map(used.map((k, i) => [k, i]));

  // cells[a][k]: activity a, segment k of the other axis.
  let cells = [];
  const states = [];
  for (const [, v] of perActivity) {
    const buckets = used.map(() => []);
    for (let i = 0; i < n; i++) {
      if (!Number.isFinite(v[i])) continue;
      const c = pos.get(codes[i]);
      if (c !== undefined) buckets[c].push(v[i]);
    }
    cells.push(buckets.map((sel) => {
      if (!sel.length) return { value: null, text: "—", state: null, nCases: 0 };
      const [value, state] = score(sel, aggKind, target);
      states.push(state);
      return { value, text: fmt(value, unit), state, nCases: sel.length };
    }));
  }

  let rows = perActivity.map(([name]) => name);
  let cols = used.map((k) => labels[k]);
  if (rowsAx !== ACTIVITY_AXIS) {   // activities across, segments down
    cells = cols.map((_, c) => cells.map((row) => row[c]));
    [rows, cols] = [cols, rows];
  }
  return {
    rowsAxis: rowsAx, colsAxis: colsAx, rows, cols, cells,
    state: worstState(states), value: null, text: fmt(null, unit),
  };
}

/**
 * The goal a widget is scored against, in words. Mirrors
 * engine.target_goal_text.
 *
 * In per_case mode the widget's value is a *share*, so its goal is the
 * share goal — not the per-case threshold. Reading the threshold with
 * the share's unit would print "<= 14%" for a target that actually reads
 * ">= 90% of cases within 14 days": a different claim, not a rounding
 * difference.
 */
export function targetGoalText(spec, catalog) {
  const target = spec.target || {};
  let metric;
  try { metric = resolveMetric(spec, catalog || {}); } catch (e) { metric = null; }
  const unit = metric ? UNIT_BY_TYPE[metric.resultType] : "";
  const arrow = target.dir === ">=" ? "≥" : "≤";

  if (target.mode === "per_case") {
    if (target.shareGoal != null) return `≥ ${g(target.shareGoal)}% of cases`;
    return `per case ${arrow} ${goalAmount(target.value, unit)}`;
  }
  return `${arrow} ${goalAmount(target.value, unit)}`;
}

/**
 * A target's threshold with its unit; durations on the working clock in
 * working hours, like the widget's value. Mirrors engine.goal_amount.
 */
export function goalAmount(value, unit) {
  if (unit === "d") return WORKING ? `${g(value * 24)} work-h` : `${g(value)} d`;
  return `${g(value)}` + (unit === "%" ? "%" : "");
}

/** The number targetGoalText describes — what a bar measures against. */
export function targetGoalValue(spec) {
  const target = spec.target || {};
  return target.mode === "per_case" ? target.shareGoal : target.value;
}

export function scorecard(specs, t, catalog, dashboardFilters) {
  const rows = [];
  for (const spec of specs) {
    const target = spec.target;
    if (!target || !target.on) continue;
    const w = computeWidget(spec, t, catalog, dashboardFilters);
    rows.push({
      id: spec.id, title: w.title,
      goal: targetGoalText(spec, catalog),
      actual: w.text || "—", value: w.value == null ? null : w.value,
      state: w.state || null, nCases: w.nCases || 0,
    });
  }
  return rows;
}
