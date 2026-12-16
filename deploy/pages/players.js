"use strict";

const panel = document.querySelector("#daily");
const picker = panel.querySelector("#exports");
const metric = panel.querySelector("#metric");
const plot = panel.querySelector("#plot");
const cursor = panel.querySelector("#cursor");
const error = panel.querySelector("#daily-error");
const dayMs = 86400000;
// SteamDB app 2820350 daily Users and Average Users, aligned to public openings (UTC).
const betas = [
  { name: "Jun 2024", start: "2024-06-25",
    peaks: [602, 637, 564, 591, 518, 468, 432, 369, 368, 367, 381, 337, 317, 390, 431, 352, 358, 322, 329, 261, 217],
    averages: [422, 455, 394, 360, 402, 338, 282, 248, 245, 255, 225, 251, 227, 201, 335, 262, 216, 217, 230, 185, 138],
    color: "#ffcc42" },
  { name: "Nov 2024", start: "2024-11-07",
    peaks: [434, 385, 366, 304, 233, 297, 369, 253, 255, 256, 231, 188],
    averages: [225, 276, 251, 217, 169, 150, 220, 177, 171, 182, 158, 106],
    color: "#7bdcff" },
  { name: "Apr 2025", start: "2025-04-17",
    peaks: [598, 387, 372, 308, 282, 241, 208, 200, 222, 231, 188, 174],
    averages: [399, 333, 310, 259, 228, 175, 166, 148, 160, 173, 154, 107],
    color: "#ff938e" }
];
const measure = panel.querySelector("#measure");
const reset = panel.querySelector("#reset");
const days = Math.max(...betas.map(b => b.peaks.length));
cursor.max = days;
panel.hidden = false;

// SteamDB exports use UTC. Group by calendar date, keeping missing days distinct
// from measured zeroes. Never interpolate between nonconsecutive observations.
function readExport(text, peaks) {
  const lines = text.trim().split(/\r?\n/);
  const separator = lines[0].includes("\t") ? "\t" : lines[0].includes(";") ? ";" : ",";
  function fields(line) {
    const values = [];
    let quoted = false, value = "";
    for (const c of line) {
      if (c === '"') quoted = !quoted;
      else if (c === separator && !quoted) {
        values.push(value.trim());
        value = "";
      } else value += c;
    }
    if (quoted) throw new Error("Check the quotation marks in the CSV.");
    return [...values, value.trim()];
  }
  const header = fields(lines.shift()).map(v => v.toLowerCase().replace(/[^a-z]/g, ""));
  const dateColumn = header.findIndex(v => /^(date|datetime|timestamp|time)(utc)?$/.test(v));
  const countColumn = header.findIndex(v => /^(players|peakplayers|concurrentplayers|playercount|users)$/.test(v));
  if (dateColumn < 0 || countColumn < 0) throw new Error("Expected DateTime and Users or Players columns.");
  for (const line of lines) {
    if (!line.trim()) continue;
    const row = fields(line);
    const date = row[dateColumn];
    const raw = row[countColumn];
    if (!raw || raw === "-" || raw === "null") continue;
    if (!/^\d{4}-\d\d-\d\d(?:[ T]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z| UTC)?)?$/.test(date) ||
        !/^\d+$/.test(raw) || !Number.isSafeInteger(Number(raw))) {
      throw new Error("Use UTC dates like 2024-06-25 and whole player counts.");
    }
    const key = date.slice(0, 10);
    peaks.set(key, Math.max(peaks.get(key) ?? 0, Number(raw)));
  }
}

function dayKey(beta, i) {
  return new Date(Date.parse(beta.start) + i * dayMs).toISOString().slice(0, 10);
}

function plotInset() {
  return metric.value === "0" ? 36 : 48;
}

function draw() {
  for (const b of betas) b.counts = b.imported ?? b[measure.value];
  const base = Number(metric.value) - 1;
  const percent = base >= 0;
  const series = betas.map(b => b.counts.map(n =>
    n == null || !percent ? n : b.counts[base] ? 100 * n / b.counts[base] : null));
  const maximum = Math.max(percent ? 100 : 1, ...series.flat().filter(Number.isFinite));
  const interval = maximum > 200 ? 50 : 5;
  const step = Math.ceil(maximum / (4 * interval)) * interval;
  const width = plot.clientWidth;
  const left = plotInset();
  const x = i => left + i * (width - left - 12) / (days - 1);
  const y = n => 216 - 200 * n / (4 * step);
  const index = Number(cursor.value) - 1;
  const svg = ['<svg role="img" aria-label="Daily ' + measure.selectedOptions[0].textContent + ' by day of beta" viewBox="0 0 ' + width + ' 250">'];
  for (let i = 0; i <= 4; i++) {
    const level = y(i * step);
    svg.push('<path stroke="#375367" d="M' + left + ' ' + level + 'H' + x(days - 1) + '"/>',
      '<text y="' + (level + 5) + '">' + i * step + (percent ? "%" : "") + '</text>');
  }
  for (let i = 0; i < days; i += width < 500 ? 5 : 2) {
    svg.push('<text text-anchor="middle" x="' + x(i) + '" y="241">' + (i + 1) + '</text>');
  }
  svg.push('<path stroke="#fff" stroke-dasharray="3 3" d="M' + x(index) + ' 8V221"/>');
  const labels = [];
  betas.forEach((b, j) => {
    const points = series[j];
    let path = "", dots = "";
    points.forEach((n, i) => {
      if (n == null) return;
      const partial = i === b.peaks.length - 1 || (i === 0 && b.start !== "2025-04-17");
      path += (points[i-1] == null ? "M" : "L") + x(i) + " " + y(n);
      dots += '<circle cx="' + x(i) + '" cy="' + y(n) + '" r="' + (index === i ? 5 : 3) +
        '" fill="' + (partial ? "#0b1e2e" : b.color) + '"/>';
    });
    svg.push('<g fill="none" stroke="' + b.color + '" stroke-width="2"><path d="' + path + '"/>' + dots + '</g>');
    const n = points[index];
    const label = index >= b.peaks.length ? "Ended" : b.counts[index] == null ? "No data" :
      n == null ? "No baseline" : Math.round(n) + (percent ? "%" : "");
    labels.push('<div style="color:' + b.color + '">' + b.name + '<strong>' + label + '</strong>' +
      (index < b.peaks.length ? '<small>' + dayKey(b, index) + '</small>' : '') + '</div>');
  });
  plot.innerHTML = svg.join("") + "</svg>";
  panel.querySelector("#chosen").textContent = "Day " + cursor.value;
  panel.querySelector("#values").innerHTML = labels.join("");
}

picker.onchange = async () => {
  if (!picker.files.length) return;
  picker.disabled = true;
  reset.disabled = true;
  error.textContent = "";
  try {
    const peaks = new Map();
    for (const file of picker.files) readExport(await file.text(), peaks);
    const imported = betas.map(b => {
      const counts = Array.from({ length: b.peaks.length }, (_, i) => peaks.get(dayKey(b, i)));
      if (!counts.some((n, i) => n != null && counts[i-1] != null)) {
        throw new Error("Missing daily coverage for " + b.name + ". Select all three tests together.");
      }
      return counts;
    });
    betas.forEach((b, i) => b.imported = imported[i]);
    measure.value = "peaks";
    measure.disabled = true;
    reset.hidden = false;
    panel.querySelector("details").open = false;
    draw();
  } catch (err) {
    error.textContent = err.message;
  } finally {
    reset.disabled = picker.disabled = false;
    picker.value = "";
  }
};
reset.onclick = () => {
  for (const b of betas) delete b.imported;
  measure.disabled = false;
  reset.hidden = true;
  error.textContent = "";
  draw();
};
cursor.oninput = metric.onchange = measure.onchange = draw;
draw();
plot.onclick = event => {
  const left = plotInset();
  const offset = event.clientX - plot.getBoundingClientRect().left - left;
  cursor.value = 1 + Math.round(offset * (days - 1) / (plot.clientWidth - left - 12));
  draw();
};
window.addEventListener("resize", draw);
