(function () {
  'use strict';
  const q = new URLSearchParams(location.search);
  const src = q.get('src') || '/hls/master.m3u8';
  const sync = parseInt(q.get('sync') || '3', 10);
  // Default to custom Hybrid ABR in Week 5 (?abr=default switches back to hls.js built-in ABR)
  let abrMode = q.get('abr') === 'default' ? 'default' : 'custom';
  // Experimental (19/12/2026): ?abr=q uses the tabular Q-policy of q_policy.js instead of the Hybrid rules (HybridCore)
  const useQ = q.get('abr') === 'q' && typeof Q_POLICY !== 'undefined';
  const useMLP = q.get('abr') === 'mlp' && typeof MLP_POLICY !== 'undefined';   // tiny-MLP RL policy (mlp_policy.js)
  let abrPreset = q.get('preset') || 'balanced';
  let capSize = q.get('cap') === '1';
  // Week 6: live catch-up. After a stall hls.js plays up to this rate until latency is back at
  // liveSyncDurationCount segments (week-5 T30: latency stayed ~5.5 s after the 700k stalls). ?catchup=1 disables.
  const catchup = Math.max(1, parseFloat(q.get('catchup') || '1.1'));
  // Week 6 (T32, 14/12): self-healing viewer. The daemon restarted its pipeline 3 times in 1 h (watchdog, stale playlist).
  // On every stop hlssink2 writes #EXT-X-ENDLIST for about 1 s (measured on the Pi with /api/restart: ENDLIST at
  // MEDIA-SEQUENCE 411, new playlist from 0 three seconds later). A player that polls in that window treats the live
  // stream as finished: <video> goes to 'ended', hls.js stops loading, and the picture stays frozen until F5.
  // ?rc=<s> reloads the player when no fragment arrives for <s> seconds (default 10) or the video ends; ?rc=0 disables
  // it (use it for tc measurement runs so that the numbers are not altered by a reload).
  const rcSec = Math.max(0, parseFloat(q.get('rc') || '10'));

  const v = document.getElementById('v');
  const videoWrap = document.getElementById('video-wrap');
  const dot = document.getElementById('status-dot');
  const backendBadge = document.getElementById('backend-badge');
  const presetSel = document.getElementById('preset');
  const osdBtn = document.getElementById('osd-btn');

  const MAX_LOG_ROWS = 20000;   // about 5.5 h at 1 row/s; a tab left open for days must not grow without limit
  const log = [];
  window.abrLog = log;          // the same array, for e2e/run_e2e.py and for debugging in the console
  let lastFragKbps = 0, stalls = 0, switches = 0;
  // Week 7 (20/12): network quality and the reason of every switch, for the session log (describe() in hybrid_abr.js)
  let lastTtfbMs = '-', lastLoadPct = '-', lastInfo = null, lastSwitchWhy = '', lastSwitchWhyAt = 0, prevLevelLabel = null;
  // waiting for the next segment (20/12, evening): rendition of the newest downloaded segment, and the start of the request that is open now
  let lastDlLevel = '-', reqOpenAt = null;
  let hls = null, t0 = Date.now(), status = 'connecting…';
  let lastFragAt = Date.now(), reconnects = 0, rcTimer = null;
  let osdEnabled = true;

  presetSel.value = abrMode === 'default' ? 'hlsjs_default' : abrPreset;

  function setStatus(state, text) {
    status = text;
    dot.className = 'dot ' + (state === 'live' ? 'live' : state === 'err' ? 'err' : '');
  }

  function paintLevels() {
    document.querySelectorAll('#levels button').forEach(b => {
      const i = +b.dataset.idx;
      b.classList.toggle('on', !!(hls && (hls.autoLevelEnabled ? i === -1 : i === hls.currentLevel)));
    });
  }

  // Tear the player down and start it again after delayMs. One pending reload at a time, so that the fatal-error path,
  // the 'ended' event and the watchdog below cannot pile up. hls.js errors that are fatal always use it (rc or not).
  function reconnect(why, delayMs) {
    if (rcTimer) return;
    reconnects++;
    console.warn('player reload #' + reconnects + ': ' + why);
    setStatus('err', 'RECONNECTING…');
    if (hls) { hls.destroy(); hls = null; }
    rcTimer = setTimeout(() => { rcTimer = null; startPlayer(); }, delayMs || 2000);
  }

  function startPlayer() {
    lastFragAt = Date.now(); reqOpenAt = null; lastDlLevel = '-';
    if (hls) { hls.destroy(); hls = null; }
    if (!Hls.isSupported()) {
      v.src = src;
      setStatus('live', 'NATIVE HLS');
      return;
    }
    const customOk = abrMode === 'custom' && typeof HybridAbr !== 'undefined';
    const cfg = {
      liveSyncDurationCount: sync,
      liveMaxLatencyDurationCount: sync + 3,
      maxLiveSyncPlaybackRate: catchup,
      liveDurationInfinity: true,
      liveBackBufferLength: 10,
      maxBufferHole: 0.5,
      lowLatencyMode: abrPreset === 'low_latency'
    };
    if (customOk) {
      cfg.abrController = HybridAbr.makeController(Hls, {
        preset: abrPreset,
        rememberBw: true,
        capToPlayerSize: capSize,
        postAppendBuffer: true,
        coreFactory: useQ ? (bws) => new HybridAbr.QCore(bws, Q_POLICY) : (useMLP ? (bws) => new HybridAbr.MLPCore(bws, MLP_POLICY) : null),
        onDecision: (info, d) => { lastInfo = info; if (d.target !== d.level && info.why) { lastSwitchWhy = info.why; lastSwitchWhyAt = Date.now(); } }
      });
    }
    hls = new Hls(cfg);
    hls.loadSource(src);
    hls.attachMedia(v);

    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      setStatus('live', 'LIVE');
      const box = document.getElementById('levels');
      box.innerHTML = '';
      const mk = (label, idx) => {
        const b = document.createElement('button');
        b.textContent = label;
        b.dataset.idx = idx;
        b.onclick = () => { hls.currentLevel = idx; paintLevels(); };
        box.appendChild(b);
      };
      mk('Auto', -1);
      hls.levels.forEach((l, i) => mk((l.height || '?') + 'p', i));
      paintLevels();
      v.play().catch(() => { console.warn('autoplay blocked: press play'); });
    });

    hls.on(Hls.Events.LEVEL_SWITCHED, () => { switches++; paintLevels(); });
    hls.on(Hls.Events.FRAG_LOADING, (_, d) => { if (!d.frag.type || d.frag.type === 'main') reqOpenAt = Date.now(); });   // a segment request is open from here
    hls.on(Hls.Events.FRAG_LOADED, (_, d) => {
      lastFragAt = Date.now(); reqOpenAt = null;
      const lv = hls.levels && hls.levels[d.frag.level]; lastDlLevel = lv ? lv.height + 'p' : '-';        // what the downloader is on; the picture follows after the buffer
      const s = d.frag.stats, ms = s.loading.end - s.loading.start;
      if (ms > 0) lastFragKbps = Math.round(s.loaded * 8 / ms);
      lastTtfbMs = s.loading.first >= s.loading.start && s.loading.first > 0 ? Math.round(s.loading.first - s.loading.start) : '-';   // time to first byte
      lastLoadPct = ms > 0 && d.frag.duration > 0 ? Math.round(100 * ms / (d.frag.duration * 1000)) : '-';   // download time / playing time of the segment
    });
    hls.on(Hls.Events.ERROR, (_, d) => {
      if (d.details === Hls.ErrorDetails.BUFFER_STALLED_ERROR) stalls++;
      if (d.details === Hls.ErrorDetails.FRAG_LOAD_ERROR || d.details === Hls.ErrorDetails.FRAG_LOAD_TIMEOUT) reqOpenAt = null;   // that request is over (a retry opens a new one)
      if (!d.fatal) return;
      if (d.type === Hls.ErrorTypes.MEDIA_ERROR) { hls.recoverMediaError(); return; }
      reconnect('fatal ' + d.details, 3000);
    });
  }

  // Player telemetry loop (1 Hz, preserves exact Week 3/4 CSV schema)
  setInterval(() => {
    if (!hls || !hls.levels || !hls.levels.length) {
      document.getElementById('stats').textContent = status;
      return;
    }
    const lvl = hls.levels[hls.currentLevel];
    const buf = v.buffered.length ? Math.max(0, v.buffered.end(v.buffered.length - 1) - v.currentTime) : 0;
    const pq = v.getVideoPlaybackQuality ? v.getVideoPlaybackQuality() : {};
    const customOk = abrMode === 'custom' && typeof HybridAbr !== 'undefined';
    const levelLabel = lvl ? lvl.height + 'p' : '-';
    let why = '';
    if (prevLevelLabel !== null && prevLevelLabel !== '-' && levelLabel !== '-' && levelLabel !== prevLevelLabel) {   // the level changed since the last row
      why = !hls.autoLevelEnabled ? 'manual selection' : (Date.now() - lastSwitchWhyAt < 10000 ? lastSwitchWhy : '');
      lastSwitchWhy = '';
    }
    prevLevelLabel = levelLabel;
    const info = hls.autoLevelEnabled && customOk ? lastInfo : null;
    const nz = v => (v === null || v === undefined ? '-' : v);
    const holdLeft = info && info.last_down_at !== null ? Math.max(0, info.hold - (performance.now() / 1000 - info.last_down_at)) : 0;
    const row = {
      t_s: ((Date.now() - t0) / 1000).toFixed(0),
      clock: new Date().toLocaleTimeString('en-GB'),
      level: lvl ? lvl.height + 'p' : '-',
      decoded: v.videoWidth + 'x' + v.videoHeight,
      level_kbps: lvl ? Math.round(lvl.bitrate / 1000) : 0,
      est_kbps: Math.round((hls.bandwidthEstimate || 0) / 1000),
      frag_kbps: lastFragKbps,
      buffer_s: buf.toFixed(2),
      latency_s: (hls.latency || 0).toFixed(2),
      dropped: pq.droppedVideoFrames || 0,
      stalls, switches,
      mode: hls.autoLevelEnabled ? (customOk ? (useQ ? 'q' : (useMLP ? 'mlp' : 'custom')) : 'auto') : 'manual',
      // added at the END in week 7: old CSV readers use column names and are not affected
      ttfb_ms: lastTtfbMs,                                        // time to first byte of the last segment (network delay)
      load_pct: lastLoadPct,                                      // its download time as % of its playing time (over 100: arrives slower than it plays)
      down_below_kbps: info ? nz(info.down_below) : '-',          // the level is left at once when the estimate is below this
      up_above_kbps: info ? nz(info.up_above) : '-',              // the next level is considered from this estimate on
      up_streak: info && info.streak !== null ? info.streak + '/' + info.n_up : '-',   // segments in a row that met the up conditions
      hold_left_s: info ? holdLeft.toFixed(0) : '-',              // seconds left of the hold after the last down-switch
      wait_s: ((Date.now() - lastFragAt) / 1000).toFixed(1),      // seconds since the last segment finished (as long as the buffer: the picture stops)
      req_s: reqOpenAt ? ((Date.now() - reqOpenAt) / 1000).toFixed(1) : '-',   // age of the segment request that is open now; '-' = none (nothing new to ask for)
      dl_level: lastDlLevel,                                      // rendition of the newest downloaded segment; the picture (level) follows after the buffer
      why                                                         // reason of the level change in this row (empty otherwise)
    };
    log.push(row);
    if (log.length > MAX_LOG_ROWS) log.splice(0, log.length - MAX_LOG_ROWS);
    if (window.logView) window.logView.update();
    if (window.viewerReport) window.viewerReport.push(row, { reloads: reconnects });     // week 7: multi-viewer log (clients.js); the row itself is not changed

    document.getElementById('st-res').textContent = `${row.level} (${row.decoded})`;
    document.getElementById('st-bw').textContent = `${row.est_kbps} kb/s`;
    document.getElementById('st-buf').textContent = `${row.buffer_s} s`;
    document.getElementById('st-lat').textContent = `${row.latency_s} s`;

    document.getElementById('stats').innerHTML =
      `level <b>${row.level}</b> (${row.level_kbps} kb/s) · est <b>${row.est_kbps}</b> kb/s · seg <b>${row.frag_kbps}</b> kb/s<br>` +
      `buf <b>${row.buffer_s}</b> s · lat <b>${row.latency_s}</b> s · drop ${row.dropped} · stalls ${stalls} · sw ${switches} · ${row.mode}` +
      (reconnects ? ` · reloads ${reconnects}` : '') +
      (v.paused ? ' · <b>PAUSED: press play</b>' : '') + (v.muted ? ' · muted (speaker icon)' : '');
    document.getElementById('count').textContent = log.length + ' rows';
  }, 1000);

  // Daemon Telemetry & V4L2 Camera Controls API (gracefully degrades if API is offline)
  async function pollDaemonTelemetry() {
    try {
      const r = await fetch('/api/telemetry', { cache: 'no-store' });
      if (!r.ok) return;
      const d = await r.json();
      document.getElementById('t-cpu').textContent = d.cpu_pct != null ? d.cpu_pct + '%' : '-';
      document.getElementById('t-temp').textContent = d.temp_c != null ? d.temp_c.toFixed(1) + '°C' : '-';
      document.getElementById('t-ram').textContent = d.mem_avail_mb ? d.mem_avail_mb + ' MB' : '-';
      document.getElementById('t-viewers').textContent = d.viewers != null ? d.viewers : '-';
      backendBadge.textContent = (d.backend || 'GStreamer') + (d.mock ? ' (mock)' : '');
      osdEnabled = !!d.osd_enabled;
      osdBtn.style.display = d.osd_available === false ? 'none' : '';   // no overlay in the real-camera pipeline
      osdBtn.classList.toggle('on', osdEnabled);
      osdBtn.textContent = 'OSD: ' + (osdEnabled ? 'ON' : 'OFF');
    } catch (_) {
      backendBadge.textContent = 'HLS Only';
    }
  }

  // UI event handlers
  presetSel.onchange = () => {
    if (presetSel.value === 'hlsjs_default') {
      abrMode = 'default';
    } else {
      abrMode = 'custom';
      abrPreset = presetSel.value;
    }
    startPlayer();
  };

  osdBtn.onclick = async () => {
    osdEnabled = !osdEnabled;
    osdBtn.classList.toggle('on', osdEnabled);
    osdBtn.textContent = 'OSD: ' + (osdEnabled ? 'ON' : 'OFF');
    try {
      await fetch('/api/osd', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: osdEnabled })
      });
    } catch (_) {}
  };

  document.getElementById('snap-btn').onclick = async () => {
    const ts = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
    try {
      const r = await fetch('/api/snapshot', { cache: 'no-store' });
      if (r.ok) {
        const blob = await r.blob();
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `abrcam_${ts}.jpg`;
        a.click();
        return;
      }
    } catch (_) {}
    // Fallback: grab current video frame via canvas
    if (v.videoWidth > 0) {
      const c = document.createElement('canvas');
      c.width = v.videoWidth; c.height = v.videoHeight;
      c.getContext('2d').drawImage(v, 0, 0);
      const a = document.createElement('a');
      a.href = c.toDataURL('image/jpeg', 0.9);
      a.download = `abrcam_${ts}.jpg`;
      a.click();
    }
  };

  document.getElementById('native').onclick = (e) => {
    const on = videoWrap.classList.toggle('native');
    e.target.classList.toggle('on', on);
    e.target.textContent = '1:1 Pixels: ' + (on ? 'ON' : 'OFF');
  };

  document.getElementById('toggle-stats').onclick = (e) => {
    const card = document.getElementById('stats-card');
    const hidden = card.classList.toggle('hidden');
    e.target.classList.toggle('on', !hidden);
  };

  document.getElementById('csv').onclick = () => {
    if (!log.length) return;
    const cols = Object.keys(log[0]);
    const text = [cols.join(','), ...log.map(r => cols.map(c => r[c]).join(','))].join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' }));
    a.download = 'abr_log_' + new Date().toISOString().slice(0, 19).replace(/:/g, '') + '.csv';
    a.click();
  };

  document.getElementById('clear').onclick = () => { log.length = 0; stalls = 0; switches = 0; reconnects = 0; document.getElementById('count').textContent = '0 rows'; if (window.logView) window.logView.reset(); };

  // Self-healing (see rcSec above). A live stream never ends, so 'ended' always means a pipeline restart (#EXT-X-ENDLIST).
  // The watchdog covers the other case: playlist or segments stop and hls.js neither errors nor recovers.
  // A video that the viewer paused by hand is left alone.
  if (rcSec > 0) {
    v.addEventListener('ended', () => reconnect('video ended (ENDLIST)', 1500));
    setInterval(() => {
      if (rcTimer || !hls || v.paused) return;
      const idle = (Date.now() - lastFragAt) / 1000;
      if (idle > rcSec) reconnect('no fragment for ' + idle.toFixed(0) + ' s', 1000);
    }, 1000);
  }

  startPlayer();
  pollDaemonTelemetry();
  setInterval(pollDaemonTelemetry, 2500);
})();
