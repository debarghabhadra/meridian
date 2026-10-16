"use strict";
/* "How it works" panels for the syllabus topics: each one runs on the active dataset and shows the method step by step.
   Loaded after deep.js and before app.js; helpers (h, sv, api, Note, ...) are looked up when a panel is opened. */

const sub = (t) => h("h3", { style: "font-size:14px;margin:16px 0 6px" }, t);
const kv = (rows) => h("table", { class: "kv" }, h("tbody", {}, rows.filter(Boolean).map(([a, b]) => h("tr", {}, h("th", {}, a), h("td", {}, b)))));
const tbl = (head, rows) => h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, head.map((x) => h("th", {}, x)))),
  h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c)))))));
/* Formula typography: ov("x") = x with a bar, it("a") = italic variable, sb("x","i") = x with subscript i. Result is a span.fx */
const ov = (t) => h("span", { class: "ov" }, t);
const it = (t) => h("i", {}, t);
const sb = (t, i) => h("span", {}, it(t), h("sub", {}, i));
const fx = (...p) => h("span", { class: "fx" }, p);
const fmt = (v, n) => (v == null ? "–" : Number(v).toFixed(n == null ? 2 : n));

/* Horizontal box plots on a 0-100 scale. rows: [{label, whisker_lo, q1, median, q3, whisker_hi, mean}] */
function BoxPlot(rows, { label = "Box plots", lo = 0, hi = 100, width = 620, rowH = 34 } = {}) {
  const l = 120, r = 20, t = 14, iw = width - l - r, height = t + rows.length * rowH + 30, X = (v) => l + ((v - lo) / (hi - lo)) * iw;
  const svg = frame(width, height, label);
  for (let v = lo; v <= hi; v += (hi - lo) / 5) { svg.appendChild(sv("line", { x1: X(v), x2: X(v), y1: t - 4, y2: t + rows.length * rowH, class: "grid" })); axisText(svg, X(v), t + rows.length * rowH + 16, Math.round(v)); }
  rows.forEach((b, i) => {
    const y = t + i * rowH + rowH / 2, d = "animation-delay:" + i * 80 + "ms";
    const tip = b.label + ": median " + b.median + ", middle half " + b.q1 + "–" + b.q3 + ", whiskers " + b.whisker_lo + "–" + b.whisker_hi + ", mean " + b.mean;
    const g = sv("g", { class: "hg" }, sv("rect", { x: 0, y: y - rowH / 2, width, height: rowH, class: "hit" }, sv("title", {}, tip)));
    g.appendChild(sv("text", { x: l - 10, y: y + 4, "text-anchor": "end", class: "axis" }, trunc(b.label, 18)));
    g.appendChild(sv("line", { x1: X(b.whisker_lo), x2: X(b.whisker_hi), y1: y, y2: y, stroke: "#8FA0B3", "stroke-width": 1.5, class: "a-fade", style: d }));
    [b.whisker_lo, b.whisker_hi].forEach((v) => g.appendChild(sv("line", { x1: X(v), x2: X(v), y1: y - 7, y2: y + 7, stroke: "#8FA0B3", "stroke-width": 1.5, class: "a-fade", style: d })));
    g.appendChild(sv("rect", { x: X(b.q1), y: y - 11, width: Math.max(2, X(b.q3) - X(b.q1)), height: 22, rx: 4, fill: "#CFE7E1", stroke: "#1F9D8B", "stroke-width": 1.2, class: "a-fade", style: d }));
    g.appendChild(sv("line", { x1: X(b.median), x2: X(b.median), y1: y - 11, y2: y + 11, stroke: "#14594F", "stroke-width": 2.4, class: "a-fade", style: d }));
    g.appendChild(sv("circle", { cx: X(b.mean), cy: y, r: 3.5, fill: "#B5675A", class: "a-pop", style: d }));
    svg.appendChild(g);
  });
  return svg;
}

/* Three-tier data warehouse architecture, drawn for Meridian. Layers are 84 tall with a 30 gap; arrows sit only in the gaps. */
function ArchDiagram() {
  const W = 760, H = 452, svg = frame(W, H, "Data warehouse architecture of Meridian");
  const layer = (y, title, tier, fill) => { svg.appendChild(sv("rect", { x: 10, y, width: W - 20, height: 84, rx: 12, fill, class: "a-fade" }));
    svg.appendChild(sv("text", { x: 26, y: y + 21, class: "axis", style: "font-size:11.5px;font-weight:700;fill:#14233B" }, title));
    svg.appendChild(sv("text", { x: W - 26, y: y + 21, "text-anchor": "end", class: "axis", style: "font-size:11px" }, tier));
    return y + 32; };
  const box = (x, y, w, t1, t2) => { svg.appendChild(sv("rect", { x, y, width: w, height: 42, rx: 8, fill: "#fff", stroke: "#B7C0CA", class: "a-fade" }));
    svg.appendChild(sv("text", { x: x + w / 2, y: y + 18, "text-anchor": "middle", class: "axis", style: "font-size:12px;font-weight:600;fill:#14233B" }, t1));
    svg.appendChild(sv("text", { x: x + w / 2, y: y + 33, "text-anchor": "middle", class: "axis", style: "font-size:10.5px" }, t2)); };
  // arrow pointing up from the top edge of a lower layer (yLow) to the bottom edge of the layer above (yHigh)
  const arrow = (x, yLow, yHigh) => svg.appendChild(sv("path", { d: "M" + x + " " + (yLow - 3) + "V" + (yHigh + 3) + "m-5 7l5 -7l5 7", fill: "none", stroke: "#1F9D8B", "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round", class: "a-fade" }));
  const cols = [[40, 210], [275, 210], [510, 210]];
  let y = layer(8, "Front-end tools", "top tier", "#EEF7F5");
  box(40, y, 210, "Dashboard pages", "overview, cohorts, models"); box(275, y, 210, "Report", "print / PDF"); box(510, y, 210, "Under the hood", "schema, lab, how it works");
  y = layer(122, "OLAP server and mining engine", "middle tier", "#EEF2F8");
  box(40, y, 210, "OLAP queries", "group-by over the cube"); box(275, y, 210, "Mining", "rules, trees, clusters, models"); box(510, y, 210, "Privacy layer", "k = 5, rounding, logs");
  y = layer(236, "Data warehouse", "bottom tier", "#F4F1F8");
  box(40, y, 330, "Star schema (SQLite)", "fact_response + 5 dimensions"); box(390, y, 330, "Metadata", "dim_band decoder, load log, datasets");
  y = layer(350, "Sources and ETL", "back end", "#F7F7F5");
  box(40, y, 210, "Google Form export", "CSV, real survey round"); box(275, y, 210, "Synthetic generator", "development data"); box(510, y, 210, "ETL", "validate, clean, derive, load");
  cols.forEach(([x, w]) => { const cx = x + w / 2; arrow(cx, 122, 92); });
  [145, 380, 615].forEach((x) => arrow(x, 236, 206));
  arrow(380, 350, 320);
  return svg;
}

/* Lattice of cuboids over the four quasi-identifiers, from the privacy coverage table. */
function LatticeChart(cov) {
  const keys = ["program", "year", "residence", "gender"], short = { program: "Program", year: "Year", residence: "Residence", gender: "Gender" };
  const byKey = Object.fromEntries(cov.map((c) => [c.dimensions.slice().sort().join("+"), c]));
  const levels = [[[]], keys.map((k) => [k]), [], [], [keys]];
  for (let i = 0; i < 4; i++) for (let j = i + 1; j < 4; j++) levels[2].push([keys[i], keys[j]]);
  for (let i = 0; i < 4; i++) levels[3].push(keys.filter((_, j) => j !== i));
  const W = 780, rowH = 88, H = 5 * rowH + 10, svg = frame(W, H, "Data cube lattice of cuboids over program, year, residence and gender");
  const pos = {};
  levels.forEach((lv, li) => lv.forEach((dims, i) => { pos[dims.slice().sort().join("+")] = [((i + 0.5) / lv.length) * W, 20 + li * rowH]; }));
  levels.forEach((lv) => lv.forEach((dims) => { const k = dims.slice().sort().join("+");
    keys.filter((x) => !dims.includes(x)).forEach((x) => { const up = dims.concat([x]).sort().join("+"); if (!pos[up]) return;
      svg.appendChild(sv("line", { x1: pos[k][0], y1: pos[k][1] + 24, x2: pos[up][0], y2: pos[up][1] - 2, class: "lat-edge a-fade" })); }); }));
  levels.forEach((lv, li) => lv.forEach((dims, i) => {
    const k = dims.slice().sort().join("+"), [x, y] = pos[k], c = byKey[k], wbox = li === 2 ? 118 : li === 4 ? 230 : 160;
    const name = dims.length ? dims.map((d) => short[d]).join(" × ") : "All students (apex)";
    const hidden = c ? Math.round(100 * c.suppressed_cells / Math.max(1, c.cells)) : 0;
    const info = c ? c.cells + " cells · " + c.suppressed_cells + " hidden" : "1 cell";
    const g = sv("g", { class: "hg lat-node" }, sv("rect", { x: x - wbox / 2, y, width: wbox, height: 26 + 14, rx: 8, fill: hidden > 50 ? "#F8E9E6" : hidden > 10 ? "#FBF3E0" : "#EEF7F5", stroke: "#B7C0CA", class: "a-pop", style: "animation-delay:" + li * 120 + "ms" },
      sv("title", {}, name + ": " + info + (c ? ", " + c.respondents_reportable_pct + "% of students in reportable cells" : "") + ". " + (dims.length === 4 ? "Base cuboid (most detailed)." : dims.length === 0 ? "Apex cuboid (grand total)." : ""))));
    g.appendChild(sv("text", { x, y: y + 16, "text-anchor": "middle", class: "axis", style: "font-size:" + (li === 2 ? 10 : 11) + "px;font-weight:600;fill:#14233B", "pointer-events": "none" }, trunc(name, li === 2 ? 20 : li === 4 ? 40 : 28)));
    g.appendChild(sv("text", { x, y: y + 31, "text-anchor": "middle", class: "axis", style: "font-size:10px", "pointer-events": "none" }, info));
    svg.appendChild(g);
  }));
  return svg;
}

const HIW = {
  // ---------------------------------------------------------------- preprocessing
  async prep(stage, d, steps) {
    const card = h("div", { class: "card", id: "wkc-prep" }, h("p", { class: "muted" }, "Preparing…"));
    stage.appendChild(card);
    const s = await api("schema");
    clear(card);
    const w = s.stats.who5;
    card.appendChild(h("h3", {}, "Preprocessing: from raw answers to mining-ready data"));
    card.appendChild(steps(["Data cleaning: answers are matched to the allowed labels ignoring case and spaces; duplicate respondent codes and rows without consent are dropped.",
      "Data integration: columns are matched by their question code, not their wording (the entity-identification problem across survey rounds); spelling variants of the same program are merged; redundant questions are checked with correlation (Analysis lab).",
      "Missing values: a row missing over 30% of answers, or any WHO-5 item, is dropped; a question over 20% blank rejects the file; the few remaining gaps get the question's most common answer (mode imputation).",
      "Discretisation: every answer is a band (“6 to 7 hours”) stored as an ordered code; the WHO-5 index is cut at 50 into two classes. Banding also bounds noise: an extreme answer falls in the top band rather than becoming an outlier.",
      "Transformation: scores are normalised where a method needs it (below); concept hierarchies (program → faculty, year → stage) generalise data when groups are too small."]));
    const types = {};
    s.dictionary.forEach((r) => { (types[r.attr_type] = types[r.attr_type] || []).push(r.code); });
    s.derived.forEach((r) => { (types[r.attr_type] = types[r.attr_type] || []).push(r.name); });
    card.appendChild(sub("Attribute types (data objects)"));
    card.appendChild(tbl(["Type", "What it means", "Our attributes"], Object.entries(types).map(([t, list]) => [h("b", {}, t),
      t.startsWith("nominal") ? "categories with no order (only = / ≠ make sense)" : t.startsWith("binary") ? "two states; asymmetric when only the 1s carry meaning" : t.startsWith("ordinal") ? "ordered categories; differences between steps are not equal" : "numbers where differences are meaningful",
      list.join(", ")])));
    const ex = [3, 2, 4, 1, 2], raw = ex.reduce((a, b) => a + b, 0), v = raw * 4, j = Math.ceil(Math.log10(100 + 1));
    card.appendChild(h("div", { class: "grid two" },
      h("div", {}, sub("Worked example: one invented student's WHO-5"),
        kv([["W1 … W5", ex.join(", ") + " (each 0–5)"], ["Raw score", h("b", {}, raw + " of 25")], ["Index = raw × 4", h("b", {}, v + " of 100")], ["Class (index < 50?)", h("b", {}, v < 50 ? "elevated (1)" : "not elevated (0)")]])),
      h("div", {}, sub("Normalising that index (" + v + ")"),
        kv([["Min-max to [0, 1]", "(" + v + " − 0) ÷ (100 − 0) = " + (v / 100).toFixed(2)],
          ["z-score", "(" + v + " − " + w.mean + ") ÷ " + w.sd + " = " + ((v - w.mean) / w.sd).toFixed(2)],
          ["Decimal scaling", v + " ÷ 10^" + j + " = " + (v / Math.pow(10, j)).toFixed(3) + "  (j = " + j + ", so the largest value 100 becomes < 1)"]]),
        Note("Gower distance scales each question by its full answer range (number of states − 1); k-NN uses z-scores; mean " + w.mean + " and SD " + w.sd + " are this dataset's."))));
    card.appendChild(sub("Sampling used in the project"));
    card.appendChild(kv([["Stratified sampling", "cross-validation folds keep the same share of elevated students in every fold"],
      ["Simple random sampling without replacement", "students are shuffled and dealt into the 5 folds, so each student is tested exactly once"]]));
    card.appendChild(sub("This dataset's load"));
    card.appendChild(kv(s.steps.map((x) => [x.step, x.rows != null ? x.rows + " rows" : (x.note || "—")])));
    card.appendChild(Note(s.warnings.length ? "Warnings: " + s.warnings.join("; ") + "." : "This load produced no warnings."));
  },

  // ---------------------------------------------------------------- descriptive statistics
  async stats(stage, d, steps) {
    const s = d.stats, w = s.who5, st = s.strain;
    const card = h("div", { class: "card", id: "wkc-stats" }, h("h3", {}, "Describing the data: central tendency, dispersion, outliers"));
    stage.appendChild(card);
    card.appendChild(steps(["Central tendency: the mean (sum ÷ n), the median (middle value when sorted) and the mode (most common value).",
      "Dispersion: quartiles Q1 and Q3 split the sorted data into quarters; the IQR = Q3 − Q1 is the spread of the middle half; variance and standard deviation measure spread around the mean.",
      "Five-number summary and box plot: minimum, Q1, median, Q3, maximum. Whiskers stop at the last value inside the fences Q1 − 1.5·IQR and Q3 + 1.5·IQR; anything beyond is an outlier."]));
    const row = (label, x) => [label, x.mean, x.median, x.mode, x.q1 + " – " + x.q3, x.iqr, x.sd, x.min == null ? "hidden" : x.min, x.max == null ? "hidden" : x.max];
    card.appendChild(tbl(["Measure", "Mean", "Median", "Mode", "Q1 – Q3", "IQR", "SD", "Min", "Max"], [row("WHO-5 index (0–100)", w), row("Digital strain (4–20)", st)]));
    card.appendChild(Note("Min and max are shown only when at least " + (state.meta ? state.meta.k : 5) + " students share that value, so an extreme value never points at one person."));
    card.appendChild(sub("Worked through for the WHO-5 index"));
    card.appendChild(kv([["Mean vs median", w.mean + " vs " + w.median + " → distribution is " + w.skew],
      ["Variance, SD", "s² = Σ(x − x̄)² ÷ (n − 1) = " + w.var + ";  s = " + w.sd],
      ["IQR", w.q3 + " − " + w.q1 + " = " + w.iqr],
      ["Outlier fences", w.q1 + " − 1.5×" + w.iqr + " = " + w.fence_lo + "   and   " + w.q3 + " + 1.5×" + w.iqr + " = " + w.fence_hi],
      ["Outliers found", w.outliers ? "about " + w.outliers + " students" : "none (the 0–100 scale lies inside the fences)"]]));
    if (s.by_year.length) {
      card.appendChild(sub("Box plots: WHO-5 index by year of study"));
      card.appendChild(h("div", { class: "chartbox" }, BoxPlot(s.by_year.map((b) => ({ ...b, label: b.label })), { label: "Box plots of the WHO-5 index by year of study" })));
      card.appendChild(Note("Box = middle half of students (Q1 to Q3); dark line = median; red dot = mean; whiskers reach the last value inside the outlier fences. Overlapping boxes mean the years are similar."));
    }
    card.appendChild(sub("Typical answer to each question (ordinal data: median and mode, not mean)"));
    card.appendChild(tbl(["Question", "Domain", "Median band", "Mode band", "Middle half (Q1 – Q3)"], s.answers.map((a) => [a.question, a.domain, a.median, a.mode, a.q1 === a.q3 ? a.q1 : a.q1 + " – " + a.q3])));
  },

  // ---------------------------------------------------------------- warehouse
  async warehouse(stage) {
    const card = h("div", { class: "card", id: "wkc-warehouse" }, h("p", { class: "muted" }, "Preparing…"));
    stage.appendChild(card);
    const pr = await api("privacy");
    clear(card);
    card.appendChild(h("h3", {}, "The data warehouse: architecture, cube and OLAP"));
    card.appendChild(sub("Three-tier architecture"));
    card.appendChild(h("div", { class: "chartbox" }, ArchDiagram()));
    card.appendChild(Note("Bottom tier: the warehouse database (star schema plus metadata). Middle tier: the OLAP server that answers group-by queries and runs the mining, with the privacy layer in front. Top tier: the tools people use. Data enters only through ETL."));
    card.appendChild(sub("The data cube as a lattice of cuboids"));
    card.appendChild(h("div", { class: "chartbox" }, LatticeChart(pr.coverage)));
    card.appendChild(Note("With 4 dimensions there are 2⁴ = 16 cuboids, from the apex (one grand total) to the base cuboid (program × year × residence × gender). Each box counts its cells and how many are hidden because fewer than k students fall in them. Going up a level is roll-up, going down is drill-down. Colour: teal = almost all reportable, sand = some hidden, red = mostly hidden."));
    card.appendChild(sub("Schemas: star, snowflake, fact constellation"));
    card.appendChild(kv([["Star (used)", "one fact table, each dimension one table with its hierarchy inside (dim_program holds program and faculty). Fewest joins, fastest queries."],
      ["Snowflake", "dimensions normalised into sub-tables (dim_program → dim_faculty). Less repetition, more joins. Use the Star / Snowflake switch on the Data & schema page to compare."],
      ["Fact constellation", "several fact tables sharing dimensions, e.g. a second fact table of counselling-service visits keyed by program and year. Meridian has one subject, so one fact table is enough."]]));
    card.appendChild(h("div", {}, h("button", { class: "btn ghost", id: "goto-schema", onclick: () => showTab("data") }, "Open the schema and the OLAP playground")));
    card.appendChild(sub("OLTP vs OLAP"));
    card.appendChild(tbl(["", "OLTP (e.g. the Google Form)", "OLAP (Meridian)"], [
      ["Purpose", "record each response as it arrives", "analyse many responses together"],
      ["Typical operation", "insert one row", "group-by, roll-up, drill-down over thousands"],
      ["Data", "current, detailed, normalised", "historical rounds, summarised, star schema"],
      ["Users", "students filling the form", "support staff and analysts"],
      ["Design priority", "fast, safe writes", "fast reads and aggregation; privacy on output"]]));
  },

  // ---------------------------------------------------------------- rule quality
  async quality(stage, d, steps) {
    const card = h("div", { class: "card", id: "wkc-quality" }, h("p", { class: "muted" }, "Preparing…"));
    stage.appendChild(card);
    const r = await api("rules");
    clear(card);
    if (r.insufficient || !r.rules.length) return card.appendChild(Banner(r.message || "No rules at the current thresholds."));
    const top = r.rules[0], q = top.quality, base = top.confidence / top.lift;
    card.appendChild(h("h3", {}, "Measuring rule quality: from support and confidence to correlation"));
    card.appendChild(steps(["Support and confidence alone can mislead: a rule can have high confidence just because its outcome is common.",
      "Lift and chi-square compare the rule with independence (lift 1 = no link). Both depend on how many students have neither A nor B (the “null transactions”).",
      "Cosine does not depend on those null transactions, so it gives a second opinion when most students have neither A nor B."]));
    card.appendChild(sub("Worked on the top rule"));
    card.appendChild(h("p", {}, h("b", {}, "IF "), top.antecedent.join(" AND "), h("b", {}, " THEN "), "low well-being"));
    card.appendChild(tbl(["Measure", "Formula", "Value", "Reading"], [
      ["Support", "P(A ∧ B)", (top.support * 100).toFixed(1) + "%", "how common the whole pattern is"],
      ["Confidence", "P(B | A)", Math.round(top.confidence * 100) + "%", "of students with A, the share with B"],
      ["Lift", "P(B | A) ÷ P(B)", f2(top.lift), top.lift > 1 ? "positive link (B is " + f2(top.lift) + "× as common given A)" : "no positive link"],
      ["χ² (2×2)", "Σ (O − E)² ÷ E", f1(q.chi2), q.chi2 > 3.84 ? "A and B are not independent at the 5% level (critical value 3.84, 1 df)" : "independence cannot be rejected at 5%"],
      ["Cosine", "P(A ∧ B) ÷ √(P(A) · P(B))", f3n(q.cosine), q.cosine > 0.5 ? "a strong link" : "a moderate or weak link"]]));
    card.appendChild(Note("Reading them together: lift " + f2(top.lift) + " and χ² " + f1(q.chi2) + " say the pattern goes with low well-being more than independence would give. Cosine " + q.cosine +
      " is lower because the pattern (A) is much rarer than the outcome (B, " + Math.round(base * 100) + "% of students): the rule is useful for spotting a small, specific group, not a general law."));
  },

  // ---------------------------------------------------------------- correlation analysis
  async correlation(stage, d, steps) {
    const card = h("div", { class: "card", id: "wkc-correlation" }, h("h3", {}, "Correlation analysis: chi-square test and Pearson's coefficient"));
    stage.appendChild(card);
    card.appendChild(steps(["Nominal or banded attribute vs a class: chi-square test of independence. Expected count E = row total × column total ÷ N; χ² = Σ (O − E)² ÷ E with (rows − 1)(columns − 1) degrees of freedom.",
      "Two numeric attributes: Pearson's product-moment coefficient r = Σ(x − x̄)(y − ȳ) ÷ ((n − 1)·sₓ·sᵧ), from −1 to +1.",
      "Decision at the 5% significance level: if p < 0.05 (χ² above the critical value for its degrees of freedom), the two attributes are not independent."]));
    const c = d.chi_example;
    if (c) {
      card.appendChild(sub("Worked chi-square: " + c.question + " × low well-being"));
      card.appendChild(tbl(["Answer", "Observed elevated (≈)", "Expected elevated", "Observed not (≈)", "Expected not", "(O − E)² ÷ E"],
        c.rows.map((r) => [r.band, r.obs_e, r.exp_e, r.obs_n, r.exp_n, fmt(r.part, 2)])));
      card.appendChild(Note("χ² = " + f1(c.chi2) + " with " + c.df + " degrees of freedom, p " + (c.p < 0.001 ? "< 0.001" : "= " + fmtP(c.p)) + (c.p < 0.05 ? " — below 0.05, so the answer and well-being are not independent." : " — not below 0.05, so independence cannot be rejected.") +
        " Observed counts are rounded to 5; the test uses the exact counts on the server."));
    }
    const p = d.corr_pair;
    card.appendChild(sub("Pearson's r: " + p.a + " and " + p.b));
    card.appendChild(kv([["Pearson r (band codes treated as numbers)", p.pearson],
      ["Reading", Math.abs(p.pearson) > 0.3 ? "a moderate " + (p.pearson < 0 ? "negative" : "positive") + " link: students who use the phone after midnight on more nights tend to sleep less" : "a weak link"]]));
    card.appendChild(Note("r near −1 or +1 means a strong straight-line relationship; near 0, none. A strong r between two questions means they are redundant (data integration). The full matrix is on the Analysis lab page, and the chi-square test drives the “linked” marks on Factors."));
  },

  // ---------------------------------------------------------------- clustering
  async cluster(stage, d, steps) {
    const card = h("div", { class: "card", id: "wkc-cluster" }, h("p", { class: "muted" }, "Preparing…"));
    stage.appendChild(card);
    const cl = await api("clusters");
    clear(card);
    if (cl.insufficient) return card.appendChild(Banner(cl.message));
    const g = d.gower, cost = d.kmedoids.cost, km = cl.kmeans, db = d.dbscan;
    card.appendChild(h("h3", {}, "Clustering: dissimilarity, k-medoids (PAM), k-means and DBSCAN"));
    card.appendChild(steps(["Dissimilarity for our data: answers are ordinal, so each is scaled by its range (Han's rule for ordinal attributes) and the Gower distance averages them: 0 = identical, 1 = opposite on every question.",
      "PAM (k-medoids). BUILD: pick the most central student, then keep adding the student that lowers the total distance most until there are k medoids. SWAP: try exchanging every medoid with every other student and make the single best exchange; repeat until no exchange helps.",
      "Choosing k: run k = 2 … 8 and record the absolute-error criterion E (sum of every student's distance to their medoid). E always falls as k grows; keep the k at the elbow, where the fall levels off.",
      "Compared with k-means (centres are averages) and DBSCAN (density), to judge which fits banded survey answers."]));
    card.appendChild(sub("Worked Gower distance: two invented students, six questions"));
    card.appendChild(tbl(["Question", "Student A", "Student B", "Steps apart", "Range", "Part of distance"], g.rows.map((r) => [r.feature, r.a, r.b, r.diff, r.range, fmt(r.part, 2)])));
    card.appendChild(Note("Average of the last column = " + g.distance + ". The real run does this for all 20 questions and every pair of students."));
    const lo = Math.floor(Math.min(...cost) * 0.98), hi = Math.ceil(Math.max(...cost) * 1.01);
    card.appendChild(h("div", { class: "grid two" },
      h("div", {}, sub("PAM cost after BUILD and each SWAP (k = " + d.kmedoids.k + ")"), h("div", { class: "chartbox" }, LineChart({ label: "PAM total distance after build and each swap", width: 380, height: 230,
        xDomain: [0, Math.max(1, cost.length - 1)], yDomain: [lo, hi], xTicks: cost.map((_, i) => i), yTicks: [lo, Math.round((lo + hi) / 2), hi],
        xLabel: "step (0 = after BUILD)", yLabel: "total distance", series: [{ name: "PAM", markers: true, points: cost.map((v, i) => [i, v]) }] })),
        Note(cost.length <= 2 ? "BUILD already lands close to the best medoids, so only " + (cost.length - 1) + " swap was needed." : "Each swap lowers the total distance; PAM stops when no swap helps.")),
      h("div", {}, sub("Choosing k (absolute-error criterion E)"), (() => {
        const ks = Object.keys(cl.k_costs || {}).map(Number).sort((x, y) => x - y), ev = ks.map((k) => cl.k_costs[k]);
        const elo = Math.floor(Math.min(...ev) * 0.97), ehi = Math.ceil(Math.max(...ev) * 1.02);
        return h("div", { class: "chartbox" }, LineChart({ label: "Absolute-error criterion E for each number of groups", width: 380, height: 230, xDomain: [ks[0], ks[ks.length - 1]], yDomain: [elo, ehi],
          xTicks: ks, yTicks: [elo, Math.round((elo + ehi) / 2), ehi], xLabel: "number of groups (k)", yLabel: "E", highlight: { x: cl.elbow_k, y: cl.k_costs[cl.elbow_k] },
          series: [{ name: "E", markers: true, points: ks.map((k) => [k, cl.k_costs[k]]), color: "#1F3A5F" }] }));
      })(),
        Note("Ringed = the elbow (k = " + cl.elbow_k + "): after it, each extra group lowers E only a little."))));
    card.appendChild(sub("k-medoids vs k-means (k = " + km.k + ", same answers scaled to 0–1)"));
    card.appendChild(tbl(["", "k-medoids (PAM)", "k-means"], [
      ["Centre of a group", "a real student's answers", "an average, e.g. " + km.example.question + " = " + km.example.centroid + " (between “" + km.example.between[0] + "” and “" + km.example.between[1] + "”)"],
      ["E on Gower distance (lower = tighter groups)", km.cost_kmedoids <= km.cost_kmeans ? h("b", {}, km.cost_kmedoids) : km.cost_kmedoids, km.cost_kmeans < km.cost_kmedoids ? h("b", {}, km.cost_kmeans) : km.cost_kmeans],
      ["Sensitive to outliers", "less (medoids are actual points)", "more (means are pulled by extremes)"],
      ["Assumes", "only a distance", "numeric data where averages make sense"]]));
    card.appendChild(Note("The two methods put " + km.agreement_pct + "% of students in matching groups. " +
      (km.cost_kmeans < km.cost_kmedoids ? "Here k-means gives slightly tighter groups, but its centres are not real answers; Meridian keeps k-medoids because each group can be described by an actual answer pattern." :
        "k-medoids gives groups at least as tight, and its centres are real answer patterns, which is why Meridian uses it.")));
    card.appendChild(sub("DBSCAN (density-based), minPts = " + db.min_pts));
    card.appendChild(h("div", { class: "grid two" },
      h("div", {}, h("div", { class: "chartbox" }, LineChart({ label: "Sorted k-distance curve for choosing eps", width: 380, height: 220, xDomain: [0, db.curve.length - 1],
        yDomain: [Math.floor(Math.min(...db.curve) * 100) / 100, Math.ceil(Math.max(...db.curve) * 100) / 100], xTicks: [], yTicks: [Math.floor(Math.min(...db.curve) * 100) / 100, Math.ceil(Math.max(...db.curve) * 100) / 100],
        xLabel: "students, sorted", yLabel: "distance to " + db.min_pts + "th neighbour", series: [{ name: "k-distance", points: db.curve.map((v, i) => [i, v]) }] })),
        Note("eps is normally read off the “knee” of this curve. A smooth curve with no knee means there are no dense regions separated by sparse ones.")),
      h("div", {}, tbl(["eps (percentile)", "Clusters", "Noise", "Largest cluster"], db.runs.map((r) => [r.eps + " (" + r.percentile + "th)", r.clusters, r.noise_pct + "%", r.largest_pct + "%"])),
        Note("Small eps marks most students as noise; larger eps merges almost everyone into one cluster. With banded answers, density does not separate groups, so DBSCAN is shown for comparison only."))));
  },

  // ---------------------------------------------------------------- classification
  async classify(stage, d, steps) {
    const card = h("div", { class: "card", id: "wkc-classify" }, h("p", { class: "muted" }, "Preparing…"));
    stage.appendChild(card);
    const c = await api("classification");
    clear(card);
    if (c.insufficient) return card.appendChild(Banner(c.message));
    const id3 = d.id3, nb = d.nb;
    card.appendChild(h("h3", {}, "Classification: ID3, Naive Bayes, rules, and how models are scored"));
    card.appendChild(steps(["Predictors are the 20 answers; the class is elevated / not elevated. The WHO-5 items are never predictors, because they define the class.",
      "ID3 (as taught): compute the information Info(D) of the class, then for every question the expected information after splitting on all its answers; the question with the largest gain becomes the node. Repeat in each branch.",
      "The live tree uses the same criterion (information gain), limited to depth 3. Because answers are ordered bands, each node splits them into two ranges (answer ≤ t or > t) instead of one branch per answer.",
      "Naive Bayes (discrete): P(class | answers) ∝ P(class) × Π P(answer | class), with +1 (Laplace) smoothing so an unseen answer never gives zero.",
      "Every model is scored on students it did not see (5-fold cross-validation), then read from the confusion matrix."]));
    card.appendChild(sub("ID3 at the root: information gain for each question"));
    card.appendChild(Note("Info(D) = −p log₂ p − (1 − p) log₂(1 − p) with p = " + id3.base_pct + "% elevated = " + id3.info_d + " bits. Info_A(D) = Σ |Dⱼ| ÷ |D| × Info(Dⱼ) over the answers of A. Gain(A) = Info(D) − Info_A(D)."));
    card.appendChild(tbl(["Question", "Domain", "Info_A(D)", "Gain(A)"], id3.rows.slice(0, 8).map((r, i) => [i === 0 ? h("b", {}, r.question + " ← root") : r.question, r.domain, fmt(r.info_a, 4), i === 0 ? h("b", {}, fmt(r.gain, 4)) : fmt(r.gain, 4)])));
    card.appendChild(Note("Showing the top 8 of " + id3.rows.length + ". ID3 splits " + id3.root + " into one branch per answer:"));
    card.appendChild(tbl(["Branch (" + id3.root + ")", "Students (≈)", "Elevated", "Entropy"], id3.branches.map((b) => b.suppressed ? [b.band, Suppressed(), "", ""] : [b.band, b.n, b.pct + "%", fmt(b.entropy, 3)])));
    const t = c.tree, ent = (p) => { const q = p / 100; return q <= 0 || q >= 1 ? 0 : -(q * Math.log2(q) + (1 - q) * Math.log2(1 - q)); };
    if (!t.leaf) {
      const L = t.left, R = t.right, nL = L.n || 0, nR = R.n || 0, ip = ent(t.pct), w = (nL * ent(L.pct) + nR * ent(R.pct)) / Math.max(1, nL + nR);
      card.appendChild(sub("The live tree's first split (two ranges): " + t.question));
      card.appendChild(tbl(["Group", "Students (≈)", "Elevated", "Info = −Σ p log₂ p"], [["All students", t.n, t.pct + "%", ip.toFixed(3)],
        [t.question + ": " + t.left_text, nL, L.pct + "%", ent(L.pct).toFixed(3)], [t.question + ": " + t.right_text, nR, R.pct + "%", ent(R.pct).toFixed(3)]]));
      card.appendChild(Note("Expected information after the split = " + w.toFixed(3) + "; gain = " + (ip - w).toFixed(3) + " bits (from rounded sizes and percentages). " + (t.question === id3.root ? "The same question ID3 picks with one branch per answer." : "With one branch per answer ID3 picks " + id3.root + "; with two ranges, " + t.question + " gains most.")));
    }
    card.appendChild(sub("Naive Bayes by hand: an invented student"));
    card.appendChild(Note("Answers: " + nb.answers.map((a) => a.question + " = " + a.band).join(", ") + ". Each P(answer | class) = (count + 1) ÷ (class size + number of answers)."));
    card.appendChild(tbl(["Class", "P(class)"].concat(nb.answers.map((a) => "P(" + a.question + " | class)"), ["Product", "Posterior"]),
      nb.classes.map((x) => [h("b", {}, x.class), x.prior].concat(x.likelihoods, [x.product, h("b", {}, Math.round(x.posterior * 100) + "%")]))));
    card.appendChild(Note("Posterior = product ÷ sum of products. Prediction: " + nb.prediction + ". The model on the Classification page does exactly this over all 20 answers."));
    card.appendChild(sub("Rule-based classification: IF-THEN rules read off the tree"));
    card.appendChild(tbl(["IF", "THEN", "Coverage", "Accuracy"], c.tree_rules.map((r) => [r.if.join(" AND "), r.then, r.coverage == null ? "small" : r.coverage + "%", r.accuracy + "%"])));
    card.appendChild(Note("Coverage = share of all students the rule applies to; accuracy = share of those it classifies correctly. Each leaf of the tree is one rule; the rules are mutually exclusive."));
    const W = 520, fold = (i, j) => sv("rect", { x: 70 + j * 88, y: 8 + i * 26, width: 84, height: 20, rx: 4, fill: i === j ? "#B5675A" : "#CFE7E1", class: "a-fade", style: "animation-delay:" + (i * 80) + "ms" }, sv("title", {}, "round " + (i + 1) + ": fold " + (j + 1) + (i === j ? " is tested" : " trains")));
    const cv = sv("svg", { viewBox: "0 0 " + W + " 140", class: "chart", role: "img", "aria-label": "Five-fold cross-validation diagram", style: "max-width:" + W + "px" }, sv("title", {}, "Five-fold cross-validation"));
    for (let i = 0; i < 5; i++) { cv.appendChild(sv("text", { x: 60, y: 22 + i * 26, "text-anchor": "end", class: "axis" }, "round " + (i + 1))); for (let j = 0; j < 5; j++) cv.appendChild(fold(i, j)); }
    armOnView(cv, "c:cv-diagram");
    const m = c.confusion, best = c.models.find((x) => x.name === c.active);
    card.appendChild(h("div", { class: "grid two" },
      h("div", {}, sub("5-fold cross-validation"), h("div", { class: "chartbox" }, cv), Note("Red = the fold being predicted, teal = the folds the model learns from. Every student is predicted once, by a model that never saw them.")),
      h("div", {}, sub("Scoring " + c.active + " (out-of-fold)"),
        kv([["Confusion matrix (≈)", "TP " + m.tp + " · FP " + m.fp + " · FN " + m.fn + " · TN " + m.tn],
          ["Precision = TP ÷ (TP + FP)", best.precision], ["Recall = TP ÷ (TP + FN)", best.recall], ["Accuracy = (TP + TN) ÷ all", best.accuracy],
          ["F1 = 2PR ÷ (P + R)", best.f1]]),
        Note("Counts are rounded to 5; the scores are computed on the exact predictions."))));
  },

  // ---------------------------------------------------------------- prediction
  async predict(stage, d, steps) {
    const r = d.regression;
    const card = h("div", { class: "card", id: "wkc-predict" }, h("h3", {}, "Prediction: simple linear regression and error measures"));
    stage.appendChild(card);
    card.appendChild(steps(["Prediction estimates a number rather than a class: here the WHO-5 index (y) from the digital strain score (x).",
      fx("Least squares picks the line ", it("y"), " = ", it("a"), " + ", it("b"), "·", it("x"), " that makes the squared errors smallest: ", it("b"), " = Σ(", it("x"), " − ", ov("x"), ")(", it("y"), " − ", ov("y"), ") ÷ Σ(", it("x"), " − ", ov("x"), ")²  and  ", it("a"), " = ", ov("y"), " − ", it("b"), "·", ov("x"), "."),
      "The errors are measured on students the line was not fitted on (5-fold cross-validation)."]));
    card.appendChild(kv([[fx(ov("x"), " (mean strain),  ", ov("y"), " (mean WHO-5)"), r.x_mean + ",  " + r.y_mean],
      [fx("Σ(", it("x"), " − ", ov("x"), ")(", it("y"), " − ", ov("y"), ")"), r.sxy], [fx("Σ(", it("x"), " − ", ov("x"), ")²"), r.sxx],
      [fx(it("b"), " = ", r.sxy, " ÷ ", r.sxx), h("b", {}, r.slope)], [fx(it("a"), " = ", r.y_mean, " − (", r.slope, ")(", r.x_mean, ")"), h("b", {}, r.intercept)],
      ["Fitted line", h("b", {}, "WHO-5 ≈ " + r.intercept + " " + (r.slope < 0 ? "− " : "+ ") + Math.abs(r.slope) + " × strain")],
      [fx("Pearson ", it("r")), r.r + "  (" + (Math.abs(r.r) >= 0.5 ? "strong" : Math.abs(r.r) >= 0.3 ? "moderate" : "weak") + " " + (r.r < 0 ? "negative" : "positive") + " straight-line relationship)"]]));
    const xs = r.points.map((p) => p.x), lo = Math.min(...xs), hi = Math.max(...xs);
    card.appendChild(h("div", { class: "chartbox" }, LineChart({ label: "Average WHO-5 index for each strain score, with the fitted line", width: 600, height: 280, xDomain: [lo, hi], yDomain: [0, 100],
      xTicks: xs.filter((x) => x % 2 === 0), yTicks: [0, 25, 50, 75, 100], xLabel: "digital strain score", yLabel: "WHO-5 index",
      series: [{ name: "average WHO-5 at this strain score", markers: true, points: r.points.map((p) => [p.x, p.mean_y]), color: "#1F3A5F" },
               { name: "fitted line", points: [[lo, r.intercept + r.slope * lo], [hi, r.intercept + r.slope * hi]], color: "#B5675A", dash: "6 4" }] })));
    card.appendChild(Note("Dots are group averages (never individual students), drawn only where at least " + (state.meta ? state.meta.k : 5) + " students share the score."));
    card.appendChild(sub("Error measures (5-fold cross-validated)"));
    card.appendChild(tbl(["Measure", "Formula", "Value", "Reading"], [
      ["MAE", fx("mean |", it("y"), " − ", it("ŷ"), "|"), r.model.mae, "a typical miss, in WHO-5 points"],
      ["MSE", fx("mean (", it("y"), " − ", it("ŷ"), ")²"), r.model.mse, "squares punish big misses more"],
      ["RMSE", "√MSE", r.model.rmse, "back in WHO-5 points; ≥ MAE"],
      ["MAPE", fx("mean |", it("y"), " − ", it("ŷ"), "| ÷ ", it("y"), " × 100%"), r.model.mape + "%", "relative miss; inflated by low scores"]]));
    card.appendChild(Note("Strain alone leaves large errors (a typical miss of about " + Math.round(r.model.mae) + " points on a 0–100 scale): well-being depends on much more than screen habits. MAPE skips the students with a score of 0 (about " + r.mape_excluded + "), because dividing by 0 is undefined."));
  },
  // ---------------------------------------------------------------- linear SVM and small neural network
  async svmnn(stage, d, steps) {
    const v = d.svmnn, S = v.svm, N = v.mlp, ts = S.toy, tn = N.toy, f3 = (a) => a.map((x) => fmt(x, 3)).join(", "), f4 = (a) => a.map((x) => fmt(x, 4)).join(", ");
    const card = h("div", { class: "card", id: "wkc-svmnn" }, h("h3", {}, "Linear SVM and classification by back-propagation"));
    stage.appendChild(card);
    card.appendChild(Note("Both models read the same " + S.features + " behaviour answers as the other classifiers (never the WHO-5 items), standardised to z-scores, z = (answer − average) ÷ SD. Their job is the same as every other model: put each student in the elevated or not-elevated class."));
    card.appendChild(sub("1. Linear support vector machine"));
    card.appendChild(steps([
      fx("The model is a weighted sum of the answers: score = ", sb("w", 1), "·", sb("z", 1), " + ", sb("w", 2), "·", sb("z", 2), " + … + ", it("b"), ". A positive score means “elevated side”, a negative one “not elevated side”."),
      "Training looks for the straight boundary (score = 0) with the widest empty street on both sides, the margin. Students sitting on the street edge are the support vectors; the rest do not influence the line.",
      fx("Width of the street = 2 ÷ ‖", it("w"), "‖. Because the groups overlap, some students must sit inside the street or on the wrong side: the penalty C = " + S.C + " sets how much that is allowed (small C = wide, forgiving street).")]));
    card.appendChild(sub("What the full model leans on (largest weights, standardised answers)"));
    card.appendChild(tbl(["Question", "Weight", "Pushes toward"], S.weights.map((x) => [x.question, fmt(x.weight, 3), x.weight > 0 ? "elevated" : "not elevated"])));
    card.appendChild(Note("Weights are small and close together because no single answer decides well-being; a weight is about the question across all students, never about one student."));
    card.appendChild(sub("Worked example with two questions"));
    card.appendChild(kv([["Questions used", ts.questions.join(" and ")],
      [fx(sb("w", 1), ", ", sb("w", 2), ", ", it("b")), f3(ts.w) + ", " + fmt(ts.b, 3)],
      ["An invented student (z-scores)", ts.z.join(" and ") + "  (above the group average on both)"],
      ["Score", fx(fmt(ts.w[0], 3), " × ", ts.z[0], " + ", fmt(ts.w[1], 3), " × ", ts.z[1], " + (", fmt(ts.b, 3), ") = ", h("b", {}, fmt(ts.score, 3)))],
      ["Side of the boundary (the predicted class)", h("b", {}, ts.side)],
      ["Street width (this toy)", fx("2 ÷ ‖", it("w"), "‖ = ", fmt(ts.margin_width, 2), " z-units")]]));
    card.appendChild(sub("2. Classification by back-propagation (a small neural network)"));
    card.appendChild(steps([
      fx("A multilayer feed-forward network: an input layer (one unit per answer), one hidden layer and an output unit. Each unit takes a weighted sum of its inputs plus a bias (net), then applies the sigmoid ", it("O"), " = 1 ÷ (1 + e", h("sup", {}, "−net"), ")."),
      "Here: " + N.inputs + " inputs → " + N.hidden + " hidden units → 1 output, which is " + N.parameters + " weights and biases to learn.",
      "Back-propagation: feed a student forward, compare the output with the true class, and propagate the error backwards: Err = O(1 − O)(T − O) at the output, Err = O(1 − O) Σ Err·w for a hidden unit.",
      "Update every weight w += l · Err · O (l = learning rate, here " + N.learning_rate + ") and every bias θ += l · Err. One pass over all students is an epoch; this network runs " + N.epochs + " epochs."]));
    const ec = N.error_curve, ys = ec.map((p) => p[1]), ylo = Math.max(0, Math.floor(Math.min(...ys) / 5) * 5 - 5), yhi = Math.min(100, Math.ceil(Math.max(...ys) / 5) * 5 + 5);
    card.appendChild(h("div", { class: "chartbox" }, LineChart({ label: "Training error of the network as the epochs go by", width: 560, height: 240,
      xDomain: [ec[0][0], ec[ec.length - 1][0]], yDomain: [ylo, yhi], xTicks: [1, 100, 200, 300].filter((x) => x <= ec[ec.length - 1][0]), yTicks: [ylo, Math.round((ylo + yhi) / 2), yhi], xLabel: "epoch", yLabel: "training error (%)",
      series: [{ name: "error rate", markers: true, points: ec, color: "#1F3A5F" }] })));
    card.appendChild(Note("Error rate on the training students (1 − accuracy). It falls quickly, then levels off: further epochs no longer help. The scores on the Classification page come from students the network never trained on."));
    card.appendChild(sub("One forward pass and one back-propagation step (toy network: 2 inputs → 3 hidden units → 1 output)"));
    card.appendChild(kv([["Same invented student (inputs)", tn.z.join(" and ") + "  ·  true class T = 1 (elevated)"],
      ["Hidden units: net = Σ w·x + θ", fx(f3(tn.net_h))], [fx("Hidden outputs ", it("O"), " = 1 ÷ (1 + e", h("sup", {}, "−net"), ")"), fx(f3(tn.O_h))],
      ["Output unit: net", fx(fmt(tn.O_h[0], 3), " × (", fmt(tn.W2[0], 3), ") + ", fmt(tn.O_h[1], 3), " × (", fmt(tn.W2[1], 3), ") + ", fmt(tn.O_h[2], 3), " × (", fmt(tn.W2[2], 3), ") + (", fmt(tn.b2, 3), ") = ", fmt(tn.net_o, 3))],
      ["Output O", fx("1 ÷ (1 + e", h("sup", {}, "−(" + fmt(tn.net_o, 3) + ")"), ") = ", h("b", {}, fmt(tn.O_o, 3)), "  → predicted " + (tn.O_o >= 0.5 ? "elevated" : "not elevated"))],
      ["Error at the output", fx("Err = O(1 − O)(T − O) = ", fmt(tn.O_o, 3), " × ", fmt(1 - tn.O_o, 3), " × ", fmt(1 - tn.O_o, 3), " = ", h("b", {}, fmt(tn.err_o, 4)))],
      ["Errors at the hidden units", fx("Err = O(1 − O) × Err", h("sub", {}, "out"), " × w  →  ", f4(tn.err_h))],
      ["Learning rate l", tn.l],
      ["Output weights: w += l·Err·O", fx(f3(tn.W2), "  →  ", h("b", {}, f3(tn.new_W2)))],
      ["Output bias: θ += l·Err", fx(fmt(tn.b2, 3), "  →  ", h("b", {}, fmt(tn.new_b2, 3)))],
      ["Input → hidden weights, row 1", fx(f3(tn.W1[0]), "  →  ", h("b", {}, f3(tn.new_W1[0])))],
      ["Input → hidden weights, row 2", fx(f3(tn.W1[1]), "  →  ", h("b", {}, f3(tn.new_W1[1])))],
      ["Hidden biases", fx(f3(tn.b1), "  →  ", h("b", {}, f3(tn.new_b1)))]]));
    card.appendChild(Note("Every weight moves so that the output for this student gets closer to 1. The real network repeats this for every student, epoch after epoch, for all " + N.parameters + " weights. The invented student is only for the arithmetic; the starting weights are the toy network fitted on this dataset."));
    card.appendChild(Note("On the Classification page both models are scored on held-out students next to the decision tree, Naive Bayes and k-NN. Expect them to be close: with 20 banded answers and a weak signal, a straight line is about as good as anything. That is a result, not a failure."));
  },
};
