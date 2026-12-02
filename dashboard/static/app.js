const $ = (s) => document.querySelector(s);
const code = (s) => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>'); // hints are text with `commands`; escape first, then mark the commands
const STATE = { ok: 'OK', warn: 'Warn', fail: 'Fail', off: 'Master offline' };
const METRIC = { saved: 'Notes saved', sessions: 'Sessions', searches: 'Searches' };
const REFRESH_MS = 5 * 60 * 1000;
let data = null, failed = false, metric = 'sessions', picked = 29, zeroOpen = false; // the chosen tab, day and list survive a refresh
const nf = (v) => v.toLocaleString('en-GB');
const day = (iso) => new Date(iso + 'T12:00');

async function load() {
  try {
    const r = await fetch('/api/overview' + location.search, { cache: 'no-store' });
    if (!r.ok) throw new Error(r.status);
    data = await r.json();
    failed = false;
  } catch { failed = true; } // keep the old values; the "Updated" time shows how old they are
  render();
}

function updated() {
  if (!data) return '';
  const at = new Date(data.updated), clock = at.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  const min = Math.round((Date.now() - at) / 6e4);
  return failed ? `<div class="fresh stale">Updated ${clock}, ${min} min ago · refresh failed</div>` : `<div class="fresh">Updated ${clock}</div>`;
}

function render() {
  if (!data) { $('#app').innerHTML = `${views()}<p class="finding">The Dashboard could not read its data. It tries again in 5 min.</p>`; return; }
  const { summary, checks, strip, agents, notes } = data;
  $('#app').innerHTML = `
    ${views()}<div class="main"><div class="titlerow"><span class="pill ${summary.tone}">${esc(summary.label)}</span><h1>${code(summary.finding)}</h1></div>
    <section class="card" aria-labelledby="h-health"><header><h2 id="h-health">Health</h2><span class="aside">${checks.filter((c) => c.state === 'ok').length} of ${checks.length} OK</span></header>
      <div class="health"><div class="checks">${checks.map((c) => `<div class="check ${c.state}"><div class="l">${esc(c.name)}${c.state !== 'ok' ? ` <span class="pill ${c.state}">${STATE[c.state]}</span>` : ''}</div>
        ${c.value == null ? '<div class="v dash">–</div>' : `<div class="v num">${esc(c.value)}</div>`}${c.hint ? `<div class="h">${code(c.hint)}</div>` : ''}</div>`).join('')}</div>
        <div class="strip"><h3>Sync runs, last 7 days <span class="num" id="strip-count"></span></h3><div id="strip"></div>
          <div class="key"><span><i style="background:var(--chart-1)"></i>Today</span><span><i style="background:var(--run-ok)"></i>Run passed</span><span><i style="background:var(--negative)"></i>Run failed</span><span><i style="background:var(--run-none)"></i>No run, laptop off</span></div></div>
      </div></section>
    <section class="card" aria-labelledby="h-use"><header><h2 id="h-use">Agent use</h2><span class="aside">Figures: last 7 days · Bars: last 30 days</span></header>
      <div class="agents">${agentCol('Claude', 'c', agents.claude)}${agentCol('Hermes', 'h', agents.hermes)}</div></section></div>
    <aside class="card side" aria-label="Notes">
      <section aria-labelledby="h-notes"><header><h2 id="h-notes">${notes.count} Notes</h2></header>
        <a class="open graphlink" href="//${location.hostname}:8789/">Open the knowledge graph</a></section>
      <section aria-labelledby="h-recent"><header><h2 id="h-recent">Recent Notes</h2></header>
        <div class="list">${notes.recent.map((n) => noteRow(n)).join('')}</div></section>
      <section aria-labelledby="h-read"><header><h2 id="h-read">Most read</h2><button class="textbtn" id="zero-btn" aria-expanded="${zeroOpen}">${notes.zero.length} with 0 Reads</button></header>
        <div class="list">${notes.most_read.map((n) => noteRow(n, `${n.reads} ${n.reads > 1 ? 'Reads' : 'Read'}`)).join('') || '<p class="offline">No Note was read in the last 30 days.</p>'}</div>
        ${claudeReadsLine(notes.claude_reads)}
        <div class="zero" id="zero" ${zeroOpen ? '' : 'hidden'}>Not read in 30 days: ${notes.zero.map((n) => `<button data-note="${esc(n.name)}">${esc(n.title)}</button>`).join('')}</div></section>
    </aside>`;
  drawStrip(strip);
  charts();
  document.querySelectorAll('button.fig').forEach((b) => b.onclick = () => { metric = b.dataset.m; charts(); });
  $('#zero-btn').onclick = (e) => { zeroOpen = $('#zero').hidden; $('#zero').hidden = !zeroOpen; e.target.setAttribute('aria-expanded', zeroOpen); };
  if (data.fixtures && new URLSearchParams(location.search).get('bar') !== '0') { // bar=0 hides the switch, so a layout check sees only the page
    $('#proto').hidden = false;
    $('#scen').value = new URLSearchParams(location.search).get('scenario') || 'mixed';
  }
}

const AGENT = { claude: 'Claude', hermes: 'Hermes' };
const noteRow = (n, right) => `<button data-note="${esc(n.name)}"><span class="t">${esc(n.title)}</span><span class="s">${AGENT[n.agent]} · ${day(n.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</span>${right ? `<span class="n num">${right}</span>` : ''}</button>`;
const minutes = (iso) => Math.max(1, Math.round((Date.now() - new Date(iso)) / 6e4));

function claudeReadsLine(c) {
  if (!c.known) return `<p class="offline">${c.offline ? 'Master offline. Claude Reads are not counted.' : 'Claude Reads are not counted yet.'}</p>`;
  return c.offline && c.as_of ? `<p class="offline">Master offline. Claude Reads are from ${minutes(c.as_of)} min ago.</p>` : '';
}

async function openNote(name) {
  const dlg = $('#reader');
  try {
    const r = await fetch('/api/note?name=' + encodeURIComponent(name), { cache: 'no-store' });
    if (!r.ok) throw new Error(r.status);
    const n = await r.json();
    $('#r-title').textContent = n.title;
    $('#r-meta').textContent = `Saved by ${AGENT[n.agent]}, ${day(n.date).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}${n.topics ? ' · ' + n.topics : ''}`;
    $('#r-body').innerHTML = markdown(n.body);
  } catch {
    $('#r-title').textContent = 'The Note did not open';
    $('#r-meta').textContent = '';
    $('#r-body').textContent = 'The Dashboard could not read this Note. It may have been removed. Try again after the next refresh.';
  }
  if (!dlg.open) dlg.showModal();
}
document.addEventListener('click', (e) => { const b = e.target.closest('[data-note]'); if (b) openNote(b.dataset.note); });

function agentCol(name, key, a) {
  const w = a.week, val = (v, f = nf) => v == null ? '<div class="v dash">–</div>' : `<div class="v">${f(v)}</div>`;
  const fig = (m, label, v) => m ? `<button class="fig" data-m="${m}" aria-pressed="${m === metric}"><div class="l">${label}</div>${v}</button>` : `<div class="fig"><div class="l">${label}</div>${v}</div>`;
  return `<div class="agent"><h3>${name}${w.saved === 0 ? ' <span class="pill warn">Warn</span>' : ''}</h3>
    <div class="figs">${fig('saved', 'Notes saved', val(w.saved))}${fig('sessions', 'Sessions', val(w.sessions))}${fig(null, 'Save rate', val(w.rate, (v) => Math.round(v * 100) + '%'))}${fig('searches', 'Searches', val(w.searches, (v) => '~' + nf(v)))}</div>
    ${w.saved === 0 ? '<p class="nudge">No Notes saved this week. Run <code>/brain-save</code> after you solve a problem.</p>' : ''}
    ${a.offline && a.searches == null ? '<p class="offline">Master offline. Claude searches are read from the laptop, so this week has no total.</p>' : ''}
    ${a.offline && a.as_of ? `<p class="offline">Master offline. Claude searches are from ${Math.max(1, Math.round((Date.now() - new Date(a.as_of)) / 6e4))} min ago.</p>` : ''}
    <div class="readout" id="ro-${key}"></div><div class="bars" id="bars-${key}"></div></div>`;
}

// Tap or click a bar: the day is picked in both columns, and the readout above each chart says its value. There is no hover.
function charts() {
  const A = data.agents, last = A.days.length - 1, xAt = [1, 8, 15, 22, 29];
  const labels = A.days.map((d, i) => i === last ? 'Today' : day(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }));
  document.querySelectorAll('button.fig').forEach((b) => b.setAttribute('aria-pressed', b.dataset.m === metric));
  for (const [key, a] of [['c', A.claude], ['h', A.hermes]]) {
    const el = $(`#bars-${key}`), series = a[metric];
    if (series == null) { el.innerHTML = ''; $(`#ro-${key}`).textContent = `${METRIC[metric]}: not known (Master offline)`; continue; }
    Charts.bars(el, { labels, values: series, highlight: picked, height: 150, xAt });
    $(`#ro-${key}`).innerHTML = `${METRIC[metric]}, <b>${picked === last ? 'today' : day(A.days[picked]).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}</b>: <b class="num">${metric === 'searches' ? '~' : ''}${series[picked]}</b>`;
    el.onclick = (e) => {
      const rects = [...el.querySelectorAll('rect')].filter((r) => r.querySelector('title'));
      const i = rects.findIndex((r) => { const b = r.getBoundingClientRect(), band = b.width / 0.62; return e.clientX >= b.left - (band - b.width) / 2 && e.clientX <= b.right + (band - b.width) / 2; });
      if (i >= 0) { picked = i; charts(); }
    };
  }
}

// The signature element: one row per day, one cell per 15-minute run.
function drawStrip(strip) {
  const el = $('#strip'), W = el.clientWidth, labW = 40, rowH = 14, gap = 4, cw = (W - labW) / 96, last = strip.runs.length - 1;
  const all = strip.runs.flat(), fails = all.filter((v) => v === 'fail').length;
  $('#strip-count').textContent = `${all.filter((v) => v === 'ok' || v === 'fail').length} runs · ${fails} failed`;
  const weekday = (iso) => new Date(iso + 'T12:00').toLocaleDateString('en-GB', { weekday: 'short' });
  let s = `<svg width="${W}" height="${strip.runs.length * (rowH + gap) + 18}" role="img" aria-label="Sync runs for the last 7 days: ${fails} failed">`;
  strip.runs.forEach((row, d) => {
    const y = d * (rowH + gap);
    s += `<text x="0" y="${y + 11}" font-size="12" fill="var(--muted)">${d === last ? 'Today' : weekday(strip.days[d])}</text>`;
    row.forEach((v, i) => {
      if (!v) return;
      const fill = v === 'fail' ? 'var(--negative)' : v === 'none' ? 'var(--run-none)' : d === last ? 'var(--chart-1)' : 'var(--run-ok)';
      s += `<rect x="${(labW + i * cw).toFixed(2)}" y="${y}" width="${Math.max(1, cw - 1).toFixed(2)}" height="${rowH}" fill="${fill}"><title>${weekday(strip.days[d])} ${String(i >> 2).padStart(2, '0')}:${String(i % 4 * 15).padStart(2, '0')} · ${v === 'fail' ? 'failed' : v === 'none' ? 'no run' : 'passed'}</title></rect>`;
    });
  });
  [0, 6, 12, 18].forEach((h) => s += `<text x="${labW + h * 4 * cw}" y="${strip.runs.length * (rowH + gap) + 12}" font-size="12" fill="var(--muted)">${String(h).padStart(2, '0')}:00</text>`);
  el.innerHTML = s + '</svg>';
}
let resizing; addEventListener('resize', () => { clearTimeout(resizing); resizing = setTimeout(() => { data && drawStrip(data.strip); }, 150); }); // the strip draws at pixel width

// The rail: the name, the Graph site and the age of the data. The scenario of fixture mode stays in the address.
const views = () => `<nav class="rail" aria-label="Views"><span class="brand">Agent Brain</span><a href="/" aria-current="page">Overview</a><a href="//${location.hostname}:8789/">Graph</a>${updated()}</nav>`;

$('#scen').onchange = (e) => { const u = new URL(location); u.searchParams.set('scenario', e.target.value); history.replaceState(null, '', u); load(); };
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') load(); });
setInterval(() => { if (document.visibilityState === 'visible') load(); }, REFRESH_MS);
load();
