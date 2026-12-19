// Live view of the session log (the rows that "Download CSV" saves): the same array, window.abrLog, is shown as a table.
// Virtual scrolling (fixed row height, only the visible rows are in the DOM) so that the full 20 000 rows stay fast; newest row at the bottom.
// "Events only" keeps the rows where the rendition changed or a stall was counted. Nothing here changes the log or the CSV.
(function () {
  'use strict';
  const ROW_H = 22, OVERSCAN = 12;
  const COLS = [['t_s', 't (s)'], ['clock', 'time'], ['event', 'event'], ['level', 'level'], ['decoded', 'decoded'], ['level_kbps', 'level kb/s'],
                ['est_kbps', 'est kb/s'], ['frag_kbps', 'seg kb/s'], ['buffer_s', 'buf s'], ['latency_s', 'lat s'], ['dropped', 'drop'],
                ['stalls', 'stalls'], ['switches', 'sw'], ['mode', 'mode']];
  const RANK = { '360p': 0, '540p': 1, '720p': 2 };
  const el = id => document.getElementById(id);
  const card = el('log-card'), scroller = el('log-scroll'), spacer = el('log-spacer'), rowsBox = el('log-rows'), head = el('log-head');
  if (!card || !scroller) { window.logView = { update() {}, reset() {} }; return; }

  let events = [];            // per processed row: '' or an event label
  let evIdx = [];             // indexes of rows with an event
  let processed = 0, firstRef = null;
  let follow = true, onlyEvents = false, visible = true;

  head.innerHTML = COLS.map(c => `<span class="c-${c[0]}">${c[1]}</span>`).join('');

  function classify(i, log) {
    const r = log[i], p = i ? log[i - 1] : null; let ev = '';
    if (p && r.level !== p.level && r.level in RANK && p.level in RANK) ev = (RANK[r.level] > RANK[p.level] ? '▲ ' : '▼ ') + r.level;
    if (p && Number(r.stalls) > Number(p.stalls)) ev = (ev ? ev + ', ' : '') + 'STALL';
    return ev;
  }

  function sync(log) {
    if (log.length < processed || (processed && log[0] !== firstRef)) { events = []; evIdx = []; processed = 0; }   // cleared or trimmed
    firstRef = log[0] || null;
    for (; processed < log.length; processed++) {
      const ev = classify(processed, log); events.push(ev); if (ev) evIdx.push(processed);
    }
  }

  function rowHtml(i, log) {
    const r = log[i], ev = events[i];
    const cls = 'lr' + (ev.indexOf('STALL') >= 0 ? ' stall' : (ev ? ' ev' : ''));
    return `<div class="${cls}">` + COLS.map(c => `<span class="c-${c[0]}">${c[0] === 'event' ? ev : r[c[0]]}</span>`).join('') + '</div>';
  }

  function paint(log) {
    const total = onlyEvents ? evIdx.length : log.length;
    spacer.style.height = (total * ROW_H) + 'px';
    const first = Math.max(0, Math.floor(scroller.scrollTop / ROW_H) - OVERSCAN);
    const last = Math.min(total, Math.ceil((scroller.scrollTop + scroller.clientHeight) / ROW_H) + OVERSCAN);
    let html = '';
    for (let k = first; k < last; k++) html += rowHtml(onlyEvents ? evIdx[k] : k, log);
    rowsBox.style.transform = `translateY(${first * ROW_H}px)`;
    rowsBox.innerHTML = html;
    el('log-count').textContent = total + (onlyEvents ? ' events of ' + log.length + ' rows' : ' rows');
  }

  function update() {
    const log = window.abrLog || [];
    sync(log);
    if (!visible) { el('log-count').textContent = log.length + ' rows'; return; }
    const total = onlyEvents ? evIdx.length : log.length;
    if (follow) scroller.scrollTop = Math.max(0, total * ROW_H - scroller.clientHeight);
    paint(log);
  }

  scroller.addEventListener('scroll', () => {
    const log = window.abrLog || [], total = onlyEvents ? evIdx.length : log.length;
    follow = scroller.scrollTop + scroller.clientHeight >= total * ROW_H - ROW_H * 1.5;     // at the bottom: keep following
    el('log-follow').checked = follow;
    paint(log);
  });
  el('log-follow').onchange = e => { follow = e.target.checked; update(); };
  el('log-events').onchange = e => { onlyEvents = e.target.checked; scroller.scrollTop = 0; follow = true; el('log-follow').checked = true; update(); };
  el('log-csv').onclick = () => el('csv').click();          // the same download as in the Stream Diagnostics card
  el('log-clear').onclick = () => el('clear').click();
  const toggle = el('toggle-log');
  if (toggle) toggle.onclick = () => { visible = !card.classList.toggle('hidden'); toggle.classList.toggle('on', visible); update(); };
  window.addEventListener('resize', () => paint(window.abrLog || []));

  window.logView = { update, reset() { events = []; evIdx = []; processed = 0; firstRef = null; update(); } };
})();
