// Live view of the session log (the rows that "Download CSV" saves): the same array, window.abrLog, is shown as a table.
// Virtual scrolling (fixed row height, only the visible rows are in the DOM) so that the full 20 000 rows stay fast; newest row at the bottom.
// "Events only" keeps the rows where the rendition changed or a stall was counted. Nothing here changes the log or the CSV.
(function () {
  'use strict';
  const ROW_H = 22, OVERSCAN = 12;
  // Week 7 (20/12): network quality and the switch thresholds come first, the reason of a switch is in the event column.
  const COLS = [['t_s', 't (s)'], ['clock', 'time'], ['level', 'level', 'Rendition on the screen now (the segment that is playing).'],
                ['dl_level', 'dl level', 'Rendition of the newest downloaded segment. It differs from "level" while the buffer ahead is still playing: a switch shows on the screen only after that.'],
                ['est_kbps', 'est kb/s'], ['frag_kbps', 'seg kb/s'],
                ['load_pct', 'load %'], ['ttfb_ms', 'ttfb ms'],
                ['wait_s', 'wait s', 'Seconds since the last segment finished. When it is as long as "buf s", the picture stops.'],
                ['req_s', 'req s', 'Age of the segment request that is open now. "-" = none open: nothing new is on the server yet, or the player has not asked.'],
                ['buffer_s', 'buf s'],
                ['down_below_kbps', '\u25BC if est <'], ['up_above_kbps', '\u25B2 if est \u2265'], ['up_streak', '\u25B2 run'], ['hold_left_s', 'hold s'],
                ['event', 'event and reason'], ['latency_s', 'lat s'], ['decoded', 'decoded'], ['level_kbps', 'level kb/s'], ['dropped', 'drop'],
                ['stalls', 'stalls'], ['switches', 'sw'], ['mode', 'mode']];
  const RANK = { '360p': 0, '540p': 1, '720p': 2 };
  const el = id => document.getElementById(id);
  const esc = v => String(v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const card = el('log-card'), scroller = el('log-scroll'), spacer = el('log-spacer'), rowsBox = el('log-rows'), head = el('log-head');
  if (!card || !scroller) { window.logView = { update() {}, reset() {} }; return; }

  let events = [];            // per processed row: '' or an event label
  let evIdx = [];             // indexes of rows with an event
  let processed = 0, firstRef = null;
  let follow = true, onlyEvents = false, visible = true;

  head.innerHTML = COLS.map(c => `<span class="c-${c[0]}"${c[2] ? ' title="' + esc(c[2]) + '"' : ''}>${c[1]}</span>`).join('');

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
    const cell = c => c === 'event' ? esc(ev + (r.why ? (ev ? ': ' : '') + r.why : '')) : (r[c] === undefined ? '' : esc(r[c]));
    return `<div class="${cls}">` + COLS.map(c => `<span class="c-${c[0]}">${cell(c[0])}</span>`).join('') + '</div>';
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

  // One sentence from the newest row: how good the network is now and what would make the player switch.
  function summary(r) {
    if (!r) return '';
    let net = 'Network now: estimate <b>' + r.est_kbps + '</b> kb/s, last segment ' + r.frag_kbps + ' kb/s (took ' + r.load_pct +
              ' % of its playing time), first byte ' + r.ttfb_ms + ' ms, buffer ' + r.buffer_s + ' s.';
    // waiting for the next segment: how long nothing has arrived, and whether a request is open (slow link) or none is (nothing new to ask for)
    const wait = Number(r.wait_s), buf = Number(r.buffer_s);
    if (isFinite(wait)) {
      net += ' Last segment finished ' + r.wait_s + ' s ago' + (r.req_s === '-' ? ', no request open.' : ', request open for ' + r.req_s + ' s.');
      if (isFinite(buf) && wait >= buf && buf > 0) net += ' <span class="warn">No segment for as long as the buffer lasts: the picture stops.</span>';
    }
    // a switch is ordered when the segment is downloaded, but shows on the screen only after the buffer ahead has played
    if (r.dl_level && r.dl_level !== '-' && r.level !== '-' && r.dl_level !== r.level) {
      net += ' Playing <b>' + r.level + '</b> while already downloading <b>' + r.dl_level + '</b>: it appears on the screen after the ' + r.buffer_s + ' s ahead have played.';
    }
    const down = r.down_below_kbps, up = r.up_above_kbps;
    if (r.mode !== 'custom' || (down === '-' && up === '-' && r.up_streak === '-')) {
      return net + ' <span class="muted">Switch thresholds are shown in the Hybrid ABR mode only.</span>';
    }
    const parts = [];
    parts.push(down === '-' ? 'lowest level: cannot go lower' : '\u25BC to a lower level at once if the estimate falls below <b>' + down + '</b> kb/s');
    parts.push(up === '-' ? 'highest level: cannot go higher' :
      '\u25B2 one level up when the estimate stays at or above <b>' + up + '</b> kb/s for ' + String(r.up_streak).split('/')[1] +
      ' segments (now ' + r.up_streak + ') with enough buffer' + (Number(r.hold_left_s) > 0 ? ', after the hold (' + r.hold_left_s + ' s left)' : ''));
    return net + ' <span class="muted">At ' + r.level + ': ' + parts.join('; ') + '.</span>';
  }

  function update() {
    const log = window.abrLog || [];
    sync(log);
    const why = el('log-why'); if (why) why.innerHTML = summary(log[log.length - 1]);
    if (!visible) { el('log-count').textContent = log.length + ' rows'; return; }
    const total = onlyEvents ? evIdx.length : log.length;
    if (follow) scroller.scrollTop = Math.max(0, total * ROW_H - scroller.clientHeight);
    paint(log);
    fitHead();
  }

  scroller.addEventListener('scroll', () => {
    head.scrollLeft = scroller.scrollLeft;                  // the header has no scrollbar of its own: it follows the rows sideways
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
  // the rows have a vertical scrollbar, the header has not: give the header the same width so that both stop at the same place sideways
  const fitHead = () => { head.style.marginRight = (scroller.offsetWidth - scroller.clientWidth) + 'px'; head.scrollLeft = scroller.scrollLeft; };
  window.addEventListener('resize', () => { fitHead(); paint(window.abrLog || []); });

  window.logView = { update, reset() { events = []; evIdx = []; processed = 0; firstRef = null; update(); } };
})();
