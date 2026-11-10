"use strict";
/* Meridian dashboard. Plain JavaScript, no build step, no dependencies.
   All text is inserted with createTextNode (never innerHTML), so response data cannot inject markup.
   Privacy: the server decides what is suppressed; this file only renders `suppressed: true` cells. */

const root = document.getElementById("app");
const state = { token: sessionStorage.getItem("m_token"), user: null, meta: null, tab: "overview",
                filters: { program: "", year: "", residence: "", gender: "" }, by: ["program"] };

// ---------------------------------------------------------------- helpers
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "checked" || k === "selected" || k === "disabled") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(2)) {
    if (kid == null || kid === false) continue;
    el.appendChild(typeof kid === "object" ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const clear = (el) => { el.textContent = ""; return el; };

// Per-browser preferences (reading level, tour seen). Storage can be unavailable, so every access is guarded.
const pref = {
  get(k, d) { try { return (typeof localStorage !== "undefined" && localStorage.getItem(k)) || d; } catch (e) { return d; } },
  set(k, v) { try { if (typeof localStorage !== "undefined") localStorage.setItem(k, v); } catch (e) { /* ignore */ } },
};
state.mode = pref.get("m_mode", "plain") === "tech" ? "tech" : "plain";
const isTech = () => state.mode === "tech";
const EL = () => (isTech() ? "elevated-risk" : "low well-being");      // the same measure, in each reading level's words
const Tech = (...n) => (isTech() ? n : null);          // h() ignores null, so these drop whole blocks
const Plain = (...n) => (isTech() ? null : n);

async function api(path, params, opts = {}) {
  const pairs = Object.entries(params || {}).filter(([, v]) => v !== "" && v != null);
  const qs = pairs.length ? "?" + new URLSearchParams(pairs).toString() : "";
  const res = await fetch("/api/" + path + qs, {
    method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(state.token ? { Authorization: "Bearer " + state.token } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && state.token) { logout("Your session expired. Please sign in again."); throw new Error("Session expired"); }
  if (!res.ok) {
    const err = new Error((data.error && data.error.message) || "Request failed (" + res.status + ")");
    err.details = data.error && data.error.details;
    throw err;
  }
  return data;
}

function logout(msg) {
  sessionStorage.removeItem("m_token");
  Object.assign(state, { token: null, user: null, meta: null, tab: "overview" });
  renderLogin(typeof msg === "string" ? msg : "");
}


// Line icons (24x24, 1.7 stroke). Drawn with the SVG helper from charts.js, never innerHTML.
const ICONS = {
  overview: ["M4 11.5 12 5l8 6.5", "M6 10v9h4v-5h4v5h4v-9"],
  cohorts: ["M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M3.5 19c.5-3 2.7-4.5 5.5-4.5s5 1.5 5.5 4.5", "M16 5.5a3 3 0 0 1 0 5.5", "M17.5 14.7c1.7.5 2.7 1.9 3 4.3"],
  factors: ["M6 19V11", "M12 19V5", "M18 19v-6"],
  clusters: ["M8 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M16.5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M6.5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M17 9a3 3 0 1 0 0-.01z"],
  classification: ["M5 6h5v5H5z", "M14 13h5v5h-5z", "M10 8.5h3a2 2 0 0 1 2 2V13"],
  rules: ["M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1", "M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"],
  validation: ["M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z", "M9 12l2 2 4-4"],
  privacy: ["M6 11h12v9H6z", "M8.5 11V8a3.5 3.5 0 0 1 7 0v3"],
  settings: ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.4-2.3.9a7 7 0 0 0-2-1.2L14.2 3h-4l-.4 2.6a7 7 0 0 0-2 1.2l-2.3-.9-2 3.4 2 1.5a7 7 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-.9a7 7 0 0 0 2 1.2l.4 2.6h4l.4-2.6a7 7 0 0 0 2-1.2l2.3.9 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"],
  admin: ["M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M4.5 20c.7-3.6 3.6-5.5 7.5-5.5s6.8 1.9 7.5 5.5"],
  users: ["M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M3.5 19c.5-3 2.7-4.5 5.5-4.5s5 1.5 5.5 4.5", "M16 5.5a3 3 0 0 1 0 5.5"],
  trend: ["M4 16l5-5 4 3 7-8", "M15 6h5v5"],
  heart: ["M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.5A4 4 0 0 1 19 10c0 5.600-7 10-7 10z"],
  phone: ["M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z", "M11 18h2"],
  shield: ["M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z"],
  lock: ["M6 11h12v9H6z", "M8.5 11V8a3.5 3.5 0 0 1 7 0v3"],
  info: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 11v5", "M12 8h.01"],
  data: ["M5 6c0-1.7 3.1-3 7-3s7 1.3 7 3-3.1 3-7 3-7-1.3-7-3z", "M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6", "M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"],
  lab: ["M9 3h6", "M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3", "M7.5 15h9"],
  workings: ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M12 3v3", "M12 18v3", "M3 12h3", "M18 12h3", "M5.6 5.6l2.1 2.1", "M16.3 16.3l2.1 2.1", "M18.4 5.6l-2.1 2.1", "M7.7 16.3l-2.1 2.1"],
  report: ["M7 3h8l4 4v14H7z", "M15 3v4h4", "M10 12h6", "M10 16h6"],
  out: ["M10 5H5v14h5", "M15 8l4 4-4 4", "M19 12H9"],
};
function Icon(name, size) {
  const n = size || 20;
  return sv("svg", { viewBox: "0 0 24 24", width: n, height: n, fill: "none", stroke: "currentColor", "stroke-width": 1.7, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", class: "icon" },
    (ICONS[name] || []).map((d) => sv("path", { d })));
}

// ---------------------------------------------------------------- shared components
const Suppressed = (msg) => h("span", { class: "suppressed", title: msg || "Suppressed to protect privacy" },
  "Not shown (small group)");
const riskClass = (pct) => (pct < 35 ? "low" : pct < 50 ? "mid" : "high");
const riskWord = (pct) => (pct < 35 ? "lower" : pct < 50 ? "moderate" : "higher");

function Bar(pct, text, cls) {
  return h("div", { class: "bar" }, h("div", { class: "bar-fill " + cls, style: "width:" + Math.max(1, Math.min(100, pct)) + "%" }),
    h("span", { class: "bar-text" }, text));
}
function Kpi(label, value, note, icon, tone) {
  return h("div", { class: "card kpi" }, h("span", { class: "chip-icon tone-" + (tone || "teal") }, Icon(icon || "overview")),
    h("div", { class: "kpi-body" }, h("div", { class: "kpi-label" }, label), h("div", { class: "kpi-value" }, value), note ? h("div", { class: "kpi-note" }, note) : null));
}
const GLOSSARY = {
  who5: "WHO-5 is a five-question well-being check from the World Health Organization. Scores run from 0 to 100; below 50 is treated as a low score.",
  low: "A low well-being score means a WHO-5 score below 50. It is a screening signal for groups, not a diagnosis of any student.",
  lift: "How many times more common a low score is among students with this pattern than among all students. 1\u00D7 means no difference.",
  support: "The share of all students who match the pattern.",
  confidence: "Among students who match the pattern, the share who have a low score.",
  elbow: "Each extra group always makes the groups tighter. The elbow is the point where adding another group stops helping much.",
  f1: "One score that balances how many flagged students are truly low (precision) and how many low students are caught (recall). 1.0 is perfect.",
  k: "A group with fewer students than this number is hidden, so nobody can be picked out of a small group.",
};
function Info(term) {
  const def = GLOSSARY[term];
  return h("span", { class: "info", tabindex: "0", role: "img", "aria-label": def, "data-tip": def }, "i");
}
function PeopleRow(pct, caption) {            // ten figures, the first round(pct/10) filled: "4 in 10"
  const on = Math.max(0, Math.min(10, Math.round(pct / 10)));
  const svg = sv("svg", { viewBox: "0 0 250 40", class: "people", role: "img", "aria-label": on + " in 10 students" }, sv("title", {}, on + " of every 10 students"));
  for (let i = 0; i < 10; i++) {
    const fill = i < on ? "#B5675A" : "#D3DBE3", slot = sv("g", { transform: "translate(" + i * 25 + ",0)" });        // CSS animation would override a transform on the animated node
    const g = sv("g", { class: "a-pop", style: "animation-delay:" + i * 50 + "ms" });
    g.appendChild(sv("circle", { cx: 12, cy: 9, r: 6, fill }));
    g.appendChild(sv("path", { d: "M3 36v-8a9 9 0 0 1 18 0v8z", fill }));
    slot.appendChild(g); svg.appendChild(slot);
  }
  armOnView(svg, "p:" + on + ":" + (caption || ""));
  return h("div", { class: "peoplebox" }, svg, caption ? h("div", { class: "note", style: "margin:4px 0 0" }, caption) : null);
}
function Takeaways(list, id) {
  if (!list || !list.length) return h("div", { hidden: true });
  return h("div", { class: "card takeaways", id: id || "takeaways" },
    h("div", { class: "tk-head" }, h("span", { class: "chip-icon tone-teal" }, Icon("info", 18)), h("h3", {}, isTech() ? "Summary" : "In short")),
    h("ul", {}, list.map((t) => h("li", {}, t))));
}

function Note(text, cls) { return h("p", { class: "note " + (cls || "") }, text); }
// One caption per chart, written for the reading level: Plain gets a "what this shows" box, Technical the precise note.
function Explain(plain, tech, cls) {
  const none = () => h("span", { hidden: true });               // never null: callers may pass it straight to appendChild
  if (isTech()) return tech ? Note(tech, cls) : none();
  return plain ? h("div", { class: "explain" }, h("span", { class: "explain-icon" }, Icon("info", 16)), h("div", {}, h("b", {}, "What this shows. "), plain)) : none();
}
// Technical-only card of method details and exact settings.
function TechCard(title, rows, id) {
  if (!isTech()) return h("span", { hidden: true });
  return h("div", { class: "card techcard", id: id || null }, h("h3", {}, title),
    h("table", { class: "kv" }, h("tbody", {}, rows.filter(Boolean).map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", {}, v))))));
}
function extremesText(cells, key) {                            // "highest: X (47%), lowest: Y (29%)" from shown cells only
  const use = cells.filter((c) => !c.suppressed && c.n >= 10);
  if (use.length < 2) return "";
  const hi = use.reduce((m, c) => (c.elevated_pct > m.elevated_pct ? c : m)), lo = use.reduce((m, c) => (c.elevated_pct < m.elevated_pct ? c : m));
  const name = (c) => (key ? c.labels[key] : Object.values(c.labels).join(" / "));
  return "Highest: " + name(hi) + " (" + hi.elevated_pct + "%). Lowest: " + name(lo) + " (" + lo.elevated_pct + "%).";
}
function Banner(msg, retry) {
  return h("div", { class: "banner", role: "alert" }, msg, retry ? h("button", { class: "btn ghost", onclick: retry }, "Retry") : null);
}
function RiskRows(cells, labelKey) {
  return h("div", { class: "barlist" }, cells.map((c) => h("div", Object.assign({ class: "barrow" + (c.suppressed ? "" : " pickrow") }, c.suppressed ? {} : { tabindex: "0", role: "button", title: "Click for details",
      onclick: () => openDrill(c.labels), onkeydown: (e) => { if (e.key === "Enter") openDrill(c.labels); } }),
    h("div", { class: "barlabel" }, c.labels[labelKey]),
    c.suppressed ? Suppressed(c.message)
      : Bar(c.elevated_pct, isTech() ? c.elevated_pct + "% elevated \u00B7 n\u2248" + c.n
        : c.elevated_pct + "% \u00B7 " + riskWord(c.elevated_pct) + " \u00B7 \u2248" + c.n + " students", riskClass(c.elevated_pct)))));
}
function Legend(items) {
  return h("div", { class: "legend" }, items.map((i) => h("span", { class: "lg" }, h("i", { style: "background:" + i.color }), i.label)));
}
function ChartBox(title, svg, ...extra) { return h("div", { class: "card" }, h("h3", {}, title), h("div", { class: "chartbox" }, svg), ...extra); }
const cellValue = (c) => (c.suppressed ? { suppressed: true } : { value: c.elevated_pct, text: Math.round(c.elevated_pct) + "%", pick: c.labels,
  tip: Object.values(c.labels).join(" / ") + ": " + c.elevated_pct + "% " + EL() + " (n\u2248" + c.n + ") \u2014 click for details" });
const RISK_LEGEND = { from: "20% elevated", to: "70%+", at: (t) => 20 + t * 50 };
function RiskHeatmap(d, label, onPick) {                       // d: /api/cohorts response with exactly two dimensions
  const [a, b] = d.by, have = (key, v) => d.cells.some((c) => c.labels[key] === v);
  const rows = d.axes[a].filter((v) => have(a, v)), cols = d.axes[b].filter((v) => have(b, v));
  return Heatmap({ rows, cols, label, onPick, color: (v) => riskRgb(v), legend: RISK_LEGEND,
    get: (r, c) => { const cell = d.cells.find((x) => x.labels[a] === r && x.labels[b] === c); return cell ? cellValue(cell) : null; } });
}
function RiskBars(d, label, onPick) {                          // d: /api/cohorts response with exactly one dimension
  const k = d.by[0];
  return BarChart({ label, onPick, data: d.cells.map((c) => ({ label: c.labels[k], suppressed: c.suppressed, value: c.elevated_pct, pick: c.labels,
    tip: c.suppressed ? "" : c.labels[k] + ": " + c.elevated_pct + "% " + EL() + " (n\u2248" + c.n + ") \u2014 click for details" })) });
}

function Filters(onchange) {
  const o = state.meta.options;
  return h("div", { class: "filters" }, ["program", "year", "residence", "gender"].map((k) => {
    const locked = k === "program" && state.user.scope;
    return h("label", {}, k[0].toUpperCase() + k.slice(1),
      h("select", { id: "f-" + k, disabled: !!locked, onchange: (e) => { state.filters[k] = e.target.value; onchange(); } },
        h("option", { value: "" }, locked ? o.program[0] : "All"),
        locked ? null : o[k].map((v) => h("option", { value: v, selected: state.filters[k] === v }, v))));
  }), h("button", { class: "btn ghost", onclick: () => { state.filters = { program: "", year: "", residence: "", gender: "" }; onchange(); } }, "Reset"));
}

function ClusterBubble(shown) {                     // one bubble per (reportable) cluster; never one per student
  if (shown.length < 2) return null;
  const maxn = Math.max(1, ...shown.map((c) => c.n)), sx = shown.map((c) => c.avg_digital_strain), sy = shown.map((c) => c.elevated_pct);
  return Scatter({ label: "Bubble chart of student patterns: digital strain versus share with a low well-being score, bubble size is group size",
    xDomain: [Math.floor(Math.min(...sx)) - 1, Math.ceil(Math.max(...sx)) + 1], yDomain: [Math.max(0, Math.floor(Math.min(...sy) / 10) * 10 - 10), Math.min(100, Math.ceil(Math.max(...sy) / 10) * 10 + 10)],
    xTicks: [4, 6, 8, 10, 12, 14, 16, 18, 20], yTicks: [0, 20, 40, 60, 80, 100], xLabel: "average digital strain (4 = low, 20 = high)", yLabel: "% with a low well-being score",
    points: shown.map((c) => ({ x: c.avg_digital_strain, y: c.elevated_pct, r: 14 + 26 * Math.sqrt(c.n / maxn), color: SERIES_COLOR[c.id % 4], text: "P" + (c.id + 1),
      tip: "Pattern " + (c.id + 1) + ": about " + c.n + " students, " + c.elevated_pct + "% low well-being, digital strain " + c.avg_digital_strain })) });
}

function RulesPlain(box, d) {
  const sig = d.rules.slice(0, 6);
  if (!sig.length) return box.appendChild(h("div", { class: "card", id: "rules-empty" }, h("p", { class: "muted" },
    "No combination of answers passes the thresholds. Switch to Technical to lower the minimum support, confidence or lift, or collect more responses.")));
  box.appendChild(Explain("Each card is one combination of answers. The figures show, out of 10 students who gave all of those answers, how many have a low well-being score, and how that compares with students overall (\u201C2\u00D7\u201D means twice as common). The strongest combinations (highest lift) are shown.", null));
  box.appendChild(h("div", { class: "grid cards", id: "rules-plain" }, sig.map((r) => h("div", { class: "card rule" },
    h("p", { class: "label" }, "Students who answered"),
    h("div", {}, r.antecedent.map((x) => h("span", { class: "tag" }, x.replace(" = ", ": ")))),
    PeopleRow(r.confidence * 100, round1(r.confidence * 10) + " in 10 have a low well-being score, about " + f2(r.lift) + "\u00D7 the overall rate"),
    h("p", { class: "note" }, "Backed by about " + r.n + " students.")))));
  box.appendChild(Note("These are patterns found in this sample. They show association, not cause.", "warn"));
}
const round1 = (v) => Math.round(v);

// ---------------------------------------------------------------- tabs
const TABS = {
  async overview(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Loading\u2026"));
    const d = await api("overview", state.filters);
    const hm = d.suppressed ? null : await api("cohorts", { by: d.grain.by.join(","), ...state.filters });
    clear(box);
    box.appendChild(Filters(() => TABS.overview(box)));
    if (d.suppressed) return box.appendChild(h("div", { class: "card" }, Suppressed(d.message),
      Note("This filter selects fewer than " + d.k + " respondents, so no statistics are shown.")));
    const k = d.kpis, g = d.grain;
    box.appendChild(h("div", { class: "grid two top-row" }, Takeaways(d.takeaways),
      h("div", { class: "card", id: "people-card" }, h("h3", {}, "Of every 10 students"), PeopleRow(k.elevated_pct, "about " + Math.round(k.elevated_pct / 10) + " have a low well-being score (" + k.elevated_pct + "%)"),
        Explain("Each figure stands for one in ten students. The darker ones are students whose answers to five well-being questions (WHO-5) add up to a low score. It is a quick picture of how common low well-being is here, not a diagnosis of anyone.",
          "Elevated share = students with WHO-5 index < 50 \u00F7 all students in view = " + k.elevated_pct + "%."))));
    box.appendChild(h("div", { class: "grid kpis" }, Kpi("Responses", (k.responses_exact ? "" : "\u2248") + k.responses, "students in this view", "users", "navy"), Kpi([isTech() ? "Elevated-risk share " : "Low well-being share ", Info("low")], k.elevated_pct + "%", "WHO-5 score below 50", "trend", "clay"),
      Kpi(["Average WHO-5 score ", Info("who5")], k.avg_who5, "0\u2013100, higher is better", "heart", "teal"), Kpi("Average digital strain", k.avg_digital_strain, "scale 4\u201320", "phone", "violet"),
      isTech() ? Kpi(["Privacy coverage ", Info("k")], k.coverage_pct + "%", "in reportable program \u00D7 year groups", "shield", "sand") : null));
    if (!g.finest) box.appendChild(h("div", { class: "card infobox", id: "grain-note" }, h("b", {}, "Small sample: groups are shown more coarsely. "),
      "Only " + g.finest_coverage_pct + "% of students sit in a program \u00D7 year group of at least " + d.k + ", so the heatmap below uses " + hm.by_labels.join(" \u00D7 ") +
      " (" + g.coverage_pct + "% covered) instead. Use the Cohorts tab to try other groupings."));
    box.appendChild(TechCard("How these numbers are produced", [
      ["Unit of analysis", "one anonymous survey response (fact_response grain)"],
      ["Outcome", "WHO-5 raw score (5 items \u00D7 0\u20135) \u00D7 4 = index 0\u2013100; elevated if index < 50"],
      ["Responses in view", (k.responses_exact ? "" : "\u2248") + k.responses + (Object.values(state.filters).some(Boolean) ? " (filtered)" : "")],
      ["Elevated share", k.elevated_pct + "% (elevated_n \u00F7 n)"],
      ["Heatmap grain", hm.by_labels.join(" \u00D7 ") + (g.finest ? " (finest level)" : " (coarsened: finest level covers only " + g.finest_coverage_pct + "%)")],
      ["Privacy", "groups under k = " + d.k + " hidden; groups where everyone shares one outcome hidden; an extra cell hidden in any row or column with only one hidden; counts rounded to 5"],
      ["Coverage", k.coverage_pct + "% of students sit in reportable program \u00D7 year groups"]], "overview-tech"));
    box.appendChild(h("div", { class: "grid two" },
      ChartBox("WHO-5 well-being distribution", BarChart({ label: "Histogram of WHO-5 index scores", unit: "", divider: { before: 5, label: "cut-off 50" },
        data: d.histogram.map((b) => ({ label: b.label, suppressed: b.suppressed, value: b.n, color: b.elevated ? "#C98B80" : "#6FB0A4", tip: b.label + ": about " + b.n + " students" })) }),
        Legend([{ color: "#C98B80", label: "index below 50 (elevated)" }, { color: "#6FB0A4", label: "50 or above" }]),
        Explain("Each bar is a range of well-being scores, from 0 (lowest) to 100 (highest); a taller bar means more students scored in that range. The red bars, left of the dashed line, are the low scores this dashboard counts. " +
          "About " + d.histogram.filter((b) => b.elevated && !b.suppressed).reduce((s, b) => s + b.n, 0) + " students are left of the line.",
          "Histogram of the WHO-5 index in bins of 10 (counts rounded to 5; bins with 0 < n < " + d.k + " suppressed). Divider at the screening cut-off of 50.")),
      ChartBox((isTech() ? "Elevated-risk share: " : "Low well-being share: ") + hm.by_labels.join(" \u00D7 "), RiskHeatmap(hm, "Heatmap of elevated-risk share by " + hm.by_labels.join(" and "), openDrill),
        Explain("Each square is one group of students (row \u00D7 column). The darker the orange, the larger the share of that group with a low score. Striped squares are groups too small to show safely. Click any square for more. " + extremesText(hm.cells),
          "Cell value = elevated_n \u00F7 n for the group, after suppression; colour scale 20\u201370%. Hatched = suppressed (n < k, one-sided small group, or complementary). Blank = no respondents. Click for the group drill-down."))));
    box.appendChild(h("div", { class: "grid two" },
      h("div", { class: "card" }, h("h3", {}, (isTech() ? "Elevated-risk share" : "Low well-being share") + " by program"), RiskRows(d.by_program, "program"),
        Explain("A longer bar means more students in that program have a low score. " + extremesText(d.by_program, "program"), "Bar = elevated_n \u00F7 n per program (roll-up of the cube to one dimension); n rounded to 5. " + extremesText(d.by_program, "program"))),
      h("div", { class: "card" }, h("h3", {}, (isTech() ? "Elevated-risk share" : "Low well-being share") + " by year of study"), RiskRows(d.by_year, "year"),
        Explain("The same comparison by year of study. " + extremesText(d.by_year, "year"), "Bar = elevated_n \u00F7 n per year of study; n rounded to 5. " + extremesText(d.by_year, "year")))));
    box.appendChild(Note((isTech() ? "Elevated = WHO-5 well-being index below 50. " : "Low well-being = a WHO-5 score below 50. ") + "This is a cohort-level screening indicator, not a diagnosis, and says nothing about any individual student."));
  },

  async cohorts(box) {
    const dims = state.meta.dimensions, max = state.meta.max_dimensions;
    const draw = async () => {
      clear(box);
      const toggle = (key) => () => {
        const i = state.by.indexOf(key);
        if (i >= 0) { if (state.by.length > 1) state.by.splice(i, 1); } else if (state.by.length < max) state.by.push(key);
        TABS.cohorts(box);
      };
      box.appendChild(h("div", { class: "card" }, h("h3", {}, "Group by (pick up to " + max + ") \u2014 add a dimension to drill down, remove one to roll up"),
        h("div", { class: "chips" }, dims.map((d) => h("label", { class: "chip" }, h("input", { type: "checkbox", id: "dim-" + d.key,
          checked: state.by.includes(d.key), disabled: state.by.includes(d.key) ? state.by.length === 1 : state.by.length >= max, onchange: toggle(d.key) }), d.label))),
        Note("Faculty and Stage are roll-ups of Program and Year: use them when a sample is small, because finer groups get hidden. Group sizes are rounded to the nearest 5.")));
      box.appendChild(Filters(() => TABS.cohorts(box)));
      const out = h("div", { class: "card" }, h("p", { class: "muted" }, "Loading\u2026"));
      box.appendChild(out);
      const d = await api("cohorts", { by: state.by.join(","), ...state.filters });
      clear(out);
      if (!d.cells.length) return out.appendChild(h("p", { class: "muted" }, "No groups for this selection."));
      if (d.by.length === 1) out.appendChild(h("div", { class: "chartbox" }, RiskBars(d, "Elevated-risk share by " + d.by_labels[0], openDrill)));
      if (d.by.length <= 2) out.appendChild(Explain((d.by.length === 1 ? "Each bar is one group; taller means a larger share of that group has a low well-being score. " : "Each square is one combination of the two groupings; darker means a larger share with a low score. ") +
        "Click a bar or square to see what else sets that group apart. " + extremesText(d.cells), null));
      if (d.by.length === 2) out.appendChild(h("div", { class: "chartbox" }, RiskHeatmap(d, "Heatmap of elevated-risk share", openDrill), Note("Rows: " + d.by_labels[0] + " \u00B7 columns: " + d.by_labels[1] + ". Hatched = suppressed.")));
      const shownCells = d.cells.filter((c) => !c.suppressed), shownN = shownCells.reduce((s, c) => s + c.n, 0);
      const avg = shownN ? Math.round(shownCells.reduce((s, c) => s + c.elevated_pct * c.n, 0) / shownN) : 0;
      const tech = isTech();
      const head = h("tr", {}, d.by_labels.map((l) => h("th", {}, l)), h("th", {}, tech ? "n (\u2248)" : "Students"), h("th", {}, tech ? "Elevated-risk share" : "Low well-being share"),
        tech ? [h("th", {}, "vs average"), h("th", {}, "Avg WHO-5"), h("th", {}, "Avg strain")] : null);
      const body = d.cells.map((c) => h("tr", { class: c.suppressed ? "hatched" : "" },
        d.by.map((k) => h("td", {}, c.labels[k])),
        c.suppressed ? h("td", { colspan: tech ? "5" : "2" }, Suppressed(c.message)) : [h("td", {}, tech ? c.n : "about " + c.n),
          h("td", {}, Bar(c.elevated_pct, c.elevated_pct + "% \u00B7 " + riskWord(c.elevated_pct), riskClass(c.elevated_pct))),
          tech ? [h("td", {}, (c.elevated_pct - avg >= 0 ? "+" : "") + (c.elevated_pct - avg) + " pts"), h("td", {}, c.avg_who5), h("td", {}, c.avg_digital_strain)] : null]));
      out.appendChild(h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, head), h("tbody", {}, body))));
      out.appendChild(Note((d.total_n == null ? "Total hidden. " : "Total in selection: about " + d.total_n + ". ") + d.hidden_cells + " of " + d.cells.length +
        " groups are suppressed (fewer than " + state.meta.k + " respondents, or hidden to prevent recovery by subtraction)."));
      const col = (k) => ({ program: "program", year: "year", residence: "residence", gender: "gender", faculty: "faculty", stage: "stage" }[k] || (state.meta.dimensions.find((x) => x.key === k) || {}).label || k);
      const where = Object.entries(state.filters).filter(([, v]) => v).map(([k, v]) => " AND " + k + " = '" + v + "'").join("");
      if (tech) box.appendChild(TechCard("Query and method", [
        ["OLAP operation", d.by.length === 1 ? "roll-up to one dimension" : "drill-down / dice over " + d.by.length + " dimensions", ],
        ["SQL (simplified)", h("code", {}, "SELECT " + d.by.map(col).join(", ") + ", COUNT(*), SUM(risk_flag), AVG(who5_index) FROM v_response WHERE dataset_id = ?" + where + " GROUP BY " + d.by.map(col).join(", "))],
        ["Average of shown groups", avg + "% (weighted by rounded n)"],
        ["Suppression", d.hidden_cells + " of " + d.cells.length + " cells hidden (k = " + state.meta.k + ", homogeneity guard, complementary suppression)"]], "cohorts-tech"));
    };
    await draw();
  },

  async factors(box) {
    state.fd = state.fd || "All";
    clear(box).appendChild(h("p", { class: "muted" }, "Loading\u2026"));
    const d = await api("factors", state.filters);
    clear(box);
    box.appendChild(Filters(() => TABS.factors(box)));
    if (d.suppressed) return box.appendChild(h("div", { class: "card" }, Suppressed(d.message)));
    box.appendChild(Takeaways(d.takeaways));
    const gaps = d.top_gaps || [];
    if (gaps.length) box.appendChild(h("div", { class: "card", id: "gap-card" }, h("h3", {}, "Biggest differences between answer groups"),
      h("div", { class: "chartbox" }, Dumbbell({ label: "Highest and lowest answer group for the questions with the biggest differences",
        ref: d.overall_pct, rows: gaps.map((g) => ({ label: g.label, strong: g.strong,
          a: { v: g.hi.pct, text: g.hi.pct + "% \u00B7 " + g.hi.band }, b: { v: g.lo.pct, text: g.lo.pct + "% \u00B7 " + g.lo.band } })) })),
      Legend([{ color: "#B5675A", label: "highest answer group" }, { color: "#3F9C8D", label: "lowest answer group" }, { color: "#9AA8B8", label: "grey rows: chi-square test not significant" }]),
      Explain("Each row is one survey question. The red dot is the answer where low well-being is most common, the teal dot where it is least common. A long line means the answer to that question goes with a big difference in well-being. Grey rows are questions where a chi-square test says the difference could be chance. This shows things that go together, not what causes what.",
        "Each row is one question. The dots show the share with a " + EL() + " score in the answer group where it is highest and lowest; the longer the line, the bigger the difference. Grey = the question's chi-square test of independence is not significant at the 5% level (p \u2265 0.05). Association only \u2014 not cause.")));
    if (isTech() && d.all_gaps) box.appendChild(h("div", { class: "card", id: "gaps-table" }, h("h3", {}, "All questions ranked by gap"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Question", "Domain", "Highest group", "Lowest group", "Gap (pts)", "\u03C7\u00B2 (df)", "p", "Linked?"].map((x) => h("th", {}, x)))),
        h("tbody", {}, d.all_gaps.map((g) => h("tr", {}, h("td", {}, g.label), h("td", {}, g.domain), h("td", {}, g.hi.band + " \u00B7 " + g.hi.pct + "%"), h("td", {}, g.lo.band + " \u00B7 " + g.lo.pct + "%"),
          h("td", {}, h("b", {}, g.gap)), h("td", {}, g.chi2 ? f1(g.chi2.chi2) + " (" + g.chi2.df + ")" : "\u2013"), h("td", {}, g.chi2 ? fmtP(g.chi2.p) : "\u2013"),
          h("td", {}, g.strong ? h("b", {}, "yes") : "no")))))),
      Note("Gap = highest minus lowest " + EL() + " share across a question's shown answer bands (n \u2265 10). \u201CLinked\u201D = chi-square test of independence between all shown bands and the class, significant at the 5% level (p < 0.05).")));
    if (!isTech()) box.appendChild(h("div", {}, h("button", { class: "btn ghost", id: "factors-all", onclick: () => { state.fAll = !state.fAll; TABS.factors(box); } },
      state.fAll ? "Hide the individual questions" : "Show every question")));
    if (isTech() || state.fAll) {
      box.appendChild(h("div", { class: "pills" }, ["All", "Academic", "Life", "Digital"].map((dm) =>
        h("button", { class: "pill" + (state.fd === dm ? " on" : ""), id: "pill-" + dm, onclick: () => { state.fd = dm; TABS.factors(box); } }, dm))));
      box.appendChild(Explain("One small chart per question. Each bar is one possible answer, and its height is the share of students who gave that answer and have a low well-being score. The dashed line is the share across everyone (" + d.overall_pct + "%): bars above it are answers that go with lower well-being.",
        "Each chart shows the " + EL() + " share within every answer band of one question; the dashed line is the overall share (" + d.overall_pct +
        "%). Bars above the line mark answers more common among students with a " + EL() + " score. Hover a bar for n. Association only \u2014 not cause."));
      if (d.collapsed) box.appendChild(Note("With a small sample, neighbouring answer bands are merged (for example the two lowest and two highest of five) so each bar covers enough students to be shown. The merge rule is fixed and does not depend on the data."));
      box.appendChild(h("div", { class: "grid minis" }, d.features.filter((f) => state.fd === "All" || f.domain === state.fd).map((f) =>
        h("div", { class: "card mini" }, h("h3", {}, f.label, h("span", { class: "dom dom-" + f.domain.toLowerCase() }, f.domain)),
          BarChart({ width: 300, height: 210, ref: d.overall_pct, refLabel: "", label: (isTech() ? "Elevated-risk share" : "Low well-being share") + " by " + f.label,
            data: f.cells.map((c) => ({ label: c.labels[f.key], suppressed: c.suppressed, value: c.elevated_pct,
              tip: c.suppressed ? "" : c.labels[f.key] + ": " + c.elevated_pct + "% " + EL() + " (n\u2248" + c.n + ")" })) })))));
    }
  },

  async clusters(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Clustering…"));
    const d = await api("clusters", { k: state.k || "" });
    clear(box);
    if (d.insufficient) return box.appendChild(Banner(d.message));
    box.appendChild(Takeaways(d.takeaways));
    if (isTech()) {
      box.appendChild(h("div", { class: "card" }, h("h3", {}, "Behavioural clusters"), Note(d.method + ". Clusters group students with similar answers; they are not diagnoses."),
        h("div", { class: "filters" }, h("label", {}, "Number of clusters",
          h("select", { id: "k", onchange: (e) => { state.k = e.target.value; TABS.clusters(box); } },
            h("option", { value: "" }, "Auto (elbow, k = " + d.elbow_k + ")"), [2, 3, 4, 5, 6, 7, 8].map((k) => h("option", { value: k, selected: String(state.k) === String(k) }, k)))),
          h("span", { class: "badge reasonable", id: "elbow-badge" }, "Elbow at k = " + d.elbow_k + " ", Info("elbow"))),
        Note("E (absolute-error criterion) is the k-medoids objective: the sum, over all students, of the Gower distance to their group's medoid. It always falls as k grows; the elbow is the k after which extra clusters buy little. Survey answers rarely form sharp clusters, so treat the groups as a description of this sample, not as types of student.")));
    }
    const ks = Object.keys(d.k_costs).map(Number).sort((a, b) => a - b), ec = ks.map((k) => d.k_costs[k]);
    const shown = d.clusters.filter((c) => !c.suppressed);
    const bubbleSvg = ClusterBubble(shown);
    const bubble = bubbleSvg ? ChartBox("How the patterns compare", bubbleSvg,
      Explain("Each bubble is one pattern of habits found in the answers; bigger bubbles cover more students. Bubbles further right have more phone and screen strain; higher bubbles have more students with a low well-being score. Patterns are found from habits only, so a high bubble means those habits go with low well-being.",
        "One bubble per cluster (never one per student): x = mean digital strain (4–20), y = elevated share, area ∝ cluster size (rounded). Suppressed clusters are not drawn.")) : null;
    if (isTech()) {
      const lo = Math.floor(Math.min(...ec) * 0.95), hi = Math.ceil(Math.max(...ec) * 1.02);
      box.appendChild(h("div", { class: "grid two" },
        ChartBox("Choosing k: the elbow of E", LineChart({ label: "Absolute-error criterion E for each number of clusters", xDomain: [ks[0], ks[ks.length - 1]], yDomain: [lo, hi],
          xTicks: ks, yTicks: [lo, Math.round((lo + hi) / 2), hi], xLabel: "number of clusters (k)", yLabel: "E (sum of distances to medoid)", highlight: { x: d.elbow_k, y: d.k_costs[d.elbow_k] },
          series: [{ name: "E", color: "#1F3A5F", markers: true, points: ks.map((k) => [k, d.k_costs[k]]) }] }),
          Note("The ringed point is the elbow: the k farthest below the straight line from the first to the last k. Beyond it, each extra cluster lowers E only a little.")),
        shown.length ? ChartBox("How each cluster differs from the average student",
          Heatmap({ label: "Heatmap of cluster profiles", rows: shown[0].profile.map((p) => p.feature + " (" + p.domain[0] + ")"), cols: shown.map((c) => "Cluster " + (c.id + 1)), rowW: 210, cellW: 78,
            color: (v) => ramp((v + 1) / 2, DIV), legend: { from: "below average", to: "above average", at: (t) => t * 2 - 1 },
            get: (r, c) => { const cl = shown.find((x) => "Cluster " + (x.id + 1) === c), p = cl.profile.find((x) => x.feature + " (" + x.domain[0] + ")" === r);
              return { value: p.z, text: Math.abs(p.z) < 0.05 ? "0.0" : (p.z > 0 ? "+" : "") + p.z.toFixed(1), tip: p.feature + ": " + p.z.toFixed(2) + " standard deviations vs average" }; } }),
          Note("Blue = answers lower than average, orange = higher (z-score normalisation). This shows direction only, not good or bad (e.g. higher sleep is healthy, higher strain is not).")) : null));
      if (bubble) box.appendChild(bubble);
    } else if (bubble) box.appendChild(bubble);
    box.appendChild(h("div", { class: "grid cards" }, d.clusters.map((c) => h("div", { class: "card", id: "cluster-" + c.id },
      h("h3", {}, (isTech() ? "Cluster " : "Pattern ") + (c.id + 1)),
      c.suppressed ? Suppressed(c.message) : isTech() ? [
        h("p", { class: "muted" }, "about " + c.n + " students (" + c.pct + "%) · elevated-risk share " + c.elevated_pct + "% · avg WHO-5 " + c.avg_who5),
        h("p", { class: "label" }, c.label),
        h("ul", { class: "plain" }, c.top_features.map((f) => h("li", {}, h("b", {}, f.feature + ": " + f.band), " — " + f.cluster_pct + "% of this cluster vs " + f.overall_pct + "% overall (" + f.domain + ")")))] : [
        h("p", { class: "muted" }, "About " + c.pct + "% of students (around " + c.n + ")"),
        PeopleRow(c.elevated_pct, "about " + Math.round(c.elevated_pct / 10) + " in 10 have a low well-being score"),
        h("p", { class: "label" }, "What sets this group apart"),
        h("ul", { class: "plain" }, c.top_features.slice(0, 3).map((f) => h("li", {}, f.feature + ": " + f.band + " (" + f.cluster_pct + "% here, " + f.overall_pct + "% overall)")))]))));
    if (!isTech()) box.appendChild(Explain("Each card is one pattern: how many students share it, how many of them have a low well-being score (the figures), and the answers that are much more common in this pattern than overall. Use it to see which combinations of habits travel together.", null));
    if (!isTech()) box.appendChild(Note("Patterns describe how answers group together in this sample. They are not types of student and say nothing about any one person.", "warn"));
    box.appendChild(TechCard("Method and settings", [
      ["Features", "the 20 behaviour answers (Q5–Q24) as ordinal codes; context (program, year, residence, gender) excluded"],
      ["Distance", "Gower: mean over features of |xᵢ − xⱼ| ÷ (number of states − 1) of the feature (0–1)"],
      ["Algorithm", "k-medoids by PAM: BUILD (greedy central medoids) then SWAP (best medoid ↔ non-medoid exchange until none lowers E)"],
      ["Choosing k", "elbow of E over k = 2–8; chosen k = " + d.k + (state.k ? " (set by you)" : " (elbow)")],
      ["E by k", ks.map((k) => k + ": " + d.k_costs[k]).join(" · ")],
      ["Compared with k-means", d.kmeans ? "E " + d.kmeans.cost_kmeans + " for k-means vs " + d.kmeans.cost_kmedoids + " for k-medoids (same Gower yardstick); " + d.kmeans.agreement_pct + "% of students grouped the same way; k-means centres are averages (e.g. " + d.kmeans.example.question + " = " + d.kmeans.example.centroid + "), not real answers" : "–"],
      ["Profile values", "z-scores: (cluster mean − overall mean) ÷ overall SD per feature"],
      ["Privacy", "clusters under k = " + state.meta.k + " suppressed; sizes rounded to 5"]], "clusters-tech"));
  },

  async classification(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Training models…"));
    const d = await api("classification");
    clear(box);
    if (d.insufficient) return box.appendChild(Banner(d.message));
    box.appendChild(Takeaways(d.takeaways));
    if (!isTech()) {
      const bm = d.models.find((m) => m.name === d.active);
      box.appendChild(h("div", { class: "grid two", id: "plain-model" },
        h("div", { class: "card" }, h("h3", {}, "When the model flags a student"), PeopleRow(bm.precision * 100, "about " + Math.round(bm.precision * 10) + " of 10 flagged students really have a low score"), Explain("Out of every 10 students the model would flag as likely to have a low score, this many really do. The rest are false alarms. Higher is better.", null)),
        h("div", { class: "card" }, h("h3", {}, "Students with a low score"), PeopleRow(bm.recall * 100, "the model finds about " + Math.round(bm.recall * 10) + " of every 10"), Explain("Out of every 10 students who really have a low score, this many are picked up by the model. The rest are missed. Higher is better.", null))));
      box.appendChild(Explain("The model is right about " + Math.round(bm.accuracy * 10) + " times in 10 on students it was not trained on. It is a rough group-level indicator, far from perfect.", null));
      box.appendChild(h("div", { class: "card" }, h("h3", {}, "Which answers tell students apart most"),
        h("div", { class: "barlist" }, d.importance.slice(0, 6).map((f) => h("div", { class: "barrow" }, h("div", { class: "barlabel" }, f.feature + " (" + f.domain + ")"),
          Bar(f.importance / d.importance[0].importance * 100, "", "dom-" + f.domain.toLowerCase())))),
        Explain("A longer bar means knowing that answer tells you more about who has a low well-being score (information gain, the measure the ID3 decision tree uses). It says which answers are useful for spotting low well-being, not which ones cause it.", null)));
      box.appendChild(h("div", { class: "card", id: "tree-card" }, h("h3", {}, "A simple path through the answers"), h("div", { class: "chartbox" }, TreeChart(d.tree, { label: "Decision tree flowchart" })),
        Explain("Read left to right, like a flowchart. Each box asks about one answer and splits students into two groups; the coloured boxes at the end show what share of each final group has a low score (redder = more). It is the model's reasoning made visible.", null)));
      return box.appendChild(Note(d.limitations, "warn"));
    }
    const bestF1 = Math.max(...d.models.map((m) => m.f1));
    const cell = (m, key) => h("td", {}, key === "f1" && m.f1 === bestF1 ? h("b", {}, m[key]) : m[key]);
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Model comparison (5-fold cross-validation, n=" + d.n + ")"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Model", "Accuracy", "Precision", "Recall", "F1"].map((x) => h("th", {}, x)))),
        h("tbody", {}, d.models.map((m) => h("tr", { class: m.name === d.active ? "active" : "" },
          h("td", {}, m.name + (m.name === d.active ? " (best F1)" : "")), cell(m, "accuracy"), cell(m, "precision"), cell(m, "recall"), cell(m, "f1")))))),
      h("span", { class: "badge " + ({ weak: "weak", moderate: "reasonable", good: "strong" }[d.quality] || "weak") }, "Predictive signal: " + d.quality, " ", Info("f1")),
      Note("Every figure is measured on students the model was not trained on (each of the 5 folds is held out once). Accuracy = (TP + TN) ÷ all; precision = TP ÷ (TP + FP); recall = TP ÷ (TP + FN); F1 = 2 · precision · recall ÷ (precision + recall)."),
      Note("Target: elevated risk (WHO-5 index < 50). Predictors: the 20 behaviour questions only — the WHO-5 items are excluded because they define the label.")));
    const c = d.confusion, mx = Math.max(c.tn, c.fp, c.fn, c.tp);
    const shade = (v, good) => "background:" + (good ? "rgba(42,157,143," : "rgba(181,103,90,") + (0.12 + 0.6 * v / mx).toFixed(2) + ")";
    box.appendChild(h("div", { class: "grid two" },
      h("div", { class: "card" }, h("h3", {}, "Confusion matrix — " + d.active),
        h("table", { class: "confusion" }, h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Predicted not elevated"), h("th", {}, "Predicted elevated"))),
          h("tbody", {}, h("tr", {}, h("th", {}, "Actually not elevated"), h("td", { style: shade(c.tn, true) }, c.tn), h("td", { style: shade(c.fp, false) }, c.fp)),
            h("tr", {}, h("th", {}, "Actually elevated"), h("td", { style: shade(c.fn, false) }, c.fn), h("td", { style: shade(c.tp, true) }, c.tp)))),
        Note("Teal = correct, terracotta = errors; deeper shade = more students. Counts are rounded to 5."),
        Note("Out-of-fold predictions for all " + d.n + " respondents; counts describe model evaluation, not any individual.")),
      h("div", { class: "card" }, h("h3", {}, "Which answers matter most (" + d.importance_source + ")"),
        h("div", { class: "barlist" }, d.importance.slice(0, 10).map((f) => h("div", { class: "barrow" }, h("div", { class: "barlabel" }, f.feature + " (" + f.domain + ")"),
          Bar(f.importance / d.importance[0].importance * 100, f.importance.toFixed(3) + " bits", "dom-" + f.domain.toLowerCase())))),
        Note("Gain(A) = Info(D) − Info_A(D), splitting on every answer of the question. Worked step by step in How it works › Classification."))));
    box.appendChild(h("div", { class: "card", id: "tree-rules" }, h("h3", {}, "Rule-based classification: IF-THEN rules from the tree"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["IF", "THEN", "Coverage", "Accuracy"].map((x) => h("th", {}, x)))),
        h("tbody", {}, (d.tree_rules || []).map((r) => h("tr", {}, h("td", {}, r.if.join(" AND ")), h("td", {}, h("b", {}, r.then)), h("td", {}, r.coverage == null ? "small" : r.coverage + "%"), h("td", {}, r.accuracy + "%")))))),
      Note("One rule per leaf of the depth-3 tree. Coverage = share of students the rule applies to; accuracy = share of them it classifies correctly. Rules are mutually exclusive and together cover everyone.")));
    box.appendChild(h("div", { class: "card", id: "tree-card" }, h("h3", {}, "Decision tree (depth 3, information gain) — readable IF/THEN paths"), h("div", { class: "chartbox" }, TreeChart(d.tree, { label: "Decision tree flowchart" })),
      Note("Read left to right: each box is a group of students, small text says how they got there, and the colour of the end boxes shows the share with an elevated-risk score. Sizes are rounded to the nearest 5."),
      h("details", {}, h("summary", {}, "Show as text"), h("pre", {}, d.tree_text), Note("class 1 = elevated risk, class 0 = not elevated."))));
    box.appendChild(TechCard("Evaluation setup", [
      ["Evaluation", "stratified 5-fold cross-validation (shuffled, seed 0): every student is predicted by a model trained without them"],
      ["Class balance", d.elevated_share_pct + "% elevated"],
      ["Decision tree", "ID3's criterion (entropy / information gain), max depth 3, min 20 per leaf; splits are two-way (answer ≤ t / > t) rather than one branch per answer. The drawn tree and its IF-THEN rules are this same model"],
      ["Naive Bayes", "categorical (discrete answers, each coded 0..M-1), Laplace smoothing (+1)"],
      ["k-NN", "k = 15, z-score normalised features, Euclidean distance"],
      ["Linear SVM", "z-score normalised features, linear kernel, C = 0.05; class = side of the maximum-margin hyperplane"],
      ["Neural network", "20 inputs → 8 hidden sigmoid units → 1 sigmoid output; back-propagation by gradient descent, learning rate 0.1, 300 epochs"],
      ["Best model", "highest F1 (balances precision and recall on the minority class)"],
      ["Leakage guard", "WHO-5 items (which define the label) are never predictors"]], "classification-tech"));
    box.appendChild(Note(d.limitations, "warn"));
  },

  async rules(box) {
    const p = state.rp || (state.rp = { min_support: "", min_confidence: "", min_lift: "", algorithm: "fpgrowth" });
    const RANGE = { min_support: [0.005, 0.5, 0.005, "Minimum support"], min_confidence: [0.3, 1, 0.05, "Minimum confidence"], min_lift: [1, 5, 0.1, "Minimum lift"] };
    const controls = (d) => {
      if (d) for (const k of Object.keys(RANGE)) if (p[k] === "") p[k] = String(d.effective[k]);   // show the thresholds the server chose for this sample size
      const inp = (k) => { const [lo, hi, step, name] = RANGE[k];
        return h("label", {}, name, h("input", { id: "r-" + k, type: "number", min: lo, max: hi, step, value: p[k], onchange: (e) => { p[k] = e.target.value; } }),
          h("span", { class: "hint" }, lo + " to " + hi)); };
      return h("div", { class: "card" }, h("h3", {}, "Association rules to elevated risk"),
        Note("A rule reads: students with ALL of these answers are more likely to be in the elevated-risk group. Support is the share of all students matching; confidence is the share of matching students who are elevated; lift is confidence divided by the overall elevated share (above 1 means positively correlated)."),
        h("div", { class: "filters aligned" }, inp("min_support"), inp("min_confidence"), inp("min_lift"),
          h("label", {}, "Algorithm", h("select", { id: "r-algorithm", onchange: (e) => { p.algorithm = e.target.value; } },
            ["fpgrowth", "apriori"].map((x) => h("option", { value: x, selected: p.algorithm === x }, x === "fpgrowth" ? "FP-Growth" : "Apriori"))), h("span", { class: "hint" }, "same rules, different method")),
          h("div", { class: "actions" }, h("button", { class: "btn", id: "r-apply", onclick: () => TABS.rules(box) }, "Apply"),
            h("button", { class: "btn ghost", id: "r-reset", onclick: () => { state.rp = null; TABS.rules(box); } }, "Reset to defaults"))));
    };
    clear(box).appendChild(h("p", { class: "muted" }, "Mining frequent patterns…"));
    let d;
    try { d = await api("rules", p); }
    catch (e) {                                              // keep the inputs on screen so the value can be corrected
      clear(box); box.appendChild(controls(null));
      return box.appendChild(h("div", { class: "banner", role: "alert", id: "rules-error" }, h("span", {}, e.message + ". Change the value above and press Apply, or reset to defaults.")));
    }
    clear(box);
    if (d.insufficient) return box.appendChild(Banner(d.message));
    box.appendChild(Takeaways(isTech() ? d.takeaways : d.takeaways.filter((t) => !t.startsWith("Students who answered"))));      // Plain shows each pattern as a card instead
    if (!isTech()) return RulesPlain(box, d);
    box.appendChild(controls(d));
    const out = h("div", { class: "card", id: "rules-card" });
    box.appendChild(out);
    if (!d.rules.length) return out.appendChild(h("p", { class: "muted", id: "rules-empty" }, "No rules meet these thresholds. Try lowering minimum support, confidence or lift."));
    out.appendChild(Note(d.total_rules + " rules found (showing the " + d.rules.length + " with the highest lift) · " + (d.algorithm === "fpgrowth" ? "FP-Growth" : "Apriori") + " " + d.runtime_ms + " ms vs " +
      (d.compare.other_algorithm === "fpgrowth" ? "FP-Growth" : "Apriori") + " " + d.compare.other_runtime_ms + " ms · identical frequent itemsets: " + (d.compare.identical_itemsets ? "yes" : "NO") +
      " · every rule backed by at least " + d.min_count + " students. Runtime depends on implementation and data size: here Apriori uses fast bitset counting, and FP-Growth's usual advantage appears on larger data at lower support."));
    const top = d.rules[0], base = top.confidence / top.lift, anteN = Math.round(top.n / top.confidence);
    box.appendChild(TechCard("Worked example: the top rule", [
      ["Rule", top.antecedent.join(" ∧ ") + "  ⇒  RISK = elevated"],
      ["N (students mined)", d.n],
      ["Students with all the answers (A)", "≈" + anteN + "  (= n ÷ confidence)"],
      ["Of those, elevated (A ∧ B)", "≈" + top.n + " (rounded to 5)"],
      ["Support", "n(A ∧ B) ÷ N = " + top.n + " ÷ " + d.n + " = " + top.support],
      ["Confidence", "n(A ∧ B) ÷ n(A) = " + top.confidence],
      ["Base rate P(B)", (base * 100).toFixed(1) + "% of all students are elevated"],
      ["Lift", "confidence ÷ P(B) = " + top.confidence + " ÷ " + base.toFixed(3) + " = " + f2(top.lift)],
      ["Cosine", top.quality ? f3n(top.quality.cosine) + "  = P(A ∧ B) ÷ √(P(A) · P(B)) (see How it works › Rule quality)" : "–"],
      ["χ² (2×2)", top.quality ? f1(top.quality.chi2) + (top.quality.chi2 > 3.84 ? " > 3.84: not independent at 5%" : " ≤ 3.84") : "–"],
      ["Thresholds in force", "support ≥ " + d.effective.min_support + " (and ≥ " + d.min_count + " students), confidence ≥ " + d.effective.min_confidence + ", lift ≥ " + d.effective.min_lift + ", antecedent ≤ 3 items"]], "rules-tech"));
    const sup = d.rules.map((r) => r.support * 100), conf = d.rules.map((r) => r.confidence * 100), lifts = d.rules.map((r) => r.lift);
    const lo = Math.min(...lifts), hi = Math.max(...lifts);
    const xLo = Math.max(0, Math.floor(Math.min(...sup)) - 0.5), xHi = Math.ceil(Math.max(...sup)) + 0.5;
    const yLo = Math.floor(Math.min(...conf) / 5) * 5 - 2, yHi = Math.min(100, Math.ceil(Math.max(...conf) / 5) * 5 + 3);
    const ticks = (a, c, n) => { const step = Math.max(1, Math.round((c - a) / n)); const o = []; for (let t = Math.ceil(a); t <= c; t += step) o.push(t); return o; };
    out.appendChild(h("div", { class: "chartbox" }, Scatter({ label: "Bubble chart of association rules: support versus confidence, bubble size is lift",
      xDomain: [xLo, xHi], yDomain: [yLo, yHi], xTicks: ticks(xLo, xHi, 5), yTicks: ticks(yLo, yHi, 5), xLabel: "support (% of all students)", yLabel: "confidence (%)", xFmt: (v) => v + "%",
      points: d.rules.map((r) => ({ x: r.support * 100, y: r.confidence * 100, r: 4 + (hi === lo ? 4 : ((r.lift - lo) / (hi - lo)) * 7), color: DOMAIN_COLOR[r.domain],
        tip: r.antecedent.join(" AND ") + "  |  n=" + r.n + ", confidence " + Math.round(r.confidence * 100) + "%, lift " + f2(r.lift) })) }),
      Legend(["Academic", "Life", "Digital", "Mixed"].map((k) => ({ color: DOMAIN_COLOR[k], label: k === "Mixed" ? "Mixed (cross-domain)" : k }))),
      Note("Each bubble is one rule. Higher = more reliable, further right = more common, bigger = stronger lift. Colour shows which domain the conditions come from; amber rules combine domains.")));
    out.appendChild(h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["If the student has all of…", "n (≈)", "Support", "Confidence", "Lift", "Cosine", "χ²"].map((x) => h("th", {}, x)))),
      h("tbody", {}, d.rules.map((r) => h("tr", {}, h("td", {}, r.antecedent.map((a) => h("span", { class: "tag" }, a))), h("td", {}, r.n),
        h("td", {}, (r.support * 100).toFixed(1) + "%"), h("td", {}, (r.confidence * 100).toFixed(0) + "%"), h("td", {}, h("b", {}, f2(r.lift))), h("td", {}, r.quality ? f3n(r.quality.cosine) : "–"), h("td", {}, r.quality ? f1(r.quality.chi2) : "–")))))));
  },

  async report(box) {
    const kind = state.reportKind || "summary", full = kind === "full";
    clear(box).appendChild(h("p", { class: "muted" }, "Preparing the report\u2026"));
    const ov = await api("overview", state.filters);
    const fa = ov.suppressed ? null : await api("factors", state.filters);
    const hm = ov.suppressed ? null : await api("cohorts", { by: ov.grain.by.join(","), ...state.filters });
    const ext = full && !ov.suppressed ? { cl: await api("clusters"), cf: await api("classification"), ru: await api("rules"), pr: await api("privacy") } : null;
    clear(box);
    const m = state.meta, synthetic = m.provenance === "synthetic";
    const chosen = Object.entries(state.filters).filter(([, v]) => v).map(([k, v]) => k + ": " + v);
    const toolbar = h("div", { class: "report-toolbar card" },
      h("div", { class: "seg", role: "group", "aria-label": "Report type" }, [["summary", "One-page summary"], ["full", "Full report"]].map(([k, t]) =>
        h("button", { id: "report-" + k, class: "segbtn" + (kind === k ? " on" : ""), "aria-pressed": kind === k ? "true" : "false", onclick: () => { state.reportKind = k; TABS.report(box); } }, t))),
      h("button", { class: "btn", id: "report-print", onclick: () => { if (typeof window !== "undefined" && window.print) window.print(); } }, "Print or save as PDF"),
      h("span", { class: "note", style: "margin:0" }, "In the print window, choose \u201CSave as PDF\u201D as the destination."));
    box.appendChild(toolbar);
    const sec = (title, ...kids) => h("section", { class: "rep-sec" }, h("h2", {}, title), ...kids);
    const bullets = (list) => h("ul", { class: "rep-list" }, (list || []).map((t) => h("li", {}, t)));
    const doc = h("article", { class: "report", id: "report-doc" },
      h("header", { class: "rep-head" }, h("div", {}, h("h1", {}, "Student well-being " + (full ? "report" : "summary")),
          h("p", { class: "muted" }, "Meridian \u00B7 " + new Date().toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" }) + (chosen.length ? " \u00B7 " + chosen.join(", ") : " \u00B7 all students in scope"))),
        h("span", { class: "rep-tag " + (synthetic ? "synthetic" : "real"), id: "report-tag" }, synthetic ? "Synthetic development data \u2014 illustrative only" : "Real anonymous survey data \u2014 " + m.round_label)));
    if (synthetic) doc.appendChild(h("p", { class: "rep-warn" }, "This report was produced from synthetic practice data. Its figures are not findings about real students."));
    if (ov.suppressed) {
      doc.appendChild(sec("No figures to show", h("p", {}, "This selection covers fewer than " + ov.k + " students, so nothing is reported.")));
      return box.appendChild(doc);
    }
    const k = ov.kpis;
    doc.appendChild(sec("Key points", bullets(ov.takeaways)));
    doc.appendChild(h("div", { class: "rep-kpis" },
      [[(k.responses_exact ? "" : "\u2248") + k.responses, "students"], [k.elevated_pct + "%", "low well-being score"], [k.avg_who5, "average WHO-5 (0\u2013100)"], [k.avg_digital_strain, "average digital strain (4\u201320)"]]
        .map(([v, l]) => h("div", { class: "rep-kpi" }, h("div", { class: "kpi-value" }, v), h("div", { class: "kpi-note" }, l)))));
    doc.appendChild(h("div", { class: "rep-two" },
      sec("Of every 10 students", PeopleRow(k.elevated_pct, "about " + Math.round(k.elevated_pct / 10) + " have a low well-being score (WHO-5 below 50)")),
      sec("Score distribution", BarChart({ label: "Histogram of WHO-5 index scores", unit: "", divider: { before: 5, label: "cut-off 50" }, width: 420, height: full ? 220 : 185,
        data: ov.histogram.map((b) => ({ label: b.label, suppressed: b.suppressed, value: b.n, color: b.elevated ? "#C98B80" : "#6FB0A4", tip: b.label + ": about " + b.n + " students" })) }))));
    const brief = (list) => (full || list.length <= 3 ? list : [list[0], list[1], list[list.length - 1]]);       // the one-page summary keeps the headline and the caveat
    if (fa) doc.appendChild(sec("What goes with a low well-being score", bullets(brief(fa.takeaways)),
      (fa.top_gaps || []).length ? Dumbbell({ label: "Highest and lowest answer group for the questions with the biggest differences", ref: fa.overall_pct, width: 640, rowH: full ? 44 : 32,
        rows: fa.top_gaps.slice(0, full ? 6 : 3).map((g) => ({ label: g.label, strong: g.strong, a: { v: g.hi.pct, text: g.hi.pct + "% \u00B7 " + g.hi.band }, b: { v: g.lo.pct, text: g.lo.pct + "% \u00B7 " + g.lo.band } })) }) : null));
    if (full) {
      doc.appendChild(sec("Share with a low score, by " + hm.by_labels.join(" and "), RiskHeatmap(hm, "Heatmap of low well-being share by " + hm.by_labels.join(" and ")),
        Note("Hatched cells are hidden because fewer than " + ov.k + " students fall in them.")));
      const cl = ext.cl, cf = ext.cf, ru = ext.ru, pr = ext.pr;
      if (!cl.insufficient) doc.appendChild(sec("Patterns of habits", bullets(cl.takeaways), (() => { const sv2 = ClusterBubble(cl.clusters.filter((c) => !c.suppressed)); return sv2; })()));
      if (!cf.insufficient) doc.appendChild(sec("Can habits predict low well-being?", bullets(cf.takeaways)));
      if (!ru.insufficient) doc.appendChild(sec("Combinations of answers", bullets(ru.takeaways)));
      doc.appendChild(sec("How privacy was protected", h("p", {}, "Groups with fewer than " + pr.k + " students are hidden, group sizes are rounded to the nearest 5, and access is limited by role. This lowers the risk of identifying anyone; it does not remove it."),
        bullets(pr.rules.slice(0, 4))));
      if (!cf.insufficient && !cl.insufficient) doc.appendChild(sec("Technical appendix", h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Model", "Accuracy", "Precision", "Recall", "F1"].map((x) => h("th", {}, x)))),
          h("tbody", {}, cf.models.map((mo) => h("tr", {}, h("td", {}, mo.name), h("td", {}, mo.accuracy), h("td", {}, mo.precision), h("td", {}, mo.recall), h("td", {}, mo.f1)))))),
        h("p", { class: "note" }, "5-fold cross-validated. Clusters: " + cl.k + " (k-medoids on Gower distance, k at the elbow of the absolute-error criterion). Association rules: " + ru.total_rules + " found at support \u2265 " + ru.effective.min_support + ", confidence \u2265 " + ru.effective.min_confidence + ", lift \u2265 " + ru.effective.min_lift + ".")));
    }
    doc.appendChild(h("footer", { class: "rep-foot" }, "This report describes groups of students, not individuals. WHO-5 is a screening indicator, not a diagnosis. Patterns are associations, not causes."));
    box.appendChild(doc);
  },

  async settings(box) {
    clear(box);
    const old = h("input", { type: "password", id: "pw-old", autocomplete: "current-password" }), nw = h("input", { type: "password", id: "pw-new", autocomplete: "new-password" });
    const again = h("input", { type: "password", id: "pw-again", autocomplete: "new-password" }), msg = h("div", { id: "pw-msg", role: "status" });
    const say = (text, ok) => { clear(msg).appendChild(h("div", { class: ok ? "okbox card" : "banner", role: "alert" }, text)); };
    if (state.user && state.user.demo) { box.appendChild(h("div", { class: "card" }, h("h3", {}, "Demo account"), Note("You are using the shared read-only demo. It has no password and cannot be changed. Sign out to use your own account."))); return; }
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Change password"),
      Note("Use at least 10 characters. The published demo passwords are not accepted. Changing it signs out every other session."),
      h("div", { class: "uploadform" }, h("label", {}, "Current password", old), h("label", {}, "New password", nw), h("label", {}, "Repeat new password", again),
        h("div", {}, h("button", { class: "btn", id: "pw-save", onclick: async () => {
          if (nw.value !== again.value) return say("The two new passwords do not match.", false);
          try {
            const r = await api("account/password", null, { method: "POST", body: { old_password: old.value, new_password: nw.value } });
            state.token = r.token; sessionStorage.setItem("m_token", r.token); state.user.must_change_password = false; state.meta = await api("meta");
            await showTab("settings"); say("Password changed.", true);
          } catch (e) { say(e.message, false); } } }, "Change password")), msg)));
  },

  async privacy(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Loading\u2026"));
    const d = await api("privacy");
    clear(box);
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "How privacy is enforced (k = " + d.k + ")"), h("ul", {}, d.rules.map((r) => h("li", {}, r))),
      h("h3", {}, "What this does not claim"), h("ul", {}, d.limits.map((r) => h("li", {}, r))),
      h("p", {}, h("b", {}, "Quasi-identifiers: "), d.quasi_identifiers.map((q) => q.label).join(", "))));
    const jit = {};
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Reportability by level of detail"),
      Note("The more dimensions combined, the more groups fall below k. This is the privacy/utility trade-off."),
      h("div", { class: "chartbox" }, Scatter({ label: "Share of respondents in reportable groups, by number of dimensions combined", xDomain: [0.5, 4.5], yDomain: [0, 105], xTicks: [1, 2, 3, 4], yTicks: [0, 25, 50, 75, 100],
        xLabel: "number of quasi-identifiers combined", yLabel: "% of respondents in reportable groups", xFmt: (v) => v + (v === 1 ? " dimension" : " dimensions"),
        points: d.coverage.map((r) => { const n = r.dimensions.length; jit[n] = (jit[n] || 0) + 1; return { x: n + (jit[n] - 1 - (d.coverage.filter((q) => q.dimensions.length === n).length - 1) / 2) * 0.08, y: r.respondents_reportable_pct, r: 7,
          color: "#2A9D8F", tip: r.dimensions.join(" \u00D7 ") + ": " + r.respondents_reportable_pct + "% reportable (" + r.suppressed_cells + " of " + r.cells + " groups suppressed)" }; }) })),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Grouped by", "Groups", "Suppressed groups", "Respondents in reportable groups"].map((x) => h("th", {}, x)))),
        h("tbody", {}, d.coverage.map((r) => h("tr", {}, h("td", {}, r.dimensions.join(" \u00D7 ")), h("td", {}, r.cells), h("td", {}, r.suppressed_cells),
          h("td", {}, Bar(r.respondents_reportable_pct, r.respondents_reportable_pct + "%", "low")))))))));
  },

  async admin(box) {
    clear(box);
    const m = state.meta;
    const fileEl = h("input", { type: "file", id: "file", accept: ".csv,text/csv" });
    const rSyn = h("input", { type: "radio", name: "prov", id: "prov-synthetic", value: "synthetic", checked: true });
    const rReal = h("input", { type: "radio", name: "prov", id: "prov-real", value: "real" });
    const round = h("input", { type: "text", id: "round", placeholder: "e.g. 2026-Sem1 (optional)", maxlength: "40" });
    const hint = h("p", { class: "note", id: "prov-hint" });
    const status = h("div", { id: "upload-status", role: "status" });
    const btn = h("button", { class: "btn", id: "upload", disabled: true }, "Upload and load");
    const refreshHint = () => { hint.textContent = rReal.checked
      ? "Real data shows the teal \u201CReal Anonymous Survey Data\u201D badge instead of the amber synthetic tag. Only upload anonymous survey answers. It is added next to your other datasets and becomes the active one."
      : "Synthetic / test data keeps the amber \u201CSynthetic Development Dataset\u201D tag visible on every page. It is added next to your other datasets and becomes the active one."; };
    refreshHint();
    rSyn.addEventListener("change", refreshHint); rReal.addEventListener("change", refreshHint);
    fileEl.addEventListener("change", () => { btn.disabled = !(fileEl.files && fileEl.files.length); });
    const fail = (e) => { clear(status).appendChild(h("div", { class: "banner", role: "alert" }, h("div", {}, h("b", {}, e.message),
      e.details ? h("ul", {}, e.details.map((x) => h("li", {}, x))) : null))); };
    btn.addEventListener("click", async () => {
      const f = fileEl.files && fileEl.files[0];
      if (!f) return;
      if (!/\.csv$/i.test(f.name)) return fail(new Error("Please choose a .csv file"));
      if (f.size > 10 * 1024 * 1024) return fail(new Error("File is larger than 10 MB"));
      btn.disabled = true;
      clear(status).appendChild(h("p", { class: "muted" }, "Uploading\u2026"));
      try {
        const r = await api("admin/upload", null, { method: "POST", body: { filename: f.name, csv: await f.text(),
          provenance: rReal.checked ? "real" : "synthetic", round_label: round.value } });
        resetView(); state.adminResult = r; state.meta = await api("meta");
        await showTab("admin");                       // redraws the header too, so the dataset tag updates
      } catch (e) { fail(e); btn.disabled = false; }
    });
    const ds = (m.datasets || []);
    const act = async (path, id) => {
      try { const r = await api(path, null, { method: "POST", body: { dataset_id: id } }); resetView(); state.meta = await api("meta"); state.adminResult = { switched: r }; await showTab("admin"); }
      catch (e) { fail(e); }
    };
    box.appendChild(h("div", { class: "card", id: "datasets-card" }, h("h3", {}, "Datasets"),
      Note("Every dataset you upload is kept. Exactly one is active: it is what every page shows. Switch with the Dataset menu in the header or here."),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Kind", "Round", "Responses", "Loaded", "Status", ""].map((x) => h("th", {}, x)))),
        h("tbody", {}, ds.map((d) => h("tr", { class: d.active ? "active" : "", id: "ds-" + d.dataset_id },
          h("td", {}, h("span", { class: "kind " + d.provenance }, d.provenance === "real" ? "Real" : "Synthetic")), h("td", {}, d.round_label), h("td", {}, d.rows),
          h("td", {}, new Date(d.loaded_at * 1000).toLocaleDateString()), h("td", {}, d.active ? "Active" : ""),
          h("td", {}, d.active ? null : h("button", { class: "btn ghost", id: "activate-" + d.dataset_id, onclick: () => act("admin/dataset/activate", d.dataset_id) }, "Make active"),
            " ", h("button", { class: "btn ghost", id: "delete-" + d.dataset_id, onclick: () => { if (typeof confirm !== "function" || confirm("Delete this dataset? This cannot be undone.")) act("admin/dataset/delete", d.dataset_id); } }, "Delete")))))))));
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Upload a dataset"),
      h("p", { class: "muted", id: "current-dataset" }, "Active dataset: " + (m.provenance === "real" ? "real survey data" : "synthetic development data") + " \u00B7 " + m.round_label),
      h("div", { class: "uploadform" },
        h("label", {}, "1. Choose a CSV file", fileEl),
        h("fieldset", {}, h("legend", {}, "2. What kind of data is it?"),
          h("label", { class: "radio" }, rSyn, "Synthetic / test data"), h("label", { class: "radio" }, rReal, "Real survey data"), hint),
        h("label", {}, "3. Survey round (optional)", round),
        h("div", {}, btn)),
      status,
      Note("Accepts the survey export as-is (Google Forms CSV, or the same Q/W columns). Extra columns such as Timestamp are ignored and never stored. If the file has a problem, nothing is changed. Uploading the same kind and round again replaces that dataset.")));
    if (state.adminResult) {
      const r = state.adminResult; state.adminResult = null;
      let items;
      if (r.switched) items = ["Done. The active dataset is now " + (r.switched.provenance === "real" ? "REAL" : "synthetic") + " (round " + r.switched.round_label + ")."].concat(
        (r.switched.scope_changes || []).map((c) => c.email + " was assigned program \u201C" + c.to + "\u201D for this dataset."));
      else {
        const rp = r.report;
        items = ["Loaded " + rp.rows_ok + " of " + rp.rows_in + " rows as " + (r.provenance === "real" ? "REAL" : "synthetic") + " data (round " + r.round_label + "). It is now the active dataset."]
          .concat(rp.warnings, rp.ignored_columns && rp.ignored_columns.length ? ["Ignored " + rp.ignored_columns.length + " extra column(s), not stored: " + rp.ignored_columns.slice(0, 5).join(", ")] : [],
            (r.scope_changes || []).map((c) => c.email + " was assigned program \u201C" + c.to + "\u201D for this dataset."),
            r.provenance === "real" ? ["Real data is loaded. Before anyone else can reach this server, replace the demo accounts and set MERIDIAN_SECRET."] : []);
      }
      box.appendChild(h("div", { class: "card okbox", id: "upload-result" }, h("h3", {}, r.switched ? "Dataset switched" : "Upload complete"), h("ul", {}, items.map((x) => h("li", {}, x)))));
    }
    const [a, qs] = await Promise.all([api("admin/audit"), api("admin/queries")]);
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Query activity (last 24 h)"),
      Note("Cohort queries are recorded and limited to " + qs.limit + " per " + Math.round(qs.window_s / 60) + " minutes per user. Many distinct queries from one account can indicate an attempt to reconstruct small groups."),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["User", "Last 24 h", "Last hour", "Distinct queries"].map((x) => h("th", {}, x)))),
        h("tbody", {}, qs.users.map((u) => h("tr", {}, h("td", {}, u.email), h("td", {}, u.last_24h), h("td", {}, u.last_hour), h("td", {}, u.distinct_queries))))))));
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Audit log (latest 50)"), h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["When", "Who", "Action", "Detail"].map((x) => h("th", {}, x)))),
      h("tbody", {}, a.events.map((e) => h("tr", {}, h("td", {}, new Date(e.ts * 1000).toLocaleString()), h("td", {}, e.actor), h("td", {}, e.action), h("td", {}, e.detail || ""))))))));
    box.appendChild(Note("Accounts are created and disabled from a shell on the server (python -m scripts.manage_users), so there is no sign-up page to attack. See docs/DEPLOY.md."));
  },
};

// ---------------------------------------------------------------- shell
function resetView() {
  state.filters = { program: "", year: "", residence: "", gender: "" }; state.by = ["program"]; state.fd = "All"; state.k = ""; state.rp = null; state.adminResult = null;
}

Object.assign(TABS, DEEP);                                    // pages from deep.js

async function showTab(tab) {
  if (tab !== state.tab) PLAYED.clear();          // a new visit to a page replays its animations; scrolling back within it does not
  state.tab = tab;
  NATURAL = tab in DEEP;
  renderShell();
  const box = document.getElementById("content");
  try { await TABS[tab](box); }
  catch (e) { clear(box).appendChild(Banner(e.message, () => showTab(tab))); }
}

function closeDrill() { const w = document.getElementById("drill-wrap"); if (w && w.parentNode) w.parentNode.removeChild(w); }
async function openDrill(labels) {
  closeDrill();
  const title = Object.values(labels).join(" \u00B7 "), body = h("div", { class: "drawer-body" }, h("p", { class: "muted" }, "Loading\u2026"));
  root.appendChild(h("div", { class: "drawer-wrap", id: "drill-wrap" }, h("div", { class: "scrim", onclick: closeDrill }),
    h("aside", { class: "drawer", id: "drill", role: "dialog", "aria-modal": "true", "aria-label": "Group details" },
      h("div", { class: "drawer-head" }, h("div", {}, h("p", { class: "note", style: "margin:0" }, "Group"), h("h3", { id: "drill-title" }, title)),
        h("button", { class: "iconbtn", id: "drill-close", "aria-label": "Close", onclick: closeDrill }, "\u2715")), body)));
  try {
    const d = await api("drill", { ...state.filters, ...labels });
    clear(body);
    if (d.suppressed) return body.appendChild(h("div", {}, Suppressed(d.message), Note("This group has fewer than " + state.meta.k + " students, so no figures are shown.")));
    body.appendChild(h("ul", { class: "drill-list" }, d.takeaways.map((t) => h("li", {}, t))));
    body.appendChild(h("div", { class: "card" }, h("h3", {}, "Of every 10 students here"), PeopleRow(d.group.elevated_pct, "about " + Math.round(d.group.elevated_pct / 10) + " have a low well-being score (all students: " + d.overall_pct + "%)")));
    body.appendChild(h("div", { class: "grid two" },
      h("div", { class: "card" }, h("div", { class: "kpi-label" }, ["Average WHO-5 score ", Info("who5")]), h("div", { class: "kpi-value" }, d.group.avg_who5)),
      h("div", { class: "card" }, h("div", { class: "kpi-label" }, "Average digital strain"), h("div", { class: "kpi-value" }, d.group.avg_digital_strain))));
    if (d.differences.length) body.appendChild(h("div", { class: "card" }, h("h3", {}, "What sets this group apart"),
      h("ul", { class: "plain" }, d.differences.map((x) => h("li", {}, h("b", {}, x.question + ": " + x.band), " \u2014 " + x.group_pct + "% here, " + x.overall_pct + "% overall"))),
      Note("Answers this group gives at least 10 points more often than everyone. Association only \u2014 not cause.")));
  } catch (e) { clear(body).appendChild(Banner(e.message)); }
  const cb = document.getElementById("drill-close"); if (cb && cb.focus) cb.focus();
}

function setMode(m) {
  if (state.mode === m) return;
  state.mode = m; pref.set("m_mode", m);
  showTab(state.tab);
}

const TOUR = [
  ["Find your way", "The menu on the left has four parts. Explore shows how students are doing, Models look for patterns, Trust explains what is hidden for privacy, and Manage is for accounts and data."],
  ["Know what you are looking at", "The tag at the top says whether this is synthetic practice data or real anonymous survey answers. Read it before drawing any conclusion."],
  ["Why some groups are hidden", "A group with fewer than 5 students shows \u201CNot shown\u201D or a hatched cell. This keeps anyone from being picked out of a small group."],
  ["Choose how much detail", "Plain gives short written summaries and simple pictures. Technical adds the full charts, statistics and settings. You can switch at any time."],
];
function openTour(i) {
  const old = document.getElementById("tour"); if (old && old.parentNode) old.parentNode.removeChild(old);
  if (i >= TOUR.length) { pref.set("m_tour", "1"); return; }
  const [title, body] = TOUR[i], close = () => { pref.set("m_tour", "1"); const el = document.getElementById("tour"); if (el && el.parentNode) el.parentNode.removeChild(el); };
  const dots = h("div", { class: "dots", "aria-hidden": "true" }, TOUR.map((_, j) => h("i", { class: j === i ? "on" : "" })));
  root.appendChild(h("div", { class: "overlay", id: "tour", role: "dialog", "aria-modal": "true", "aria-labelledby": "tour-title" },
    h("div", { class: "card tourcard" }, h("p", { class: "note", style: "margin:0" }, "Step " + (i + 1) + " of " + TOUR.length), h("h3", { id: "tour-title" }, title), h("p", {}, body), dots,
      h("div", { class: "tour-actions" }, h("button", { class: "btn ghost", id: "tour-skip", onclick: close }, "Skip"),
        i > 0 ? h("button", { class: "btn ghost", id: "tour-back", onclick: () => openTour(i - 1) }, "Back") : null,
        h("button", { class: "btn", id: "tour-next", onclick: () => openTour(i + 1) }, i === TOUR.length - 1 ? "Done" : "Next")))));
  const nb = document.getElementById("tour-next"); if (nb && nb.focus) nb.focus();
}

async function switchDataset(e) {
  try {
    await api("admin/dataset/activate", null, { method: "POST", body: { dataset_id: Number(e.target.value) } });
    resetView(); state.meta = await api("meta"); state.flash = null;
  } catch (err) { state.flash = err.message; }
  await showTab(state.tab);
}

const NAV = [
  ["Explore", [["overview", "Overview", "Where students stand today"], ["cohorts", "Cohorts", "Compare groups and drill down"], ["factors", "Factors", "Which answers go with elevated risk"]]],
  ["Models", [["clusters", "Clusters", "Groups of students with similar habits"], ["classification", "Classification", "How well habits predict risk"], ["rules", "Association rules", "Combinations of answers linked to risk"]]],
  ["Trust", [["privacy", "Privacy", "What is hidden, and why"]]],
  ["Under the hood", [["data", "Data & schema", "How the warehouse is built and loaded"], ["lab", "Analysis lab", "Correlation, chi-square and regression"], ["workings", "How it works", "Watch the algorithms run on this data"]]],
  ["Share", [["report", "Report", "A summary you can print or save as PDF"]]],
  ["Manage", [["settings", "Settings", "Your account"], ["admin", "Admin", "Datasets, upload and audit"]]],
];

function renderShell() {
  const m = state.meta, admin = state.user.role === "admin";
  const prov = m.provenance === "synthetic"
    ? h("span", { class: "prov synthetic", id: "prov" }, "Synthetic Development Dataset \u2014 illustrative only")
    : h("span", { class: "prov real", id: "prov" }, "Real Anonymous Survey Data \u2014 " + m.round_label);
  const sw = admin && m.datasets && m.datasets.length > 1
    ? h("label", { class: "switch" }, "Dataset", h("select", { id: "dataset-switch", onchange: switchDataset },
        m.datasets.map((d) => h("option", { value: d.dataset_id, selected: d.active }, (d.provenance === "real" ? "Real" : "Synthetic") + " \u00B7 " + d.round_label + " (" + d.rows + ")")))) : null;
  const items = NAV.map(([g, list]) => [g, list.filter(([k]) => k !== "admin" || admin)]).filter(([, list]) => list.length);
  const cur = items.flatMap(([, l]) => l).find(([k]) => k === state.tab) || items[0][1][0];
  const flash = h("div", { id: "flash" },
    state.user.must_change_password ? h("div", { class: "banner warn", id: "demo-banner" }, Icon("lock", 18), h("span", {}, "You are signed in with a published demo password."),
      h("button", { class: "btn ghost", id: "demo-change", onclick: () => showTab("settings") }, "Change password")) : null,
    state.flash ? Banner(state.flash) : null);
  const initial = (state.user.name || "?").trim()[0].toUpperCase();
  clear(root).appendChild(h("div", { class: "shell" },
    h("aside", { class: "side" },
      h("div", { class: "brand" }, h("span", { class: "mark", "aria-hidden": "true" }, sv("svg", { viewBox: "0 0 24 24", width: 26, height: 26 },
          sv("rect", { x: 3, y: 12, width: 4, height: 8, rx: 1.5, fill: "#2FB3A0" }), sv("rect", { x: 10, y: 6, width: 4, height: 14, rx: 1.5, fill: "#2FB3A0" }), sv("rect", { x: 17, y: 3, width: 4, height: 17, rx: 1.5, fill: "#7FD6C8" }))),
        h("div", {}, h("div", { class: "brand-name" }, "Meridian"), h("div", { class: "brand-sub" }, "Student well-being analytics"))),
      h("nav", { "aria-label": "Sections" }, items.map(([g, list]) => h("div", { class: "navgroup" }, h("div", { class: "navhead" }, g),
        list.map(([k, label]) => h("button", { class: "tab" + (state.tab === k ? " on" : ""), id: "tab-" + k, "aria-current": state.tab === k ? "page" : null, onclick: () => showTab(k) },
          Icon(k, 20), h("span", {}, label)))))),
      h("div", { class: "sidefoot" }, h("span", { class: "avatar" }, initial),
        h("div", { class: "who" }, h("div", { class: "who-name" }, state.user.name), h("div", { class: "who-role" }, state.user.role.replace("_", " ").toLowerCase() === String(state.user.name).toLowerCase() ? "Signed in" : state.user.role.replace("_", " "))),
        h("button", { class: "iconbtn", id: "logout", title: "Sign out", "aria-label": "Sign out", onclick: () => logout() }, Icon("out", 18)))),
    h("div", { class: "stage" },
      h("header", { class: "top" }, h("div", { class: "titles" }, h("h1", {}, cur[1]), h("p", {}, cur[2])), prov, sw,
        h("div", { class: "seg", role: "group", "aria-label": "Reading level" },
          [["plain", "Plain"], ["tech", "Technical"]].map(([k, t]) => h("button", { id: "mode-" + k, class: "segbtn" + (state.mode === k ? " on" : ""), "aria-pressed": state.mode === k ? "true" : "false", onclick: () => setMode(k) }, t))),
        h("button", { class: "iconbtn help", id: "tour-open", title: "Take a quick tour", "aria-label": "Take a quick tour", onclick: () => openTour(0) }, Icon("info", 20))),
      flash,
      h("main", { id: "content" }))));
}

function renderLogin(err) {
  const email = h("input", { id: "email", type: "email", autocomplete: "username", required: true });
  const pw = h("input", { id: "password", type: "password", autocomplete: "current-password", required: true });
  const msg = h("div", { id: "login-error", role: "alert", class: "error" }, err || "");
  const demoBox = h("div", { id: "demo-box" });
  const form = h("form", { class: "card login", id: "login-form" }, h("h1", {}, "Meridian"), h("p", { class: "muted" }, "Student well-being analytics that never identify a student."),
    demoBox, h("label", {}, "Email", email), h("label", {}, "Password", pw), msg, h("button", { class: "btn", type: "submit" }, "Sign in"));
  const enter = (r) => { state.token = r.token; state.user = r.user; sessionStorage.setItem("m_token", r.token); return boot(); };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await enter(await api("auth/login", null, { method: "POST", body: { email: email.value, password: pw.value } })); }
    catch (ex) { msg.textContent = ex.message; }
  });
  clear(root).appendChild(h("div", { class: "center" }, form));
  api("auth/config", null).then((c) => {
    if (!c || !c.demo) return;
    const btn = h("button", { class: "btn", type: "button", id: "demo-start" }, "Try the demo");
    btn.addEventListener("click", async () => {
      btn.disabled = true; btn.textContent = "Opening the demo...";
      try { await enter(await api("auth/demo", null, { method: "POST", body: {} })); }
      catch (ex) { msg.textContent = ex.message; btn.disabled = false; btn.textContent = "Try the demo"; }
    });
    demoBox.appendChild(btn);
    demoBox.appendChild(h("p", { class: "muted", id: "demo-note" }, "No sign-in needed. Read-only, with synthetic data (5,000+ responses). The first load can take up to a minute."));
    demoBox.appendChild(h("p", { class: "muted", id: "demo-or" }, "Or sign in with your account:"));
  }).catch(() => {});
}

async function boot() {
  try {
    state.meta = await api("meta");
    state.user = state.meta.user;
    await showTab(state.tab);
    if (!pref.get("m_tour", "")) openTour(0);
  } catch (e) { sessionStorage.removeItem("m_token"); state.token = null; renderLogin(e.message); }
}

function render() { state.token ? boot() : renderLogin(); }
render();
