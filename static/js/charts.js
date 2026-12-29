// Every number comes from the page's JSON, which the server made from saved records.
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const small = (unit, v) => (v === null ? 'No data' : unit === 'min' ? (v >= 60 ? `${Math.floor(v / 60)}h ${v % 60}m` : `${v} min`)
  : /^[^\w]$/.test(unit) ? unit + v.toLocaleString() : `${v.toLocaleString()}${unit ? ' ' + unit : ''}`);
const drawn = [];
function draw(canvas) {
  const data = dayline.json(canvas.dataset.chart), kind = canvas.dataset.kind || 'bar';
  const ink = css('--soft'), line = css('--line'), color = css('--chart');
  const series = data.series || [{ name: data.name, values: data.values }];
  const axis = (value) => ({
    beginAtZero: true, max: value ? data.max : undefined, border: { display: false },
    grid: { color: value ? line : 'transparent', drawTicks: false },
    ticks: { color: ink, padding: 8, maxTicksLimit: value ? 5 : 12, maxRotation: 0, precision: 0, font: { family: 'Plus Jakarta Sans', size: 12 } } });
  const goal = data.goal ? [{ type: 'line', label: 'Goal', data: data.labels.map(() => data.goal), borderColor: css('--warn'), borderWidth: 1.5, borderDash: [5, 4], pointRadius: 0 }] : [];
  return new Chart(canvas, {
    type: kind,
    data: { labels: data.labels, datasets: [...series.map((s, n) => ({
      label: s.name, data: s.values, backgroundColor: n ? css('--amber') : color, borderColor: n ? css('--amber') : color,
      borderRadius: 4, borderSkipped: 'start', maxBarThickness: 26, borderWidth: kind === 'line' ? 2 : 0, tension: .25,
      pointRadius: 4, pointHoverRadius: 6, spanGaps: true })), ...goal] },
    options: {
      indexAxis: data.flat ? 'y' : 'x', maintainAspectRatio: false, animation: document.documentElement.dataset.motion === 'off' ? false : { duration: 300 },
      interaction: { mode: 'index', axis: data.flat ? 'y' : 'x', intersect: false },
      scales: { x: axis(data.flat), y: axis(!data.flat) },
      plugins: {
        legend: { display: series.length + goal.length > 1, position: 'bottom', labels: { color: ink, boxWidth: 12, boxHeight: 12 } },
        tooltip: { backgroundColor: '#263B29', padding: 10, cornerRadius: 10, displayColors: false,
          callbacks: { label: (c) => `${c.dataset.label}: ${small(data.unit || '', c.raw)}` } } },
    },
  });
}
for (const canvas of document.querySelectorAll('[data-chart]')) {
  drawn.push(draw(canvas));
  // The same numbers as a table, for screen readers and for anyone who prefers one.
  const data = dayline.json(canvas.dataset.chart), series = data.series || [{ name: data.name, values: data.values }];
  const details = document.createElement('details');
  details.className = 'mt-2 no-print';
  details.innerHTML = '<summary class="text-soft text-[.8125rem] link w-fit">Show as a table</summary><div class="scroll-x max-h-72 overflow-y-auto"><table class="data-table"><thead><tr><th></th></tr></thead><tbody></tbody></table></div>';
  const cell = (tag, text) => { const c = document.createElement(tag); c.textContent = text; return c; };
  series.forEach((s) => details.querySelector('thead tr').append(cell('th', s.name)));
  data.labels.forEach((label, n) => {
    const row = document.createElement('tr');
    row.append(cell('td', label), ...series.map((s) => cell('td', small(data.unit || '', s.values[n]))));
    details.querySelector('tbody').append(row);
  });
  canvas.parentElement.after(details);
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
  drawn.splice(0).forEach((c) => { const canvas = c.canvas; c.destroy(); drawn.push(draw(canvas)); });
});
