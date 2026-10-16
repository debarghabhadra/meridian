"use strict";
/* SVG chart helpers - no libraries, no build step, work offline.
   Every chart is drawn from data the server has ALREADY suppressed. A datum with `suppressed: true`
   is drawn as a hatched slot with no number, so nothing here can reveal a hidden value.
   Text is inserted with createTextNode only (never innerHTML). */

const SVGNS = "http://www.w3.org/2000/svg";

function sv(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) el.setAttribute(k, String(v));
  for (const kid of kids.flat(2)) {
    if (kid == null || kid === false) continue;
    el.appendChild(typeof kid === "object" ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
function pickable(el, payload, onPick, what) {      // click or Enter/Space opens the group's details
  if (!onPick || !payload) return el;
  el.setAttribute("class", ((el.getAttribute && el.getAttribute("class")) || (el.attrs && el.attrs.class) || "") + " pick");
  el.setAttribute("tabindex", "0"); el.setAttribute("role", "button"); el.setAttribute("aria-label", "Show details for " + (what || "this group"));
  el.addEventListener("click", () => onPick(payload));
  el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { if (e.preventDefault) e.preventDefault(); onPick(payload); } });
  return el;
}
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
// Compact axis labels ("Less than 5 hours" -> "<5 h"); the full text stays in the hover tooltip.
const short = (s) => String(s).replace("Less than ", "<").replace("More than ", ">").replace(" or above", "+").replace(" or more", "+")
  .replace(" hours", " h").replace(" hour", " h").replace(" to ", "\u2013");
/* Leading phrase (two or more words) shared by most labels ("School of ..."), found from the data rather than hard-coded. Returns a function
   label -> label without that shared phrase; labels that do not start with it are left as they are. */
function sharedPrefix(labels) {
  const words = labels.map((l) => String(l).split(" "));
  if (words.length < 3) return (l) => String(l);
  let best = 0;
  for (let n = 1; n <= 3; n++) {
    const counts = {};
    words.forEach((w) => { if (w.length > n) { const k = w.slice(0, n).join(" "); counts[k] = (counts[k] || 0) + 1; } });
    const top = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
    if (top && top[1] >= Math.max(3, words.length * 0.6)) best = n; else break;
  }
  if (best < 2) return (l) => String(l);                                        // a one-word prefix ("Cluster 1, 2, 3") carries meaning: keep it
  const counts = {};
  words.forEach((w) => { if (w.length > best) { const k = w.slice(0, best).join(" "); counts[k] = (counts[k] || 0) + 1; } });
  const phrase = Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0] + " ";
  return (l) => (String(l).startsWith(phrase) && String(l).length > phrase.length ? String(l).slice(phrase.length) : String(l));
}
const fmtP = (p) => (p == null ? "\u2013" : p < 0.001 ? "< 0.001" : Number(p).toFixed(3));   // p-values: one format everywhere
const f2 = (v) => Number(v).toFixed(2), f3n = (v) => Number(v).toFixed(3), f1 = (v) => Number(v).toFixed(1);
const trunc = (s, n) => (String(s).length > n ? String(s).slice(0, n - 1) + "\u2026" : String(s));
const css = (c) => "rgb(" + c.join(",") + ")";

// Muted palettes (never alarm-red). RISK: teal -> sand -> terracotta.  DIV: below average -> above average (neutral, not good/bad).
const RISK = [[0, [76, 154, 140]], [0.5, [226, 190, 100]], [1, [181, 103, 90]]];
const DIV = [[0, [70, 120, 175]], [0.5, [244, 244, 240]], [1, [214, 128, 56]]];
function ramp(t, stops) {
  t = clamp(t, 0, 1);
  for (let i = 1; i < stops.length; i++) {
    if (t <= stops[i][0]) {
      const [t0, c0] = stops[i - 1], [t1, c1] = stops[i], u = (t - t0) / (t1 - t0 || 1);
      return c0.map((v, j) => Math.round(v + (c1[j] - v) * u));
    }
  }
  return stops[stops.length - 1][1];
}
const riskRgb = (pct) => ramp((pct - 20) / 50, RISK);
const riskColor = (pct) => css(riskRgb(pct));
const textOn = (rgb) => (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2] < 150 ? "#FFFFFF" : "#1B1F24");
const DOMAIN_COLOR = { Academic: "#1F3A5F", Life: "#2A9D8F", Digital: "#8A6FB0", Mixed: "#D9A441" };
const SERIES_COLOR = ["#1F3A5F", "#2A9D8F", "#D9A441", "#8A6FB0", "#B5675A", "#6B7A8F"];

/* Scroll-triggered animation, once per page load. A chart is "armed" (its animations wait, paused at their first frame)
   and gets class "in" the first time it scrolls into view. The key is remembered, so re-renders (tab or Plain/Technical
   switches) show an already-played chart in its final state. Without IntersectionObserver nothing is armed: charts just play. */
let NATURAL = false;                      // set by showTab: true only while an Under-the-hood page is drawn
const PLAYED = new Set();
let VIEW_IO = null;
function addClass(el, c) { el.setAttribute("class", ((el.getAttribute && el.getAttribute("class")) || (el.attrs && el.attrs.class) || "") + " " + c); }
function armOnView(svg, key) {
  if (typeof IntersectionObserver === "undefined") return svg;
  if (PLAYED.has(key)) { addClass(svg, "seen"); return svg; }
  addClass(svg, "armed");
  if (!VIEW_IO) VIEW_IO = new IntersectionObserver((entries) => entries.forEach((e) => {
    if (!e.isIntersecting) return;
    const t = e.target, key = t.getAttribute("data-key");
    addClass(t, "in"); VIEW_IO.unobserve(t);
    // Count it as played only if it is still on the page once the animation is over. A chart that is replaced
    // by a re-render mid-animation (data arriving, filter change) never got watched, so its replacement plays.
    setTimeout(() => { if (t.isConnected) PLAYED.add(key); }, 2000);
  }), { threshold: 0.15, rootMargin: "0px 0px -6% 0px" });
  svg.setAttribute("data-key", key);
  VIEW_IO.observe(svg);
  return svg;
}
function frame(width, height, label) {
  // Under-the-hood pages draw charts at natural size (NATURAL), so their text stays small; other pages keep the original fluid size
  return armOnView(sv("svg", { viewBox: "0 0 " + width + " " + height, class: "chart", role: "img", "aria-label": label, style: NATURAL ? "max-width:" + width + "px" : null }, sv("title", {}, label)), "c:" + label);
}
const grid = (svg, x1, x2, y) => svg.appendChild(sv("line", { x1, x2, y1: y, y2: y, class: "grid" }));
const axisText = (svg, x, y, txt, anchor, extra) =>
  svg.appendChild(sv("text", { x, y, "text-anchor": anchor || "middle", class: "axis", ...(extra || {}) }, txt));

/* Vertical bar chart. data: [{label, value, suppressed, tip, color}]. ref: dashed horizontal reference line.
   divider: {before: index, label} draws a dashed vertical line before bar `index`. */
function BarChart({ data, width = 440, height = 240, ref = null, refLabel = "overall", divider = null, unit = "%", label = "Bar chart", onPick = null }) {
  const m = { l: 40, r: 10, t: 22, b: 62 }, iw = width - m.l - m.r, ih = height - m.t - m.b;
  const vals = data.filter((d) => !d.suppressed).map((d) => d.value);
  const top = Math.max(20, Math.ceil((Math.max(0, ...vals, ref || 0) * 1.15) / 20) * 20);   // multiple of 20 -> tick labels are whole numbers
  const svg = frame(width, height, label);
  for (let i = 0; i <= 4; i++) {
    const v = (top / 4) * i, y = m.t + ih - (v / top) * ih;
    grid(svg, m.l, m.l + iw, y);
    axisText(svg, m.l - 6, y + 3, Math.round(v) + unit, "end");
  }
  const bw = iw / Math.max(1, data.length);
  const strip = sharedPrefix(data.map((d) => d.label));                         // e.g. "School of " is dropped when most bars share it
  const many = data.length > 8, xstyle = many ? "font-size:8.5px" : null, xmax = many ? 20 : 14;
  data.forEach((d, i) => {
    const x = m.l + i * bw + bw * 0.15, w = bw * 0.7, cx = x + w / 2;
    if (d.suppressed) {
      svg.appendChild(sv("rect", { x, y: m.t, width: w, height: ih, fill: "url(#hatch)", stroke: "#B7C0CA", "stroke-dasharray": "3 3", class: "suppressed-bar" },
        sv("title", {}, d.label + ": not shown (small group, suppressed to protect privacy)")));
      axisText(svg, cx, m.t + ih / 2, "\u{1F512}");
    } else {
      const bh = Math.max(1, (d.value / top) * ih), tip = d.tip || d.label + ": " + d.value + unit;
      // the whole column is the hover target (not just the painted bar), so no precision is needed
      const g = sv("g", { class: "hg" }, sv("rect", { x: m.l + i * bw, y: m.t, width: bw, height: ih + 52, class: "hit" }, sv("title", {}, tip)),
        sv("rect", { x, y: m.t + ih - bh, width: w, height: bh, rx: 3, fill: d.color || riskColor(d.value), class: "a-bar", style: "animation-delay:" + i * 45 + "ms" }, sv("title", {}, tip)),
        sv("text", { x: cx, y: m.t + ih - bh - 4, "text-anchor": "middle", class: "val a-fade", style: "animation-delay:" + (250 + i * 45) + "ms" }, d.value + unit));
      const ly = m.t + ih + 12;
      g.appendChild(sv("text", { x: cx, y: ly, "text-anchor": "end", class: "axis xlab", style: xstyle, transform: "rotate(-30 " + cx + " " + ly + ")" }, sv("title", {}, d.label), trunc(short(strip(d.label)), xmax)));
      svg.appendChild(pickable(g, d.pick, onPick, d.label));
      return;
    }
    const ly = m.t + ih + 12;
    svg.appendChild(sv("text", { x: cx, y: ly, "text-anchor": "end", class: "axis xlab", style: xstyle, transform: "rotate(-30 " + cx + " " + ly + ")" },
      sv("title", {}, d.label), trunc(short(strip(d.label)), xmax)));
  });
  if (ref != null) {
    const y = m.t + ih - (ref / top) * ih;
    svg.appendChild(sv("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y, class: "ref" }));
    if (refLabel) axisText(svg, m.l + iw, y - 4, refLabel + " " + ref + unit, "end", { class: "axis refText" });
  }
  if (divider) {
    const x = m.l + divider.before * bw;
    svg.appendChild(sv("line", { x1: x, x2: x, y1: m.t - 4, y2: m.t + ih, class: "ref" }));
    axisText(svg, x, m.t - 8, divider.label);
  }
  return svg;
}

/* Heatmap. get(row, col) -> null (no data) | {suppressed:true} | {value, text, tip}. color(value) -> [r,g,b]. */
function Heatmap({ rows, cols, get, color, legend, rowW = 200, cellW = 70, cellH = 26, label = "Heatmap", onPick = null, top = 44, rotateCols = false }) {
  const width = Math.max(rowW + cols.length * cellW + (rotateCols ? 100 : 10), legend ? rowW + 12 + 12 * 14 + 110 : 0), height = top + rows.length * cellH + 46;
  const svg = frame(width, height, label);
  const cs = sharedPrefix(cols), rs = sharedPrefix(rows);                         // drop a phrase most labels share ("School of ")
  cols.forEach((c, j) => {
    const cx = rowW + j * cellW + cellW / 2;
    svg.appendChild(rotateCols ? sv("text", { x: cx, y: top - 8, "text-anchor": "start", class: "axis", transform: "rotate(-55 " + cx + " " + (top - 8) + ")" }, sv("title", {}, c), trunc(cs(c), 22))
      : sv("text", { x: cx, y: top - 10, "text-anchor": "middle", class: "axis" }, sv("title", {}, c), trunc(cs(c), 12)));
  });
  rows.forEach((r, i) => {
    svg.appendChild(sv("text", { x: rowW - 8, y: top + i * cellH + cellH / 2 + 4, "text-anchor": "end", class: "axis" }, sv("title", {}, r), trunc(rs(r), 32)));
    cols.forEach((c, j) => {
      const d = get(r, c), x = rowW + j * cellW, y = top + i * cellH, box = { x: x + 1, y: y + 1, width: cellW - 2, height: cellH - 2, rx: 3 };
      if (!d) {
        svg.appendChild(sv("rect", { ...box, fill: "#F7F9FB", stroke: "#E3E9EF" }));
      } else if (d.suppressed) {
        svg.appendChild(sv("rect", { ...box, fill: "url(#hatch)", stroke: "#B7C0CA", "stroke-dasharray": "3 3", class: "suppressed-cell" },
          sv("title", {}, r + " / " + c + ": not shown (small group, suppressed to protect privacy)")));
        axisText(svg, x + cellW / 2, y + cellH / 2 + 4, "\u{1F512}");
      } else {
        const rgb = color(d.value);
        const delay = "animation-delay:" + (i + j) * 22 + "ms";
        svg.appendChild(pickable(sv("rect", { ...box, fill: css(rgb), class: "a-fade", style: delay }, sv("title", {}, d.tip || r + " / " + c + ": " + d.text)), d.pick, onPick, r + " / " + c));
        svg.appendChild(sv("text", { x: x + cellW / 2, y: y + cellH / 2 + 4, "text-anchor": "middle", class: "cell a-fade", fill: textOn(rgb), style: delay }, d.text));
      }
    });
  });
  if (legend) {
    const ly = top + rows.length * cellH + 14, n = 12, sw = 14;
    axisText(svg, rowW, ly + 11, legend.from, "end");
    for (let i = 0; i < n; i++) svg.appendChild(sv("rect", { x: rowW + 6 + i * sw, y: ly, width: sw, height: 14, fill: css(color(legend.at(i / (n - 1)))) }));
    axisText(svg, rowW + 12 + n * sw, ly + 11, legend.to, "start");
  }
  return svg;
}

/* Line chart. series: [{name, color, points:[[x,y]], markers, dash}]. highlight: {x, y}. */
function LineChart({ series, width = 440, height = 300, xDomain = [0, 1], yDomain = [0, 1], xTicks, yTicks, xLabel = "", yLabel = "", diag = false, highlight = null, label = "Line chart" }) {
  const m = { l: 48, r: 14, t: 14, b: 46 }, iw = width - m.l - m.r, ih = height - m.t - m.b;
  const X = (v) => m.l + ((v - xDomain[0]) / (xDomain[1] - xDomain[0])) * iw, Y = (v) => m.t + ih - ((v - yDomain[0]) / (yDomain[1] - yDomain[0])) * ih;
  const svg = frame(width, height, label);
  const inY = (t) => t >= yDomain[0] - 1e-9 && t <= yDomain[1] + 1e-9, inX = (t) => t >= xDomain[0] - 1e-9 && t <= xDomain[1] + 1e-9;
  (yTicks || []).filter(inY).forEach((t) => { grid(svg, m.l, m.l + iw, Y(t)); axisText(svg, m.l - 6, Y(t) + 3, +t.toFixed(2), "end"); });
  (xTicks || []).filter(inX).forEach((t) => axisText(svg, X(t), m.t + ih + 16, +t.toFixed(2)));
  svg.appendChild(sv("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axisline" }));
  if (diag) svg.appendChild(sv("line", { x1: X(xDomain[0]), y1: Y(yDomain[0]), x2: X(xDomain[1]), y2: Y(yDomain[1]), class: "ref" }));
  series.forEach((s, i) => {
    const color = s.color || SERIES_COLOR[i % SERIES_COLOR.length];
    svg.appendChild(sv("polyline", { points: s.points.map((p) => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" "), fill: "none", stroke: color, "stroke-width": 2.2, "stroke-linejoin": "round", ...(s.dash ? { "stroke-dasharray": s.dash } : { pathLength: 1, class: "a-draw", style: "animation-delay:" + i * 120 + "ms" }) },
      sv("title", {}, s.name)));
    if (!s.dash) svg.appendChild(sv("polyline", { points: s.points.map((p) => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" "), fill: "none", class: "hit-line" }, sv("title", {}, s.name)));
    if (s.markers) s.points.forEach((p, j) => svg.appendChild(sv("g", { class: "hg" }, sv("circle", { cx: X(p[0]), cy: Y(p[1]), r: 13, class: "hit" }, sv("title", {}, s.name + ": " + p[0] + ", " + p[1])),
      sv("circle", { cx: X(p[0]), cy: Y(p[1]), r: 4, fill: color, class: "a-pop dot", style: "animation-delay:" + (300 + j * 60) + "ms" }))));
  });
  if (highlight) svg.appendChild(sv("circle", { cx: X(highlight.x), cy: Y(highlight.y), r: 8, fill: "none", stroke: "#B5675A", "stroke-width": 2.5 }, sv("title", {}, "selected")));
  axisText(svg, m.l + iw / 2, height - 6, xLabel);
  svg.appendChild(sv("text", { x: 12, y: m.t + ih / 2, "text-anchor": "middle", class: "axis", transform: "rotate(-90 12 " + (m.t + ih / 2) + ")" }, yLabel));
  return svg;
}

/* Scatter / bubble chart. points: [{x, y, r, color, tip}]. */
function Scatter({ points, width = 540, height = 330, xDomain, yDomain, xTicks, yTicks, xLabel = "", yLabel = "", xFmt = (v) => v, label = "Scatter chart" }) {
  const m = { l: 48, r: 16, t: 14, b: 46 }, iw = width - m.l - m.r, ih = height - m.t - m.b;
  const X = (v) => m.l + ((v - xDomain[0]) / (xDomain[1] - xDomain[0])) * iw, Y = (v) => m.t + ih - ((v - yDomain[0]) / (yDomain[1] - yDomain[0])) * ih;
  const svg = frame(width, height, label);
  yTicks.filter((t) => t >= yDomain[0] && t <= yDomain[1]).forEach((t) => { grid(svg, m.l, m.l + iw, Y(t)); axisText(svg, m.l - 6, Y(t) + 3, t, "end"); });
  xTicks.filter((t) => t >= xDomain[0] && t <= xDomain[1]).forEach((t) => axisText(svg, X(t), m.t + ih + 16, xFmt(t)));
  svg.appendChild(sv("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axisline" }));
  points.forEach((p, i) => {
    const g = sv("g", { class: "hg" }, sv("circle", { cx: X(p.x).toFixed(1), cy: Y(p.y).toFixed(1), r: (p.r || 5) + 9, class: "hit" }, sv("title", {}, p.tip || "")),
      sv("circle", { cx: X(p.x).toFixed(1), cy: Y(p.y).toFixed(1), r: p.r || 5, fill: p.color || "#1F3A5F", "fill-opacity": 0.62, stroke: "#fff", "stroke-width": 1, class: "a-pop dot", style: "animation-delay:" + Math.min(i, 40) * 14 + "ms" }, sv("title", {}, p.tip || "")));
    if (p.text) g.appendChild(sv("text", { x: X(p.x).toFixed(1), y: (Y(p.y) + 4).toFixed(1), "text-anchor": "middle", class: "cell a-fade", fill: "#fff", style: "animation-delay:" + (300 + i * 80) + "ms", "pointer-events": "none" }, p.text));
    svg.appendChild(g);
  });
  axisText(svg, m.l + iw / 2, height - 6, xLabel);
  svg.appendChild(sv("text", { x: 12, y: m.t + ih / 2, "text-anchor": "middle", class: "axis", transform: "rotate(-90 12 " + (m.t + ih / 2) + ")" }, yLabel));
  return svg;
}

/* Dumbbell chart: for each row, the highest and lowest group's value joined by a line. rows: [{label, a:{v,text}, b:{v,text}, strong}].
   ref: dashed vertical line (overall share). Grey rows = the question's chi-square test is not significant. */
function Dumbbell({ rows, ref = null, width = 640, rowH = 44, label = "Dumbbell chart" }) {
  const l = 190, r = 24, t = 26, iw = width - l - r, height = t + rows.length * rowH + 30, X = (v) => l + (v / 100) * iw;
  const svg = frame(width, height, label);
  [0, 25, 50, 75, 100].forEach((v) => { svg.appendChild(sv("line", { x1: X(v), x2: X(v), y1: t - 6, y2: t + rows.length * rowH, class: "grid" })); axisText(svg, X(v), t + rows.length * rowH + 16, v + "%"); });
  rows.forEach((row, i) => {
    const y = t + i * rowH + rowH / 2, hi = row.a, lo = row.b, color = row.strong ? "#B5675A" : "#9AA8B8", lcolor = row.strong ? "#3F9C8D" : "#C3CCD6", d = "animation-delay:" + i * 90 + "ms";
    svg.appendChild(sv("text", { x: l - 12, y: y + 4, "text-anchor": "end", class: "axis", style: "font-size:12.5px" }, sv("title", {}, row.label), trunc(row.label, 26)));
    svg.appendChild(sv("line", { x1: X(lo.v), x2: X(hi.v), y1: y, y2: y, stroke: row.strong ? "#B7C0CA" : "#DDE3EA", "stroke-width": 4, "stroke-linecap": "round", class: "a-fade", style: d }));
    svg.appendChild(sv("rect", { x: 0, y: y - rowH / 2, width, height: rowH, class: "hit" }, sv("title", {}, row.label + ": " + lo.text + " \u2192 " + hi.text)));
    svg.appendChild(sv("circle", { cx: X(lo.v), cy: y, r: 7, fill: lcolor, class: "a-pop dot", style: d }, sv("title", {}, lo.text)));
    svg.appendChild(sv("circle", { cx: X(hi.v), cy: y, r: 7, fill: color, class: "a-pop dot", style: d }, sv("title", {}, hi.text)));
    svg.appendChild(sv("text", { x: X(hi.v) + (hi.v >= lo.v ? 12 : -12), y: y - 11, "text-anchor": hi.v >= lo.v ? "start" : "end", class: "val a-fade", style: d }, hi.text));
    svg.appendChild(sv("text", { x: X(lo.v) + (hi.v >= lo.v ? -12 : 12), y: y - 11, "text-anchor": hi.v >= lo.v ? "end" : "start", class: "val a-fade", style: d }, lo.text));
  });
  if (ref != null) {
    svg.appendChild(sv("line", { x1: X(ref), x2: X(ref), y1: t - 6, y2: t + rows.length * rowH, class: "ref" }));
    axisText(svg, X(ref), t - 10, "all students " + ref + "%", "middle", { class: "axis refText" });
  }
  return svg;
}

/* Decision tree as a flowchart, root on the left. node: {leaf, question, left_text, right_text, left, right, n, pct}.
   Each box shows how a student gets there (small) and then the next question, or at a leaf the share with a low score. */
function TreeChart(root, { label = "Decision tree" } = {}) {
  const W = 206, H = 46, GX = 54, GY = 12;
  let leaves = 0, depth = 0;
  const count = (n, d) => { depth = Math.max(depth, d); if (n.leaf) leaves++; else { count(n.left, d + 1); count(n.right, d + 1); } };
  count(root, 0);
  const width = (depth + 1) * (W + GX) - GX + 8, height = leaves * (H + GY) + 8, svg = frame(width, height, label);
  svg.setAttribute("class", "chart wide"); svg.setAttribute("style", "width:" + width + "px;max-width:none");
  let row = 0;
  const place = (n, d, cond) => {
    n.d = d; n.cond = cond;
    if (n.leaf) { n.y = 4 + row * (H + GY) + H / 2; row++; return n.y; }
    const a = place(n.left, d + 1, n.question + ": " + n.left_text), b = place(n.right, d + 1, n.question + ": " + n.right_text);
    n.y = (a + b) / 2; return n.y;
  };
  place(root, 0, "All students");
  const edges = [], boxes = [];
  const walk = (n) => {
    const x = 4 + n.d * (W + GX);
    boxes.push([n, x]);
    if (!n.leaf) for (const k of [n.left, n.right]) { const x2 = 4 + k.d * (W + GX); edges.push([x + W, n.y, x2, k.y]); walk(k); }
  };
  walk(root);
  edges.forEach(([x1, y1, x2, y2]) => svg.appendChild(sv("path", { d: "M" + x1 + " " + y1 + " C" + (x1 + GX / 2) + " " + y1 + " " + (x2 - GX / 2) + " " + y2 + " " + x2 + " " + y2, fill: "none", stroke: "#B7C0CA", "stroke-width": 1.6 })));
  boxes.forEach(([n, x]) => {
    const rgb = n.leaf ? riskRgb(n.pct) : null, delay = "animation-delay:" + n.d * 160 + "ms", top = n.y - H / 2;
    svg.appendChild(sv("rect", { x, y: top, width: W, height: H, rx: 9, fill: n.leaf ? css(rgb) : "#FFFFFF", stroke: n.leaf ? "none" : "#B7C0CA", class: "a-fade", style: delay },
      sv("title", {}, n.cond + (n.leaf ? " \u2192 " + n.pct + "% low well-being" + (n.n ? ", about " + n.n + " students" : "") : " \u2192 next: " + n.question))));
    const ink = n.leaf ? textOn(rgb) : "#14233B", sub = n.leaf ? ink : "#5F6B7C";
    svg.appendChild(sv("text", { x: x + 10, y: top + 17, class: "axis a-fade", fill: sub, style: delay + ";fill:" + sub }, trunc(n.cond, 31)));
    svg.appendChild(sv("text", { x: x + 10, y: top + 35, class: "val a-fade", style: delay + ";font-size:12.5px;fill:" + ink }, n.leaf ? n.pct + "% low well-being" + (n.n ? " \u00B7 about " + n.n : "") : trunc(n.question + "?", 28)));
  });
  return svg;
}


/* Dendrogram of the questions: leaves on the right, merge distance runs right to left. node: {name, domain, h, kids}. */
function Dendrogram(root, maxH, { width = 760, rowH = 24, label = "Dendrogram" } = {}) {
  const leaves = [];
  const order = (n) => { if (n.kids) n.kids.forEach(order); else leaves.push(n); };
  order(root);
  const l = 14, r = 190, t = 30, iw = width - l - r, height = t + leaves.length * rowH + 30;
  const X = (h) => l + iw - (h / (maxH || 1)) * iw;
  const svg = frame(width, height, label);
  svg.setAttribute("class", "chart wide"); svg.setAttribute("style", "width:" + width + "px;max-width:100%");
  [0, 0.25, 0.5, 0.75, 1].forEach((v) => { const h0 = v * maxH, x = X(h0);
    svg.appendChild(sv("line", { x1: x, x2: x, y1: t - 6, y2: t + leaves.length * rowH, class: "grid" }));
    axisText(svg, x, t + leaves.length * rowH + 16, (1 - h0).toFixed(2)); });
  axisText(svg, l + iw / 2, height - 4, "distance between questions = 1 \u2212 |Pearson r|; joined from the closest pair outwards");
  let row = 0;
  const place = (n) => { if (!n.kids) { n.y = t + row * rowH + rowH / 2; row++; return n.y; } const a = place(n.kids[0]), b = place(n.kids[1]); n.y = (a + b) / 2; return n.y; };
  place(root);
  const draw = (n, i) => {
    if (!n.kids) {
      svg.appendChild(sv("circle", { cx: X(0), cy: n.y, r: 4.5, fill: DOMAIN_COLOR[n.domain] || "#1F3A5F", class: "a-pop", style: "animation-delay:" + i * 25 + "ms" }, sv("title", {}, n.name + " (" + n.domain + ")")));
      svg.appendChild(sv("text", { x: X(0) + 10, y: n.y + 4, class: "axis", style: "font-size:11px" }, sv("title", {}, n.name + " (" + n.domain + ")"), trunc(n.name, 26)));
      return;
    }
    const [a, b] = n.kids, x = X(n.h);
    const d = "M" + X(a.h) + " " + a.y + "H" + x + "V" + b.y + "H" + X(b.h);
    svg.appendChild(sv("path", { d, fill: "none", stroke: "#8FA0B3", "stroke-width": 1.6, "stroke-linejoin": "round", class: "a-fade", style: "animation-delay:" + Math.round((1 - n.h / (maxH || 1)) * 500) + "ms" },
      sv("title", {}, "joined at |correlation| " + (1 - n.h).toFixed(2))));
    draw(a, i); draw(b, i + 1);
  };
  draw(root, 0);
  return svg;
}

/* FP-tree, root on the left. node: {item, count, kids, more}. Box width shows the count relative to the root. */
function FpTreeChart(root, { label = "FP-tree" } = {}) {
  const W = 176, H = 34, GX = 40, GY = 8;
  let leaves = 0, depth = 0;
  const count = (n, d) => { depth = Math.max(depth, d); if (!n.kids.length) leaves++; else n.kids.forEach((k) => count(k, d + 1)); };
  count(root, 0);
  const width = (depth + 1) * (W + GX) - GX + 8, height = leaves * (H + GY) + 8, svg = frame(width, height, label);
  svg.setAttribute("class", "chart wide"); svg.setAttribute("style", "width:" + width + "px;max-width:none");
  let row = 0;
  const place = (n, d) => { n.d = d; if (!n.kids.length) { n.y = 4 + row * (H + GY) + H / 2; row++; return n.y; } const ys = n.kids.map((k) => place(k, d + 1)); n.y = (ys[0] + ys[ys.length - 1]) / 2; return n.y; };
  place(root, 0);
  const all = [];
  const walk = (n) => { all.push(n); n.kids.forEach((k) => { const x = 4 + n.d * (W + GX), x2 = 4 + k.d * (W + GX);
    svg.appendChild(sv("path", { d: "M" + (x + W) + " " + n.y + " C" + (x + W + GX / 2) + " " + n.y + " " + (x2 - GX / 2) + " " + k.y + " " + x2 + " " + k.y, fill: "none", stroke: "#B7C0CA", "stroke-width": 1.4 })); walk(k); }); };
  walk(root);
  all.forEach((n) => {
    const x = 4 + n.d * (W + GX), top = n.y - H / 2, risk = n.item && n.item.startsWith("RISK"), name = n.item ? n.item : "root (all students)";
    const g = sv("g", { class: "hg" }, sv("rect", { x, y: top, width: W, height: H, rx: 7, fill: "#fff", stroke: risk ? "#B5675A" : "#B7C0CA", "stroke-width": risk ? 1.8 : 1.2, class: "a-fade", style: "animation-delay:" + n.d * 140 + "ms" },
      sv("title", {}, name + ": about " + n.count + " students")));
    g.appendChild(sv("rect", { x: x + 1, y: top + H - 5, width: Math.max(2, (W - 2) * n.count / (root.count || 1)), height: 4, rx: 2, fill: risk ? "#B5675A" : "#2A9D8F", class: "a-fade", style: "animation-delay:" + n.d * 140 + "ms", "pointer-events": "none" }));
    g.appendChild(sv("text", { x: x + 8, y: top + 15, class: "axis a-fade", style: "animation-delay:" + n.d * 140 + "ms;font-size:11.5px;fill:#14233B", "pointer-events": "none" }, trunc(name, 27)));
    g.appendChild(sv("text", { x: x + W - 8, y: top + 15, "text-anchor": "end", class: "val a-fade", style: "animation-delay:" + n.d * 140 + "ms;font-size:11.5px", "pointer-events": "none" }, n.count + (n.more ? " +" : "")));
    svg.appendChild(g);
  });
  return svg;
}
