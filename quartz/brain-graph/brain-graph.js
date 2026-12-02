// The Brain graph: Notes and topics as dots, a topic list on the left, a click on a topic zooms to its Notes.
// Quartz loads this file on every page (bin/brain-site adds the tags). It reads /static/contentIndex.json, which Quartz writes.
// The graph canvas is built once and moved into each new page, so the layout and the zoom stay when you open a Note.
// View rule: the graph fits itself once, when the box first has a size. After that only a click on a topic,
// "Whole brain" or the empty background moves the view. Wheel, drag and pinch belong to the user and are never undone.
(() => {
  if (window.__brain) return;
  const B = window.__brain = { fg: null, host: null, box: null, data: null, focus: null, hover: null, showAll: false, fitted: false, on: null };
  const MAJOR = 14; // topics listed before "Show all"
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim();
  let C = {};
  const colours = () => { C = { note: css('darkgray'), topic: css('tertiary'), cur: css('secondary'), line: css('gray'), text: css('dark'), halo: css('light') }; };
  const slugNow = () => document.body.dataset.slug || '';
  // Radius in graph units, but never smaller on screen than 4 px (topic) or 2.5 px (Note), so the whole-brain view stays readable.
  const radius = (n, k) => Math.max(n.topic ? 2.5 + Math.sqrt(n.count) * 1.1 : 2.4, (n.topic ? 4 : 2.5) / k);

  async function load() {
    const idx = await (await fetch('/static/contentIndex.json')).json();
    const all = Object.values(idx).filter((e) => e.filePath && !e.slug.startsWith('tags/') && e.slug !== 'index' && (e.tags || []).length);
    const count = {}; all.forEach((n) => n.tags.forEach((t) => (count[t] = (count[t] || 0) + 1)));
    // A Note that shares no topic has no line: nothing pulls it back, it drifts far out and the fit shrinks the whole graph.
    const notes = all.filter((n) => n.tags.some((t) => count[t] > 1));
    const topics = Object.keys(count).filter((t) => count[t] > 1);  // a topic in one Note links nothing
    const nodes = [...notes.map((n) => ({ id: n.slug, note: true, label: n.title })), ...topics.map((t) => ({ id: 'tag:' + t, topic: t, count: count[t], label: t }))];
    const links = notes.flatMap((n) => n.tags.filter((t) => count[t] > 1).map((t) => ({ source: n.slug, target: 'tag:' + t })));
    const nbr = {}; links.forEach((l) => { (nbr[l.source] ||= new Set()).add(l.target); (nbr[l.target] ||= new Set()).add(l.source); });
    B.data = { nodes, links, nbr, notes: Object.fromEntries(notes.map((n) => [n.slug, n])), topics: topics.sort((a, b) => count[b] - count[a] || a.localeCompare(b)), count };
  }

  // The ids drawn at full strength: the hovered dot and its neighbours, else the focused topic and its Notes, else all (null).
  const lit = () => {
    const key = B.hover || (B.focus && 'tag:' + B.focus);
    return key ? new Set([key, ...(B.data.nbr[key] || [])]) : null;
  };

  function build() {
    const d = B.data;
    B.host = document.createElement('div'); B.host.style.cssText = 'position:absolute;inset:0';
    // warmupTicks: the layout is computed before the first frame, so the first fit is final and nothing jumps afterwards.
    B.fg = ForceGraph()(B.host).graphData({ nodes: d.nodes, links: d.links }).nodeId('id').backgroundColor('rgba(0,0,0,0)')
      .warmupTicks(300)
      .linkColor(() => C.line).linkWidth(0.6)
      .onRenderFramePre(() => { B.on = lit(); })  // one set per frame, not one per dot
      .nodeCanvasObject((n, ctx, k) => {
        const on = B.on, dim = on && !on.has(n.id), cur = n.id === slugNow(), R = radius(n, k);
        ctx.globalAlpha = dim ? 0.12 : 1;
        ctx.beginPath(); ctx.arc(n.x, n.y, R, 0, 2 * Math.PI);
        ctx.fillStyle = n.topic ? C.topic : cur ? C.cur : C.note; ctx.fill();
        if (cur) { ctx.lineWidth = 1.5 / k; ctx.strokeStyle = C.cur; ctx.beginPath(); ctx.arc(n.x, n.y, R + 3 / k, 0, 2 * Math.PI); ctx.stroke(); }
        // labels: the hovered and the open Note, the lit Notes once zoomed a little, the common topics, and every dot when zoomed in
        const label = !dim && (n.id === B.hover || cur || (on && n.note && k > 0.8) || (n.topic && (n.count >= 4 || on)) || k > 3);
        if (label) {
          const txt = n.label.length > 34 ? n.label.slice(0, 32) + '…' : n.label, s = 1 / k;  // 11 px on screen at every zoom
          ctx.font = `${n.topic ? 600 : 400} ${11 * s}px sans-serif`; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
          ctx.lineWidth = 3 * s; ctx.strokeStyle = C.halo; ctx.strokeText(txt, n.x + R + 3 * s, n.y);
          ctx.fillStyle = C.text; ctx.fillText(txt, n.x + R + 3 * s, n.y);
        }
        ctx.globalAlpha = 1;
      })
      .nodePointerAreaPaint((n, color, ctx, k) => { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(n.x, n.y, radius(n, k) + 4 / k, 0, 2 * Math.PI); ctx.fill(); })
      .linkVisibility((l) => !B.on || (B.on.has(l.source.id) && B.on.has(l.target.id)))
      .onNodeHover((n) => { B.hover = n ? n.id : null; B.host.style.cursor = n ? 'pointer' : 'grab'; })
      .onNodeClick((n) => (n.topic ? focus(n.topic) : open(n.id)))
      .onBackgroundClick(() => B.focus && focus(null));
    B.fg.d3Force('charge').strength(-40); B.fg.d3Force('link').distance(30);
  }

  const open = (slug) => { const u = new URL('/' + slug, location.origin); window.spaNavigate ? window.spaNavigate(u) : (location.href = u); };
  const fit = (ms) => {
    if (!B.focus) return B.fg.zoomToFit(ms, 50);
    const on = new Set([...(B.data.nbr['tag:' + B.focus] || []), 'tag:' + B.focus]);
    B.fg.zoomToFit(ms, 70, (n) => on.has(n.id));
  };
  // Every size change sets the canvas size. Only the first size change with a real size fits the view.
  // force-graph applies the size, places the dots and runs the warmup over its next updates, and its "engine stopped"
  // event can come before the warmup. A fit too early frames the start positions (most dots end up outside the box),
  // or does nothing (zoom() stays null, then the wheel computes NaN). So the first fit checks its own result instead:
  // each frame it reads the outer edges of the layout and fits again when they changed, until they stay the same for
  // 20 frames (at most 10 s). If the view differs from its own last fit, the user zoomed or panned: it stops at once.
  const firstFit = () => {
    if (B.fitted || !B.sized) return;
    B.fitted = true;
    // A view is valid when zoom and centre are numbers. A fit before force-graph is ready leaves null or NaN in them.
    const view = () => { const c = B.fg.centerAt(), z = B.fg.zoom(); return { z, x: c.x, y: c.y, ok: [z, c.x, c.y].every(Number.isFinite) }; };
    let edges = null, same = 0, frames = 0, mine = null;
    const go = () => {
      const v = view();
      if (mine && mine.ok && (v.z !== mine.z || v.x !== mine.x || v.y !== mine.y)) return;  // the user moved the view
      const b = B.fg.getGraphBbox(), now = b && [b.x[0], b.x[1], b.y[0], b.y[1]].map(Math.round).join();
      // fit again when the edges moved, or when the last fit came too early to take effect
      if (now && (now !== edges || !v.ok)) { fit(0); edges = now; same = 0; mine = view(); } else if (now) same++;
      if (same < 20 && frames++ < 600) requestAnimationFrame(go);
    };
    requestAnimationFrame(go);
  };
  const resize = () => {
    const w = B.box.clientWidth, h = B.box.clientHeight;
    if (!w || !h) return;
    B.fg.width(w).height(h);
    B.sized = true;
    firstFit();
  };
  function focus(topic) {
    B.focus = topic && topic !== B.focus ? topic : null;
    fit(800);
    panel();
  }

  function panel() {
    const d = B.data, el = document.getElementById('brain-topics'); if (!el) return;
    const list = B.showAll ? d.topics : d.topics.filter((t) => d.count[t] >= 3).slice(0, MAJOR);
    const btn = (t) => `<button class="bt${B.focus === t ? ' on' : ''}" data-t="${esc(t)}"><span>${esc(t)}</span><i>${d.count[t]}</i></button>`;
    let h = `<h3>Topics</h3><button class="bt${B.focus ? '' : ' on'}" data-t=""><span>Whole brain</span><i>${Object.keys(d.notes).length}</i></button>${list.map(btn).join('')}
      <button class="more" data-more>${B.showAll ? 'Show fewer topics' : `Show all ${d.topics.length} topics`}</button>`;
    if (B.focus) {
      const notes = [...d.nbr['tag:' + B.focus]].filter((i) => d.notes[i]).map((i) => d.notes[i]).sort((a, b) => b.slug.localeCompare(a.slug));
      const rel = {}; notes.forEach((n) => n.tags.forEach((t) => t !== B.focus && d.count[t] > 1 && (rel[t] = (rel[t] || 0) + 1)));
      h += `<h4>${notes.length} Notes in ${esc(B.focus)}</h4><ul>${notes.map((n) => `<li><a href="/${esc(n.slug)}" data-s="${esc(n.slug)}">${esc(n.title)}</a></li>`).join('')}</ul>
        <h4>Related topics</h4><div class="chips">${Object.keys(rel).sort((a, b) => rel[b] - rel[a]).slice(0, 10).map((t) => `<button class="chip" data-t="${esc(t)}">${esc(t)}</button>`).join('')}</div>`;
    }
    el.innerHTML = h;
    el.querySelectorAll('[data-t]').forEach((b) => (b.onclick = () => focus(b.dataset.t || null)));
    el.querySelectorAll('a[data-s]').forEach((a) => (a.onclick = (e) => { e.preventDefault(); open(a.dataset.s); }));
    el.querySelector('[data-more]').onclick = () => { B.showAll = !B.showAll; panel(); };
  }

  // Quartz replaces the page on each navigation and sends `nav` (also on the first load). The spacer div is the mount point
  // because Quartz matches page parts by position: an extra element in front of the Note would be turned into page content.
  function mount() {
    const left = document.querySelector('#quartz-body > .left, .left.sidebar'), box = document.querySelector('.center .spacer');
    if (!left || !box || !B.data) return;
    colours();
    document.getElementById('brain-topics')?.remove();
    box.id = 'brain-graph';
    const side = document.createElement('section'); side.id = 'brain-topics'; left.appendChild(side);
    if (!B.fg) build();
    B.box = box; box.appendChild(B.host);
    B.ro?.disconnect(); B.ro = new ResizeObserver(resize); B.ro.observe(box);
    resize();
    panel();
  }

  const start = async () => { if (!B.data) await load(); mount(); };
  document.addEventListener('nav', () => B.data && mount());
  document.addEventListener('themechange', () => { colours(); B.fg && B.fg.linkColor(() => C.line); });  // setting a property redraws the canvas
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
