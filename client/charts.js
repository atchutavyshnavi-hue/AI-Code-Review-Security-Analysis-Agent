// Small chart components for the dashboard (Milestone 4).
// Bars are HTML, the donut is SVG. No chart library, so the portal works offline.
// Every mark carries a hover tooltip (data-tip); numbers are always shown as text too,
// so colour never carries meaning on its own.

const Charts = (() => {
  const SVG = "http://www.w3.org/2000/svg";

  function el(tag, className = "", text = null) {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text !== null) n.textContent = text;
    return n;
  }

  // ---------- tooltip ----------
  const tip = el("div", "viz-tip");
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.addEventListener("DOMContentLoaded", () => document.body.append(tip));
  document.addEventListener("mouseover", (e) => {
    const target = e.target.closest("[data-tip]");
    if (!target) { tip.hidden = true; return; }
    tip.textContent = target.dataset.tip;
    tip.hidden = false;
  });
  document.addEventListener("mousemove", (e) => {
    if (tip.hidden) return;
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > window.innerWidth - 8) x = e.clientX - w - pad;
    if (y + h > window.innerHeight - 8) y = e.clientY - h - pad;
    tip.style.left = `${x}px`;
    tip.style.top = `${y}px`;
  });

  const pct = (v) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);

  function card(title, subtitle) {
    const c = el("div", "viz-card");
    c.append(el("h4", "viz-title", title));
    if (subtitle) c.append(el("p", "viz-sub", subtitle));
    return c;
  }

  function legend(items) {
    const l = el("div", "viz-legend");
    for (const it of items) {
      const k = el("span", "viz-key");
      const sw = el("span", "viz-swatch");
      sw.style.background = it.color;
      k.append(sw, document.createTextNode(it.value !== undefined ? `${it.label} ${it.value}` : it.label));
      l.append(k);
    }
    return l;
  }

  // ---------- donut (part of a whole, at most 6 parts) ----------
  function donut(segments, { centerValue, centerLabel } = {}) {
    const wrap = el("div", "viz-donut");
    const total = segments.reduce((s, x) => s + x.value, 0);
    const size = 132, r = 52, stroke = 16, c = 2 * Math.PI * r;
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
    svg.setAttribute("width", size);
    svg.setAttribute("height", size);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", segments.map((s) => `${s.label} ${s.value}`).join(", "));
    const track = document.createElementNS(SVG, "circle");
    Object.entries({ cx: size / 2, cy: size / 2, r, fill: "none", stroke: "var(--viz-track)", "stroke-width": stroke })
      .forEach(([k, v]) => track.setAttribute(k, v));
    svg.append(track);
    const shown = segments.filter((s) => s.value > 0);
    const gap = shown.length > 1 ? 2 : 0; // 2px surface gap between segments
    let offset = 0;
    for (const s of shown) {
      const len = (s.value / total) * c;
      const arc = document.createElementNS(SVG, "circle");
      Object.entries({
        cx: size / 2, cy: size / 2, r, fill: "none", stroke: s.color, "stroke-width": stroke,
        "stroke-dasharray": `${Math.max(len - gap, 0.5)} ${c}`, "stroke-dashoffset": -offset,
        transform: `rotate(-90 ${size / 2} ${size / 2})`,
      }).forEach(([k, v]) => arc.setAttribute(k, v));
      arc.dataset.tip = `${s.label}: ${s.value} of ${total} (${Math.round((s.value / total) * 100)}%)`;
      arc.classList.add("viz-hit");
      svg.append(arc);
      offset += len;
    }
    const center = el("div", "viz-donut-center");
    center.append(el("div", "viz-donut-value", centerValue ?? String(total)), el("div", "viz-donut-label", centerLabel ?? "total"));
    const ring = el("div", "viz-donut-ring");
    ring.append(svg, center);
    wrap.append(ring, legend(segments.map((s) => ({ label: s.label, value: s.value, color: s.color }))));
    return wrap;
  }

  // ---------- horizontal bars (one series) ----------
  // rows: [{label, value, color?, tip?}]
  function hbars(rows, { max, format = String, color = "var(--series-1)", empty = "Nothing to show.", labelWidth } = {}) {
    const list = el("div", "viz-bars");
    if (labelWidth) list.style.setProperty("--viz-label-w", labelWidth);
    if (!rows.length) { list.append(el("p", "viz-empty", empty)); return list; }
    const top = max ?? Math.max(...rows.map((r) => r.value), 1);
    for (const r of rows) {
      const row = el("div", "viz-row");
      row.dataset.tip = r.tip || `${r.label}: ${format(r.value)}`;
      const track = el("div", "viz-track");
      const bar = el("div", "viz-bar");
      bar.style.width = `${top ? (r.value / top) * 100 : 0}%`;
      bar.style.background = r.color || color;
      if (r.value > 0) bar.style.minWidth = "3px";
      track.append(bar);
      row.append(el("span", "viz-label", r.label), track, el("span", "viz-value", format(r.value)));
      list.append(row);
    }
    return list;
  }

  // ---------- grouped bars (2 to 3 series per group) ----------
  // groups: [{label, values: [number|null, ...]}], series: [{name, color}]
  function grouped(groups, series, { max = 1, format = pct } = {}) {
    const wrap = el("div", "viz-grouped");
    for (const g of groups) {
      const block = el("div", "viz-group");
      block.append(el("div", "viz-group-label", g.label));
      g.values.forEach((v, i) => {
        const row = el("div", "viz-row compact");
        row.dataset.tip = `${g.label} · ${series[i].name}: ${format(v)}`;
        const track = el("div", "viz-track");
        const bar = el("div", "viz-bar");
        bar.style.width = `${v ? Math.min(v / max, 1) * 100 : 0}%`;
        bar.style.background = series[i].color;
        if (v > 0) bar.style.minWidth = "3px";
        track.append(bar);
        row.append(el("span", "viz-label quiet", series[i].name), track, el("span", "viz-value", format(v)));
        block.append(row);
      });
      wrap.append(block);
    }
    return wrap;
  }

  // ---------- stacked bars (parts that add up to a whole per row) ----------
  // rows: [{label, parts: [{name, value, color}]}]
  function stacked(rows, { max } = {}) {
    const list = el("div", "viz-bars");
    const top = max ?? Math.max(...rows.map((r) => r.parts.reduce((s, p) => s + p.value, 0)), 1);
    for (const r of rows) {
      const total = r.parts.reduce((s, p) => s + p.value, 0);
      const row = el("div", "viz-row");
      const track = el("div", "viz-track stacked");
      for (const p of r.parts) {
        if (!p.value) continue;
        const seg = el("div", "viz-bar seg");
        seg.style.width = `${(p.value / top) * 100}%`;
        seg.style.background = p.color;
        seg.dataset.tip = `${r.label} · ${p.name}: ${p.value} of ${total}`;
        track.append(seg);
      }
      row.append(el("span", "viz-label", r.label), track, el("span", "viz-value", `${r.parts[0].value}/${total}`));
      list.append(row);
    }
    return list;
  }

  // ---------- stat tiles ----------
  function tiles(items) {
    const row = el("div", "viz-tiles");
    for (const it of items) {
      const t = el("div", "viz-tile");
      if (it.tip) t.dataset.tip = it.tip;
      t.append(el("div", "viz-tile-value", it.value), el("div", "viz-tile-label", it.label));
      row.append(t);
    }
    return row;
  }

  return { card, legend, donut, hbars, grouped, stacked, tiles, pct };
})();
