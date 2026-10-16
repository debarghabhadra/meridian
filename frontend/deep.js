"use strict";
/* "Under the hood" pages: Data & schema, Analysis lab, How it works.
   Loaded before app.js; the helpers it uses (h, api, Note, ...) are looked up when a page is opened, so order does not matter. */

// ------------------------------------------------------------------------------------------ Data & schema
const TABLE_INFO = {
  fact_response: { what: "The fact table: one row per anonymous survey response (the grain). Measures: who5_index and digital_strain (averaged), risk_flag (summed = number elevated) and the row count. The 20 behaviour answers q5–q24 are stored on the row as band codes: they are degenerate dimensions (attributes you group by, decoded with dim_band), not measures — summing q10 across students means nothing.", keyed: true },
  dim_program: { what: "Program dimension with its concept hierarchy: program rolls up to faculty. Used to slice and to roll up when groups are too small.", opt: "program", up: "faculty" },
  dim_year: { what: "Year-of-study dimension with its hierarchy: year rolls up to stage (early years, later years, postgraduate). year_order keeps the natural sort.", opt: "year", up: "stage" },
  dim_residence: { what: "Where the student lives (with family, hostel, rented). A quasi-identifier, so it is only ever reported at k ≥ 5.", opt: "residence" },
  dim_demographic: { what: "Gender as answered (including “prefer not to say”). A quasi-identifier; used for slicing, never as a predictor.", opt: "gender" },
  datasets: { what: "One row per loaded dataset (synthetic or real round). Holds provenance, the round label and the load log; exactly one is active." },
  dim_faculty: { what: "Snowflake only: the faculty level moved out of dim_program into its own table. It exists in meridian.db as a view, so this SQL runs as shown.", up2: "faculty",
    join: "SELECT fa.faculty, COUNT(*), AVG(f.risk_flag)\nFROM fact_response f\nJOIN dim_program_snow p ON p.program_key = f.program_key\nJOIN dim_faculty fa ON fa.faculty_key = p.faculty_key\nGROUP BY fa.faculty;   -- one extra join vs the star" },
  dim_stage: { what: "Snowflake only: the stage level moved out of dim_year into its own table (a view in meridian.db), referenced by stage_key.", up2: "stage",
    join: "SELECT s.stage, COUNT(*), AVG(f.risk_flag)\nFROM fact_response f\nJOIN dim_year_snow y ON y.year_key = f.year_key\nJOIN dim_stage s ON s.stage_key = y.stage_key\nGROUP BY s.stage;   -- one extra join vs the star" },
  dim_program_snow: { what: "Snowflake only: dim_program with the faculty name replaced by faculty_key (a view in meridian.db).", opt: "program",
    join: "SELECT p.program_group, COUNT(*), AVG(f.risk_flag)\nFROM fact_response f\nJOIN dim_program_snow p ON p.program_key = f.program_key\nGROUP BY p.program_group;" },
  dim_year_snow: { what: "Snowflake only: dim_year with the stage name replaced by stage_key (a view in meridian.db).", opt: "year",
    join: "SELECT y.study_year, COUNT(*), AVG(f.risk_flag)\nFROM fact_response f\nJOIN dim_year_snow y ON y.year_key = f.year_key\nGROUP BY y.study_year;" },
  dim_band: { what: "A lookup (decoder) table, not a dimension: (question, code) → label, e.g. (Q10, 2) → “6 to 7 hours”. It decodes the q5–q24 band codes stored on the fact row, so the fact table stays compact and integer-only. No foreign key points at it because the codes are degenerate dimensions on the fact row." },
};
const FK = { dim_program: "program_key", dim_year: "year_key", dim_residence: "residence_key", dim_demographic: "demographic_key", datasets: "dataset_id" };

// Snowflake variant of the same warehouse: the hierarchies move out of dim_program and dim_year into their own tables.
function snowflakeTables(tables, d) {
  const out = tables.map((t) => {
    if (t.name === "dim_program") return { ...t, name: "dim_program_snow", columns: [{ name: "program_key", type: "INTEGER", role: "PK" }, { name: "program_group", type: "TEXT", role: "" }, { name: "faculty_key", type: "INTEGER", role: "FK" }] };
    if (t.name === "dim_year") return { ...t, name: "dim_year_snow", columns: [{ name: "year_key", type: "INTEGER", role: "PK" }, { name: "study_year", type: "TEXT", role: "" }, { name: "year_order", type: "INTEGER", role: "" }, { name: "stage_key", type: "INTEGER", role: "FK" }] };
    return t;
  });
  out.push({ name: "dim_faculty", kind: "dimension", rows: Object.keys(d.hierarchy.faculty).length, columns: [{ name: "faculty_key", type: "INTEGER", role: "PK" }, { name: "faculty", type: "TEXT", role: "" }] });
  out.push({ name: "dim_stage", kind: "dimension", rows: Object.keys(d.hierarchy.stage).length, columns: [{ name: "stage_key", type: "INTEGER", role: "PK" }, { name: "stage", type: "TEXT", role: "" }] });
  return out;
}

function SchemaDiagram(tables, onSelect, snow) {
  // Three columns: dimensions left and right, fact in the middle. Each join is drawn from the foreign-key row to the
  // key row of the table it points at, so no labels sit on the lines; the key rows are highlighted in both tables instead.
  const W = 920, H = 560, BW = 224, ROW = 21, HEAD = 32;
  const byName = Object.fromEntries(tables.map((t) => [t.name, t]));
  const place = { dim_program: [40, 8], dim_program_snow: [40, 8], dim_year_snow: [656, 8], dim_faculty: [40, 158], dim_residence: [40, 390], datasets: [348, 8], fact_response: [348, 150], dim_band: [348, 440],
    dim_year: [656, 8], dim_stage: [656, 190], dim_demographic: [656, 390] };
  const SNOW = { dim_program: "dim_program_snow", dim_year: "dim_year_snow" };
  const edges = Object.entries(FK).map(([dim, key]) => ({ from: "fact_response", to: snow && SNOW[dim] ? SNOW[dim] : dim, key }))
    .concat(snow ? [{ from: "dim_program_snow", to: "dim_faculty", key: "faculty_key" }, { from: "dim_year_snow", to: "dim_stage", key: "stage_key" }] : []);
  const svg = sv("svg", { viewBox: "0 0 " + W + " " + H, class: "chart wide schema", role: "img", "aria-label": (snow ? "Snowflake" : "Star") + " schema diagram of the warehouse" }, sv("title", {}, snow ? "Snowflake schema" : "Star schema"));
  svg.setAttribute("class", "chart wide schema"); svg.setAttribute("style", "width:100%;max-width:" + W + "px");
  const box = (t) => ({ x: place[t.name][0], y: place[t.name][1], w: BW, h: HEAD + t.columns.length * ROW + 8 });
  const rowY = (t, col) => { const i = t.columns.findIndex((c) => c.name === col); return box(t).y + HEAD + 6 + (i < 0 ? 0 : i) * ROW + ROW / 2; };
  const parts = { tbl: {}, rel: [], row: {} };
  edges.forEach((e) => {
    const A = byName[e.from], B = byName[e.to];
    if (!A || !B || !place[e.to]) return;
    const a = box(A), b = box(B);
    let dPath;
    if (e.to === "datasets") dPath = "M" + (a.x + a.w / 2) + " " + a.y + "V" + (b.y + b.h);
    else if (Math.abs(a.x - b.x) < 1) {                      // same column (snowflake): loop round the outer side
      const left = a.x < 300, x = left ? a.x : a.x + a.w, out = left ? x - 30 : x + 30, y1 = rowY(A, e.key), y2 = rowY(B, e.key);
      dPath = "M" + x + " " + y1 + " C" + out + " " + y1 + " " + out + " " + y2 + " " + x + " " + y2;
    } else {
      const left = b.x < a.x, x1 = left ? a.x : a.x + a.w, y1 = rowY(A, e.key), x2 = left ? b.x + b.w : b.x, y2 = rowY(B, e.key), mid = (x1 + x2) / 2;
      dPath = "M" + x1 + " " + y1 + " C" + mid + " " + y1 + " " + mid + " " + y2 + " " + x2 + " " + y2;
    }
    const g = sv("g", { class: "rel" });
    g.appendChild(sv("path", { d: dPath, class: "rel-hit" }, sv("title", {}, e.from + "." + e.key + " → " + e.to + "." + e.key + "  (many to one)")));
    g.appendChild(sv("path", { d: dPath, class: "rel-line a-fade", fill: "none" }));
    g.addEventListener("click", () => onSelect(e.to));
    parts.rel.push([e, g]);
    svg.appendChild(g);
  });
  tables.forEach((t) => {
    if (!place[t.name]) return;
    const b = box(t), isFact = t.kind === "fact";
    const g = sv("g", { class: "tbl" + (isFact ? " fact" : ""), tabindex: "0", role: "button", "aria-label": "Show details for table " + t.name });
    g.appendChild(sv("rect", { x: b.x, y: b.y, width: b.w, height: b.h, rx: 10, class: "tbl-box a-fade" }, sv("title", {}, t.name + " — about " + t.rows + " rows. Click for details.")));
    g.appendChild(sv("path", { d: "M" + b.x + " " + (b.y + HEAD) + "V" + (b.y + 10) + "a10 10 0 0 1 10 -10H" + (b.x + b.w - 10) + "a10 10 0 0 1 10 10V" + (b.y + HEAD) + "z", class: "tbl-head a-fade", "pointer-events": "none" }));
    g.appendChild(sv("text", { x: b.x + 12, y: b.y + 21, class: "tbl-name", "pointer-events": "none" }, t.name));
    g.appendChild(sv("text", { x: b.x + b.w - 12, y: b.y + 21, "text-anchor": "end", class: "tbl-rows", "pointer-events": "none" }, (t.approx ? "≈" : "") + t.rows + " rows"));
    t.columns.forEach((c, i) => {
      const y = b.y + HEAD + 6 + i * ROW;
      const r = sv("rect", { x: b.x + 4, y, width: b.w - 8, height: ROW - 2, rx: 5, class: "colrow", "pointer-events": "none" });
      g.appendChild(r);
      parts.row[t.name + "." + c.name] = r;
      g.appendChild(sv("text", { x: b.x + 12, y: y + 14, class: "col-name", "pointer-events": "none" }, trunc(c.name, 24)));
      if (c.role) g.appendChild(sv("text", { x: b.x + b.w - 12, y: y + 14, "text-anchor": "end", class: "col-role" + (c.role === "PK" || c.role === "FK" ? " key" : ""), "pointer-events": "none" }, trunc(c.role, 20)));
    });
    g.addEventListener("click", () => onSelect(t.name));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { if (e.preventDefault) e.preventDefault(); onSelect(t.name); } });
    parts.tbl[t.name] = g;
    svg.appendChild(g);
  });
  // Update highlighting in place (no redraw, so the change can fade smoothly).
  svg._select = (sel) => {
    const on = (e) => sel && (sel === e.from || sel === e.to);
    const linked = (name) => !sel || sel === name || edges.some((e) => on(e) && (e.from === name || e.to === name));
    Object.entries(parts.tbl).forEach(([name, g]) => g.setAttribute("class", "tbl" + (name === "fact_response" ? " fact" : "") + (sel === name ? " sel" : "") + (linked(name) ? "" : " dim")));
    parts.rel.forEach(([e, g]) => g.setAttribute("class", "rel" + (on(e) ? " on" : "") + (sel && !on(e) ? " dim" : "")));
    Object.entries(parts.row).forEach(([k, r]) => {
      const [tn, cn] = k.split("."), keyOn = edges.some((e) => on(e) && cn === e.key && (tn === e.from || tn === e.to));
      r.setAttribute("class", "colrow" + (keyOn ? " hl" : ""));
    });
  };
  armOnView(svg, "c:schema-" + (snow ? "snow" : "star"));
  return svg;
}

function TableDetail(t, d, onClose) {
  if (!t) return h("div", { class: "schema-detail empty", id: "schema-detail" }, h("b", {}, "Explore the schema"),
    h("p", {}, "Click any table or join line. Its joins light up, the matching key rows are highlighted in both tables, and this panel shows the columns, the join SQL and the values."),
    h("p", { class: "note" }, "Teal header = fact table (one row per response, holding the measures). Dark header = dimension tables (the ways to slice them); dim_band is a lookup table that decodes answer codes. PK = primary key, FK = foreign key (declared and enforced in SQLite)."));
  const info = TABLE_INFO[t.name] || {}, opts = (state.meta && state.meta.options) || {};
  const join = info.join ? info.join : t.name === "fact_response"
    ? "SELECT ...\nFROM fact_response f\n" + Object.entries(FK).map(([dim, k]) => "JOIN " + dim + " ON " + dim + "." + k + " = f." + k).join("\n")
    : FK[t.name] ? (() => { const cols = t.columns.filter((c) => c.role !== "PK" && !/,/.test(c.name) && c.name !== "year_order" && c.name !== "report_json").map((c) => "d." + c.name).join(", ") || "d.*";
        return "SELECT " + cols + ", COUNT(*), AVG(f.risk_flag)\nFROM fact_response f\nJOIN " + t.name + " d ON d." + FK[t.name] + " = f." + FK[t.name] + "\nGROUP BY " + cols + ";"; })() : null;
  const values = info.up2 ? Object.keys(d.hierarchy[info.up2]) : info.opt && opts[info.opt] ? opts[info.opt] : null;
  const up = info.up && d.hierarchy[info.up] ? Object.entries(d.hierarchy[info.up]) : null;
  const band = t.name === "dim_band" ? d.dictionary.filter((r) => r.levels.length && r.code !== "Q1").slice(0, 3) : null;
  return h("div", { class: "schema-detail", id: "schema-detail" },
    h("div", { class: "sd-head" }, h("b", {}, t.name), h("span", { class: "tag" }, t.kind === "fact" ? "fact table" : t.kind === "lookup" ? "lookup table" : "dimension"), h("span", { class: "muted" }, (t.approx ? "≈" : "") + t.rows + " rows"),
      onClose ? h("button", { class: "sd-close", id: "schema-close", "aria-label": "Close details", onclick: onClose }, "\u2715") : null),
    h("p", {}, info.what || ""),
    h("div", { class: "sd-body" },
      h("div", {}, h("b", {}, "Columns"), h("table", { class: "kv" }, h("tbody", {}, t.columns.map((c) => h("tr", {}, h("td", {}, h("code", {}, c.name)), h("td", {}, c.role || c.type)))))),
      h("div", {},
        join ? [h("b", {}, "How it joins"), h("pre", {}, join)] : null,
        up ? [h("b", {}, "Roll-up (" + info.opt + " → " + info.up + ")"), up.map(([u, kids]) => h("p", { class: "hier" }, h("b", {}, u), " ← ", kids.map((k) => h("span", { class: "tag" }, k))))]
          : values ? [h("b", {}, "Values"), h("p", {}, values.map((v) => h("span", { class: "tag" }, v)))] : null,
        band ? [h("b", {}, "Example decodes"), band.map((r) => h("p", { class: "hier" }, h("code", {}, r.code), " ", r.levels.map((l, i) => h("span", { class: "tag" }, i + " → " + l))))] : null,
        t.name === "fact_response" ? Note("Rows of this table are never shown: each one is a single student's answers. Every query aggregates it and passes the privacy layer first.") : null)));
}

function OlapPlayground() {
  const LEVELS = [["faculty", "Faculty"], ["program", "Program"], ["stage", "Stage"], ["year", "Year of study"], ["residence", "Residence"], ["gender", "Gender"]];
  const st = state.olap || (state.olap = { a: "faculty", b: "", slice: "" });
  const out = h("div", { id: "olap-out" });
  const sel = (id, val, opts, onch) => h("select", { id, onchange: (e) => { onch(e.target.value); } }, opts.map(([v, t]) => h("option", { value: v, selected: v === val }, t)));
  const years = ((state.meta && state.meta.options.year) || []).map((y) => [y, y]);
  const opName = () => {
    const parts = [];
    if (st.a === "faculty" || st.a === "stage" || st.b === "faculty" || st.b === "stage") parts.push("roll-up (coarser level of a hierarchy)");
    if (st.a === "program" || st.a === "year" || st.b === "program" || st.b === "year") parts.push("drill-down (finer level)");
    if (st.b) parts.push("dice (two dimensions)");
    if (st.slice) parts.push("slice (year fixed to " + st.slice + ")");
    return parts.join(" + ");
  };
  const run = async () => {
    clear(out).appendChild(h("p", { class: "muted" }, "Running…"));
    const by = [st.a].concat(st.b && st.b !== st.a ? [st.b] : []);
    const where = st.slice ? " AND y.study_year = '" + st.slice + "'" : "";
    const col = (k) => ({ faculty: "p.faculty", program: "p.program_group", stage: "y.stage", year: "y.study_year", residence: "r.residence_type", gender: "g.gender" }[k]);
    const sql = "SELECT " + by.map(col).join(", ") + ", COUNT(*) AS n, AVG(f.risk_flag) AS elevated_share\nFROM fact_response f\n  JOIN dim_program p USING (program_key)  JOIN dim_year y USING (year_key)\n  JOIN dim_residence r USING (residence_key)  JOIN dim_demographic g USING (demographic_key)\nWHERE f.dataset_id = :active" + where + "\nGROUP BY " + by.map(col).join(", ") + ";";
    try {
      const d = await api("cohorts", Object.assign({ by: by.join(",") }, st.slice ? { year: st.slice } : {}));
      clear(out);
      out.appendChild(h("p", {}, h("b", {}, "Operation: "), opName()));
      out.appendChild(h("pre", {}, sql));
      out.appendChild(h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, d.by_labels.map((l) => h("th", {}, l)), h("th", {}, "Students (≈)"), h("th", {}, "Elevated share"))),
        h("tbody", {}, d.cells.map((c) => h("tr", {}, d.by.map((k) => h("td", {}, c.labels[k])), c.suppressed ? h("td", { colspan: "2" }, Suppressed()) : [h("td", {}, c.n), h("td", {}, c.elevated_pct + "%")]))))));
      out.appendChild(Note(d.cells.length + " groups returned, " + d.hidden_cells + " hidden by the privacy layer (k = " + state.meta.k + "). Try Faculty instead of Program to see roll-up rescue small groups."));
    } catch (e) { clear(out).appendChild(Banner(e.message)); }
  };
  const card = h("div", { class: "card", id: "olap-card" }, h("h3", {}, "Try an OLAP query"),
    Note("Pick how to group and optionally fix a year. The query runs on the warehouse through the same privacy layer as every page."),
    h("div", { class: "filters aligned" },
      h("label", {}, "Group by", sel("olap-a", st.a, LEVELS, (v) => { st.a = v; }), h("span", { class: "hint" }, "hierarchy level")),
      h("label", {}, "Then by", sel("olap-b", st.b, [["", "(nothing)"]].concat(LEVELS), (v) => { st.b = v; }), h("span", { class: "hint" }, "adds a dimension")),
      h("label", {}, "Slice: year", sel("olap-slice", st.slice, [["", "All years"]].concat(years), (v) => { st.slice = v; }), h("span", { class: "hint" }, "fix one value")),
      h("div", { class: "actions" }, h("button", { class: "btn", id: "olap-run", onclick: run }, "Run query"))),
    out);
  run();
  return card;
}

function DictTable(rows) {
  return h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Code", "Question", "Domain", "Attribute type", "Column", "Answer bands"].map((x) => h("th", {}, x)))),
    h("tbody", {}, rows.map((r) => h("tr", {}, h("td", {}, h("b", {}, r.code)), h("td", {}, r.name),
      h("td", {}, h("span", { class: "tag", style: r.domain in DOMAIN_COLOR ? "border-color:" + DOMAIN_COLOR[r.domain] : "" }, r.domain)), h("td", {}, r.attr_type || r.type), h("td", {}, h("code", {}, r.column)),
      h("td", { style: "max-width:380px" }, r.levels.length ? r.levels.join(" · ") : "free choice (stored as text)"))))));
}

const METHODS = [
  ["Introduction and data", [
    ["Data objects and attribute types", "workings:prep", "Each answer typed as nominal, binary, ordinal or numeric; shown in the data dictionary."],
    ["Descriptive statistics", "workings:stats", "Mean, median, mode, quartiles, IQR, variance, SD, five-number summary."],
    ["Data visualisation", "overview", "Histograms, heatmaps, box plots, dumbbells, bubble charts, dendrogram, FP-tree."]]],
  ["Preprocessing", [
    ["Data cleaning (noise, missing values)", "workings:prep", "Label matching, duplicates, mode imputation; banding bounds noisy extremes."],
    ["Data integration (entity identification, redundancy)", "workings:prep", "Columns matched by code across rounds; spelling variants merged; redundancy via correlation."],
    ["Correlation analysis: chi-square and Pearson", "workings:correlation", "χ² test of each answer vs the class; Pearson's r between answers."],
    ["Normalisation: min-max, z-score, decimal scaling", "workings:prep", "Worked on a WHO-5 index; min-max inside Gower, z-scores for k-NN."],
    ["Sampling", "workings:prep", "Stratified sampling: the cross-validation folds keep the class balance."],
    ["Discretisation and concept hierarchies", "workings:prep", "Banded answers, WHO-5 cut at 50; program → faculty, year → stage."]]],
  ["Data warehousing and OLAP", [
    ["Warehouse architecture (three tiers)", "workings:warehouse", "Sources and ETL → warehouse → OLAP server → front-end."],
    ["Star schema; snowflake and fact constellation", "data", "Clickable star schema with a Star / Snowflake switch."],
    ["Data cube and cuboid lattice", "workings:warehouse", "All 16 cuboids over four dimensions, with how many cells are reportable."],
    ["OLAP: roll-up, drill-down, slice, dice", "data", "Run them in the OLAP playground; also the Cohorts page."],
    ["ETL and building the warehouse", "data", "Seven-step load in one transaction, with the load log."],
    ["OLTP vs OLAP", "workings:warehouse", "Why the form and the warehouse are designed differently."]]],
  ["Frequent patterns and association rules", [
    ["Frequent itemsets, support and confidence", "rules", "Combinations of answers that go with low well-being."],
    ["Apriori (candidate generation, pruning)", "workings:apriori", "Level-by-level search with the downward-closure prune."],
    ["FP-Growth (no candidate generation)", "workings:fptree", "FP-tree and conditional pattern base, from this dataset."],
    ["Rule quality: support, confidence, lift, χ², cosine", "workings:quality", "From association mining to correlation analysis."]]],
  ["Classification and prediction", [
    ["Decision tree: ID3 (information gain)", "workings:classify", "Info(D), Info_A(D) and Gain for every question at the root; the live tree uses the same criterion."],
    ["Rule-based classification", "workings:classify", "IF-THEN rules from the tree with coverage and accuracy."],
    ["Naive Bayes (discrete)", "workings:classify", "Laplace-smoothed probabilities, worked by hand for one invented student."],
    ["k-nearest neighbours (lazy learner)", "classification", "The 15 most similar students vote."],
    ["Support vector machine (linear)", "workings:svmnn", "Widest-margin straight boundary; one weight per question."],
    ["Neural network and back-propagation", "workings:svmnn", "One hidden layer; a forward pass and one back-propagation step with real numbers."],
    ["Evaluation: confusion matrix, accuracy, precision, recall, F1", "workings:classify", "Every model scored on students it was not trained on (5-fold cross-validation)."],
    ["Prediction: simple linear regression", "workings:predict", "WHO-5 index from digital strain by least squares."],
    ["Error measures: MAE, MSE, RMSE, MAPE", "workings:predict", "Cross-validated: each student predicted by a line fitted without them."],
    ["Pearson's r for the regression", "lab", "Strength of the straight-line relationship behind the regression."]]],
  ["Clustering", [
    ["Dissimilarity for ordinal data (Gower)", "workings:cluster", "Range-scaled differences, averaged over questions."],
    ["K-Medoids (PAM: BUILD and SWAP)", "workings:cluster", "Groups around real students; cost after each swap."],
    ["K-Means (compared)", "workings:cluster", "Same data; absolute error and agreement with k-medoids."],
    ["Choosing k (elbow of the absolute-error criterion)", "clusters", "E = sum of distances to the medoid, for k = 2 to 8."],
    ["DBSCAN (compared)", "workings:cluster", "k-distance curve and what different eps values give."],
    ["Hierarchical (agglomerative) clustering", "lab", "Dendrogram of the questions (average linkage)."]]],
];
const NOT_USED = [
  ["Genetic algorithms (steps only)", "nothing in this problem needs an evolutionary search over rules or parameters"],
  ["Divisive hierarchical, grid-based and model-based clustering (introductions)", "agglomerative, partitioning and density methods already cover the comparison; grids suit spatial data"],
  ["Clustering high-dimensional data", "20 banded questions is a low-dimensional problem"],
];
function MethodsIndex() {
  const go = (where) => { const [tab, panel] = where.split(":"); if (panel) state.wk = panel; showTab(tab); };
  const pageName = (where) => {
    const [tab, panel] = where.split(":"), item = NAV.flatMap(([, l]) => l).find(([k]) => k === tab);
    const P = { prep: "Preprocessing", stats: "Statistics", warehouse: "Warehouse", fptree: "FP-tree", apriori: "Apriori", quality: "Rule quality",
      correlation: "Correlation", classify: "Classification", svmnn: "SVM & neural net", predict: "Regression", cluster: "Clustering", privacy: "Privacy" };
    return panel ? "How it works \u203A " + (P[panel] || panel) : (item ? item[1] : tab);
  };
  const row = ([name, where, what]) => h("tr", { class: "pickrow", tabindex: "0", role: "button", onclick: () => go(where), onkeydown: (e) => { if (e.key === "Enter") go(where); } },
    h("td", { style: "width:34%" }, h("b", {}, name)), h("td", {}, what), h("td", { style: "width:220px;white-space:nowrap" }, h("span", { class: "tag" }, pageName(where))));
  const section = ([area, rows]) => h("div", { class: "mi-sec" }, h("h3", { style: "font-size:14px;margin:12px 0 4px" }, area),
    h("table", { class: "mi" }, h("tbody", {}, rows.map(row))));
  return h("div", { class: "card", id: "wkc-index" }, h("h3", {}, "Every data mining and warehousing method used in Meridian"),
    Note("Grouped by the course modules. Click a row to open the page where it runs on this dataset."),
    METHODS.map(section),
    h("h3", { style: "font-size:14px;margin:16px 0 4px" }, "In the syllabus but not used here (and why)"),
    h("table", { class: "mi" }, h("tbody", {}, NOT_USED.map(([n, why]) => h("tr", {}, h("td", { style: "width:34%" }, h("b", {}, n)), h("td", {}, why))))));
}

const DEEP = {
  async data(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Loading…"));
    const d = await api("schema");
    clear(box);
    const facts = d.tables.find((t) => t.kind === "fact"), kept = d.rows_in && d.rows_ok ? d.rows_ok + " of " + d.rows_in + " rows kept" : "";
    box.appendChild(h("div", { class: "card takeaways", id: "schema-summary" }, h("div", { class: "tk-head" }, h("span", { class: "chip-icon tone-teal" }, Icon("data", 18)), h("h3", {}, isTech() ? "Summary" : "In short")),
      h("ul", {}, [
        "The data lives in a star schema: one central table of survey responses (the fact table) joined to " + d.tables.filter((t) => t.kind === "dimension").length + " dimension tables, plus a small lookup table that turns answer codes back into labels.",
        "Each row in the fact table is one anonymous response (about " + facts.rows + " in this dataset). No names, IDs, emails or timestamps are stored." + (kept ? " Loading kept " + kept + "." : ""),
        "Program rolls up into faculty and year into stage. Those roll-ups are what lets small groups be merged until they are large enough to report.",
      ].map((t) => h("li", {}, t)))));
    const panel = h("div", { class: "schema-side" });
    const layout = h("div", { class: "schema-layout" });
    const holder = h("div", { class: "chartbox" });
    const hint = h("p", { class: "note schema-hint" }, "Click any table or join line to see its columns, how it joins, and its values. Teal outline = fact table; dark headers = dimensions and the dim_band lookup table.");
    const modeNote = h("p", { class: "note schema-hint" });
    let diagram = null;
    const tablesFor = () => (state.schemaMode === "snow" ? snowflakeTables(d.tables, d) : d.tables);
    const showDetail = (name, keep) => {
      state.schemaSel = !keep && name && name === state.schemaSel ? null : name;      // a second click on the same table clears
      const t = tablesFor().find((x) => x.name === state.schemaSel);
      if (!t) state.schemaSel = null;
      diagram._select(state.schemaSel);
      layout.className = "schema-layout" + (t ? " open" : "");
      hint.hidden = !!t;
      clear(panel);
      if (t) panel.appendChild(TableDetail(t, d, () => showDetail(null, true)));
    };
    const drawDiagram = () => {
      diagram = SchemaDiagram(tablesFor(), showDetail, state.schemaMode === "snow");
      clear(holder).appendChild(diagram);
      modeNote.textContent = state.schemaMode === "snow"
        ? "Snowflake: faculty and stage live in their own tables, so a faculty roll-up needs one more join. Less repetition, slower and more complex queries. Meridian uses the star."
        : "Star (what Meridian uses): each dimension is one table that carries its own hierarchy, so every roll-up is a single join from the fact table.";
      showDetail(state.schemaSel || null, true);
    };
    const seg = h("div", { class: "seg", role: "group", "aria-label": "Schema type", id: "schema-mode" }, [["star", "Star"], ["snow", "Snowflake"]].map(([k, t]) =>
      h("button", { id: "schema-" + k, class: "segbtn" + ((state.schemaMode || "star") === k ? " on" : ""), onclick: (e) => {
        state.schemaMode = k; seg.childNodes && Array.from(seg.childNodes).forEach((b) => b.classList && b.classList.toggle("on", b.id === "schema-" + k)); drawDiagram(); } }, t)));
    layout.appendChild(holder);
    layout.appendChild(panel);
    drawDiagram();
    box.appendChild(h("div", { class: "card", id: "schema-card" }, h("div", { class: "schema-top" }, h("h3", {}, "Warehouse schema"), seg), layout, modeNote, hint,
      d.exact_counts ? Note("Row counts are exact because you are an admin; everyone else sees them rounded to 5.") : Note("fact_response is shown as \u2248 because exact counts never leave the server for non-admins.")));
    box.appendChild(OlapPlayground());
    box.appendChild(h("div", { class: "card", id: "etl-card" }, h("h3", {}, "How the data got in"),
      Note("The load pipeline, in order. It runs as one transaction: a bad file stops at the first problem and nothing is written."),
      h("ol", { class: "steps" }, d.steps.map((s) => h("li", {}, h("div", { class: "step-body" }, h("b", {}, s.step), s.rows != null ? h("span", { class: "tag" }, s.rows + " rows") : null, h("p", {}, s.what), s.note ? h("p", { class: "note" }, s.note) : null)))),
      d.warnings.length ? h("div", { class: "infobox card" }, h("b", {}, "Notes from this load: "), d.warnings.join("; ") + ".") : h("p", { class: "note" }, "This load produced no warnings.")));
    box.appendChild(h("div", { class: "card", id: "dict-card" }, h("h3", {}, "Data dictionary"), DictTable(d.dictionary),
      h("h3", { style: "margin-top:18px" }, "Derived measures"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Column", "How it is computed", "Range", "Attribute type"].map((x) => h("th", {}, x)))),
        h("tbody", {}, d.derived.map((r) => h("tr", {}, h("td", {}, h("code", {}, r.name)), h("td", {}, r.formula), h("td", {}, r.range), h("td", {}, r.attr_type))))))));
    const st = d.stats, row = (label, x) => [label, x.mean, x.median, x.mode, x.q1 + " \u2013 " + x.q3, x.sd, x.min == null ? "hidden" : x.min, x.max == null ? "hidden" : x.max];
    box.appendChild(h("div", { class: "card", id: "stats-card" }, h("h3", {}, "Describing the data"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Score", "Mean", "Median", "Mode", "Q1 \u2013 Q3", "SD", "Min", "Max"].map((x) => h("th", {}, x)))),
        h("tbody", {}, [row("WHO-5 index (0\u2013100)", st.who5), row("Digital strain (4\u201320)", st.strain)].map((r) => h("tr", {}, r.map((c) => h("td", {}, c))))))),
      st.by_year.length ? h("div", { class: "chartbox" }, BoxPlot(st.by_year, { label: "Box plots of the WHO-5 index by year of study" })) : null,
      Note("Box = middle half (Q1\u2013Q3), dark line = median, red dot = mean, whiskers = last value inside Q1 \u2212 1.5\u00B7IQR and Q3 + 1.5\u00B7IQR. Min / max appear only when at least k students share them. Worked through in How it works \u203A Statistics.")));
    box.appendChild(h("div", { class: "card" }, h("h3", {}, "Concept hierarchies"), Note("Roll-up goes up a level (program → faculty); drill-down goes back. Both are group-by choices on the same fact table."),
      h("div", { class: "grid two" }, [["Faculty ← program", d.hierarchy.faculty], ["Stage ← year of study", d.hierarchy.stage]].map(([title, map]) =>
        h("div", {}, h("b", {}, title), Object.entries(map).map(([up, kids]) => h("p", { class: "hier" }, h("b", {}, up), h("span", { class: "muted" }, " ← "), kids.map((k) => h("span", { class: "tag" }, k)))))))));
    const sql = "-- roll-up: program -> faculty\nSELECT faculty, COUNT(*) AS n, AVG(risk_flag) AS elevated_share\nFROM v_response WHERE dataset_id = ? GROUP BY faculty;\n\n" +
      "-- drill-down: faculty -> program\nSELECT faculty, program, COUNT(*) AS n, AVG(risk_flag)\nFROM v_response WHERE dataset_id = ? GROUP BY faculty, program;\n\n" +
      "-- slice and dice: one year, split by residence and gender\nSELECT residence, gender, COUNT(*) AS n, AVG(risk_flag)\nFROM v_response WHERE dataset_id = ? AND year = '1st year' GROUP BY residence, gender;";
    box.appendChild(h("div", { class: "card", id: "sql-card" }, h("h3", {}, "Querying the warehouse"),
      Note("Every page reads one view that joins the fact table to its dimensions. OLAP operations are SQL group-bys on it. Every result then passes through the privacy layer (hide groups under k = " + d.k + ", round counts) before it leaves the server."),
      h("pre", {}, sql), isTech() ? h("details", {}, h("summary", {}, "The view definition"), h("pre", {}, d.view_sql)) : null));
  },

  // ------------------------------------------------------------------------------------ Analysis lab
  async lab(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Running the analysis…"));
    const d = await api("lab");
    clear(box);
    if (d.insufficient) return box.appendChild(Banner(d.message));
    box.appendChild(Takeaways(d.takeaways));
    const c = d.correlation, n = c.names.length, M_ = c.matrix;
    box.appendChild(h("div", { class: "card", id: "corr-card" }, h("h3", {}, "Which answers go together? (Pearson correlation)"),
      Note("Each square is Pearson's product-moment coefficient r between two questions (band codes treated as numbers, −1 to +1). Blue = opposite directions, orange = same direction, pale = unrelated. The last row and column is the well-being score. Strongly correlated questions carry overlapping (redundant) information."),
      h("div", { class: "chartbox" }, Heatmap({ rows: c.names, cols: c.names, rowW: 160, cellW: 27, cellH: 22, top: 130, rotateCols: true, label: "Correlation heatmap of the 20 answers and the well-being score (Pearson)",
        color: (v) => ramp(0.5 + v / 2, DIV), legend: { from: "−1", to: "+1", at: (t) => -1 + 2 * t },
        get: (r, col) => { const i = c.names.indexOf(r), j = c.names.indexOf(col), v = M_[i][j]; return { value: v, text: i === j ? "" : (Math.abs(v) >= 0.2 ? v.toFixed(1).replace("0.", ".").replace("-0.", "-.") : ""), tip: r + " × " + col + ": " + v.toFixed(2) }; } })),
      h("div", { class: "grid two" }, h("div", {}, h("b", {}, "Closest pairs of questions"), h("ul", { class: "plainlist" }, c.top_pairs.map((p) => h("li", {}, p.a + " × " + p.b + (isTech() ? " (r = " + f2(p.r) + ")" : ""))))),
        h("div", {}, h("b", {}, "Closest to the well-being score"), h("ul", { class: "plainlist" }, c.top_with_score.map((p) => h("li", {}, p.feature + (isTech() ? " (r = " + f2(p.r) + ")" : ""))))))));
    box.appendChild(h("div", { class: "card", id: "dendro-card" }, h("h3", {}, "How the questions group together (agglomerative clustering)"),
      Note("Questions that move together are joined first: agglomerative hierarchical clustering with average linkage, distance = 1 − |r|, on the questions rather than the students. Branches that join far to the left have little in common. Dot colour = domain."),
      h("div", { class: "chartbox" }, Dendrogram(d.dendrogram.tree, d.dendrogram.max_h, { label: "Dendrogram of the 20 questions" })), Legend(["Academic", "Life", "Digital"].map((k) => ({ color: DOMAIN_COLOR[k], label: k })))));
    const cs = d.chi_square;
    box.appendChild(h("div", { class: "card", id: "chi-card" }, h("h3", {}, "Which answers are linked to low well-being? (chi-square test)"),
      Note("For each question, a chi-square test of independence between its answers and the elevated / not-elevated class, at the 5% significance level (p < " + cs.alpha + "). Answer bands with fewer than k students are left out."),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Question", "Domain", "χ²", "df", "p", "Linked?"].map((x) => h("th", {}, x)))),
        h("tbody", {}, cs.rows.map((r) => h("tr", {}, h("td", {}, r.question), h("td", {}, r.domain), h("td", {}, f1(r.chi2)), h("td", {}, r.df), h("td", {}, fmtP(r.p)), h("td", {}, r.significant ? h("b", {}, "yes") : "no"))))))));
    const rg = d.regression;
    box.appendChild(h("div", { class: "card", id: "regression-card" }, h("h3", {}, "Prediction: well-being from digital strain (simple linear regression)"),
      h("div", { class: "grid two" },
        h("div", { class: "chartbox" }, LineChart({ label: "Average WHO-5 index by digital strain with the fitted regression line", width: 420, height: 260, xDomain: [rg.points[0].x, rg.points[rg.points.length - 1].x], yDomain: [0, 100],
          xTicks: rg.points.map((p) => p.x).filter((x) => x % 4 === 0), yTicks: [0, 25, 50, 75, 100], xLabel: "digital strain score", yLabel: "WHO-5 index",
          series: [{ name: "average WHO-5", markers: true, color: "#1F3A5F", points: rg.points.map((p) => [p.x, p.mean_y]) },
                   { name: "fitted line", color: "#B5675A", dash: "6 4", points: [[rg.points[0].x, rg.intercept + rg.slope * rg.points[0].x], [rg.points[rg.points.length - 1].x, rg.intercept + rg.slope * rg.points[rg.points.length - 1].x]] }] })),
        h("div", {}, h("table", { class: "kv" }, h("tbody", {}, [["Fitted line", "WHO-5 ≈ " + rg.intercept + (rg.slope < 0 ? " − " : " + ") + Math.abs(rg.slope) + " × strain"], ["Pearson r", rg.r],
          ["MAE", rg.model.mae], ["MSE", rg.model.mse], ["RMSE", rg.model.rmse], ["MAPE", rg.model.mape + "%"]]
          .map(([a, b]) => h("tr", {}, h("th", {}, a), h("td", {}, b))))),
          Note("Each point of strain goes with about " + Math.abs(rg.slope) + " points " + (rg.slope < 0 ? "lower" : "higher") + " well-being. The error measures are cross-validated: each student is predicted by a line fitted without them. Worked through in How it works › Regression.")))));
  },

  // ------------------------------------------------------------------------------------ How it works
  async workings(box) {
    clear(box).appendChild(h("p", { class: "muted" }, "Loading…"));
    const d = await api("workings");
    clear(box);
    if (d.insufficient) return box.appendChild(Banner(d.message));
    const PANELS = [["index", "All methods"], ["prep", "Preprocessing"], ["stats", "Statistics"], ["warehouse", "Warehouse & OLAP"], ["fptree", "FP-tree"], ["apriori", "Apriori"], ["quality", "Rule quality"],
      ["correlation", "Correlation & \u03C7\u00B2"], ["classify", "Classification"], ["svmnn", "SVM & neural net"], ["predict", "Regression"], ["cluster", "Clustering"], ["privacy", "Privacy"]];
    const cur = state.wk || "index";
    const stage = h("div", { id: "wk-stage" });
    box.appendChild(h("div", { class: "card infobox" }, "These are the real algorithms running on this dataset, drawn step by step. Counts are rounded and small branches folded away, like everywhere else in Meridian."));
    box.appendChild(h("div", { class: "pills", id: "wk-pills" }, PANELS.map(([k, t]) => h("button", { class: "pill" + (cur === k ? " on" : ""), id: "wk-" + k, onclick: () => { state.wk = k; DEEP.workings(box); } }, t))));
    box.appendChild(stage);
    const steps = (list) => h("ol", { class: "steps compact" }, list.map((t) => h("li", {}, h("div", { class: "step-body" }, h("p", {}, t)))));
    if (cur === "index") {
      stage.appendChild(MethodsIndex());
    } else if (HIW[cur]) {
      await HIW[cur](stage, d, steps);
    } else if (cur === "fptree") {
      const f = d.fp, cb = f.conditional;
      stage.appendChild(h("div", { class: "card", id: "wkc-fptree" }, h("h3", {}, "FP-Growth: the FP-tree"),
        steps(["Count how often every answer occurs and keep the common ones (the table below, most common first).",
          "Rewrite each student as their kept answers in that fixed order. Order is what makes students share the start of their paths.",
          "Insert each student into the tree. Students who share a start share boxes, and the number in a box is how many students pass through it. " + f.distinct_items + " different answers and about " + f.n + " students collapse into " + f.total_nodes + " boxes.",
          "To find patterns, FP-Growth works from the bottom of the table upward: for one answer, collect every path that ends in it (its conditional pattern base) and mine just those paths."]),
        h("div", { class: "grid two" }, h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Answer (most common first)", "Students", "Boxes"].map((x) => h("th", {}, x)))),
          h("tbody", {}, f.items.map((i) => h("tr", {}, h("td", {}, i.item), h("td", {}, "≈" + i.count), h("td", {}, i.nodes)))))),
        h("div", {}, h("b", {}, "Mining “" + cb.item + "”"), Note("Paths that end in this answer, with how many students took each path (paths with too few students are not listed):"),
          cb.paths.length ? h("ul", { class: "plainlist" }, cb.paths.map((p) => h("li", {}, (p.path.length ? p.path.join(" → ") : "(nothing before it)") + "  ·  ≈" + p.count))) : Note("No path is large enough to list."),
          cb.frequent_with_item.length ? [Note("Answers that often appear together with it, so each makes a frequent pair:"), h("p", {}, cb.frequent_with_item.map((x) => h("span", { class: "tag" }, x.item + " (≈" + x.count + ")")))] : null)),
        h("h3", { style: "margin-top:18px" }, "The tree"), Note("Reads left to right. Box = one answer; the number is students through that box; the bar is their share of everyone. A “+” means smaller branches (under " + f.min_branch + " students) were folded away. The red outline marks the outcome item."),
        h("div", { class: "chartbox" }, FpTreeChart(f.tree, { label: "FP-tree of the most common answers" }))));
    } else if (cur === "apriori") {
      const a = d.apriori, mx = Math.log10(Math.max(...a.levels.map((l) => l.candidates)) + 1);
      const barRow = (label, v) => h("div", { class: "funrow" }, h("span", { class: "funlabel" }, label), h("div", { class: "bar" }, h("div", { class: "bar-fill mid", style: "width:" + Math.max(1.5, 100 * Math.log10(v + 1) / mx) + "%" }), h("span", { class: "bar-text" }, v.toLocaleString())));
      stage.appendChild(h("div", { class: "card", id: "wkc-apriori" }, h("h3", {}, "Apriori: building up level by level"),
        steps(["Level 1: count every single answer; keep those that at least " + a.min_count + " students gave (minimum support).",
          "Level 2 and up: combine surviving sets into bigger candidates. A bigger set can only be common if every smaller piece of it was common, so candidates with a rare piece are thrown away without counting (the prune).",
          "Count the survivors and keep those that meet the minimum. Repeat until no set survives."]),
        a.levels.map((l) => h("div", { class: "fun" }, h("h3", { style: "font-size:14px" }, "Level " + l.size + (l.size === 1 ? " (single answers)" : l.size === 2 ? " (pairs)" : l.size === 3 ? " (triples)" : " (sets of " + l.size + ")")),
          barRow("Candidates", l.candidates), barRow("Passed the prune", l.after_prune), barRow("Frequent", l.frequent),
          l.top.length ? h("p", { class: "note" }, "Most common: ", l.top.map((x) => h("span", { class: "tag" }, x.items.join(" + ") + " (≈" + x.count + ")"))) : null)),
        Note("Bars use a log scale: each level has far more candidates than survivors, which is why the prune matters. Rules like “A and B → elevated” are then read off the frequent sets that contain the outcome.")));
    } else {
      const p = d.privacy;
      stage.appendChild(h("div", { class: "card", id: "wkc-privacy" }, h("h3", {}, "How a number reaches the screen"),
        Note("The real suppression code run on four invented groups. The same four steps apply to every table, chart and rule in Meridian."),
        h("div", { class: "grid stages" }, p.stages.map((s) => h("div", { class: "card mini stage-card" }, h("h3", {}, s.title), h("p", { class: "note" }, s.note),
          s.rows.map((r) => h("div", { class: "stage-row " + r.state }, h("span", {}, r.label), h("b", {}, r.text))))), ),
        h("p", { class: "note" }, p.extra)));
    }
  },
};
