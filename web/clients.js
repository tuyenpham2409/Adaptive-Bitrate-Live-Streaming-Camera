// Multi-viewer log (week 7, 20/12/2026). Two parts, neither touches the ABR code or the session log / CSV of app.js:
//   1. reporter: app.js hands every 1 Hz row to window.viewerReport.push(); every ?rep=<s> seconds (default 5, 0 = off) the last rows go to
//      POST /api/clientlog together with this machine's browser, screen and connection type. About 1 KB per post.
//   2. table: GET /api/clients every 3 s shows the latest numbers of every viewer, "Download CSV" saves the daemon's file of all viewers.
(function () {
  'use strict';
  const q = new URLSearchParams(location.search);
  const repSec = Math.max(0, parseFloat(q.get('rep') || '5'));
  const el = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  let id = null;
  try { id = sessionStorage.getItem('abrClient'); } catch (_) {}
  if (!id) {
    const b = new Uint8Array(5); (window.crypto || { getRandomValues(a) { for (let i = 0; i < a.length; i++) a[i] = Math.random() * 256; } }).getRandomValues(b);
    id = Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
    try { sessionStorage.setItem('abrClient', id); } catch (_) {}
  }

  function shortUa() {
    const u = navigator.userAgent || '';
    const br = /Edg\/(\d+)/.exec(u) ? ['Edge', RegExp.$1] : /Firefox\/(\d+)/.exec(u) ? ['Firefox', RegExp.$1] :
               /Chrome\/(\d+)/.exec(u) ? ['Chrome', RegExp.$1] : /Version\/(\d+).*Safari/.exec(u) ? ['Safari', RegExp.$1] : ['browser', ''];
    const os = /Windows/.test(u) ? 'Windows' : /Android/.test(u) ? 'Android' : /iPhone|iPad/.test(u) ? 'iOS' : /Mac OS X/.test(u) ? 'macOS' : /Linux/.test(u) ? 'Linux' : 'OS';
    return (br[0] + ' ' + br[1]).trim() + ' / ' + os;
  }

  // ---- reporter ----------------------------------------------------------------------------------------------------------------
  const pending = [];
  let reloads = 0, off = repSec === 0;
  function push(row, extra) {
    if (off) return;
    reloads = (extra && extra.reloads) || 0;
    pending.push({ ts: Date.now(), t_s: +row.t_s, level: row.level, decoded: row.decoded, level_kbps: row.level_kbps, est_kbps: row.est_kbps,
                   frag_kbps: row.frag_kbps, buffer_s: +row.buffer_s, latency_s: +row.latency_s, dropped: row.dropped,
                   stalls: row.stalls, switches: row.switches, mode: row.mode });
    if (pending.length > 120) pending.splice(0, pending.length - 120);     // server not reachable: keep the newest two minutes only
  }
  async function send(keepalive) {
    if (off || !pending.length) return;
    const batch = pending.splice(0, 30), now = Date.now(), c = navigator.connection || {};
    const body = JSON.stringify({
      client: id, ua: shortUa(), scr: screen.width + 'x' + screen.height, vis: document.visibilityState === 'visible' ? 1 : 0,
      net: c.effectiveType || '-', dl: c.downlink || 0, rtt: c.rtt || 0, reloads,
      rows: batch.map(r => Object.assign({}, r, { ts: undefined, ago: Math.max(0, (now - r.ts) / 1000) }))
    });
    try {
      const r = await fetch('/api/clientlog', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: !!keepalive });
      if (r.status === 404) off = true;                                    // client log is switched off on the daemon: stop for good
      else if (r.status === 429) pending.unshift(...batch);                // too fast: try again with the next batch
      // any other 4xx: the batch itself is bad, do not send it again
    } catch (_) { pending.unshift(...batch); }
  }
  if (!off) {
    setInterval(() => send(false), repSec * 1000);
    window.addEventListener('pagehide', () => send(true));                 // last rows when the tab is closed
  }

  // ---- table -------------------------------------------------------------------------------------------------------------------
  const card = el('viewers-card');
  if (!card) { window.viewerReport = { push, id }; return; }
  const body = el('viewers-body'), count = el('viewers-count'), toggle = el('toggle-viewers');
  let shown = true;

  function row(c) {
    const cls = (c.active ? '' : ' idle') + (c.client === id ? ' me' : '') + (c.active && c.stalls > 0 ? ' warn' : '');
    const net = c.net !== '-' ? c.net + (c.dl ? ' ' + c.dl + ' Mb/s' : '') + (c.rtt_ms ? ' ' + c.rtt_ms + ' ms' : '') : '-';
    return `<tr class="${cls.trim()}"><td>${esc(c.client)}${c.client === id ? ' (you)' : ''}</td><td>${esc(c.ip)}</td><td>${esc(c.ua)} ${esc(c.screen)}</td>` +
      `<td>${esc(net)}</td><td>${esc(c.level)}</td><td>${esc(c.est_kbps)}</td><td>${esc(c.buffer_s)}</td><td>${esc(c.latency_s)}</td>` +
      `<td>${esc(c.stalls)}</td><td>${esc(c.switches)}</td><td>${esc(c.dropped)}</td><td>${esc(c.mode)}</td>` +
      `<td>${c.active ? (c.visible ? 'live' : 'tab hidden') : 'idle ' + Math.round(c.age_s) + ' s'}</td></tr>`;
  }
  async function poll() {
    if (!shown || document.visibilityState !== 'visible') return;
    try {
      const r = await fetch('/api/clients', { cache: 'no-store' });
      if (!r.ok) return;
      const d = await r.json();
      count.textContent = d.active + ' active of ' + d.clients.length + ' seen';
      body.innerHTML = d.clients.length ? d.clients.map(row).join('') : '<tr><td colspan="13" class="muted">no viewer has reported yet</td></tr>';
    } catch (_) { count.textContent = 'API offline'; }
  }
  if (toggle) toggle.onclick = () => { shown = !card.classList.toggle('hidden'); toggle.classList.toggle('on', shown); poll(); };
  el('viewers-csv').onclick = () => { const a = document.createElement('a'); a.href = '/api/clients.csv'; a.download = 'abrcam_viewers.csv'; a.click(); };
  setInterval(poll, 3000);
  poll();
  window.viewerReport = { push, id, poll };
})();
