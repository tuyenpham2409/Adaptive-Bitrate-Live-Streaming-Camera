// Hybrid ABR controller for hls.js v1 (Week 4 core + Week 5 commercial upgrades).
// Pure decision logic = HybridCore (unchanged DEFAULTS, unit-tested against models/abr_custom.py: 4000/4000 vectors).
// makeController(Hls, options) adds:
//   - Post-append effective buffer calculation (fixes Week 4 T15 pre-append buf_up delay at 5 Mbit/s)
//   - ABR presets: 'low_latency', 'balanced' (default), 'quality'
//   - localStorage bandwidth memory (15 min TTL, 50% safety decay) for fast HD startup
//   - Real TTFB tracking from frag.stats.loading.first
//   - Optional viewport capping (capToPlayerSize) to avoid wasting Wi-Fi uplink on small screens
(function (root) {
  'use strict';
  const DEFAULTS = { a_down: 0.7, a_up: 0.35, m_down: 0.9, m_up: 0.85, n_up: 3, buf_up: 1.5, buf_emerg: 1.0, hold: 6.0 };

  const PRESETS = {
    low_latency: { a_down: 0.75, a_up: 0.40, m_down: 0.90, m_up: 0.85, n_up: 2, buf_up: 1.0, buf_emerg: 0.8, hold: 4.0 },
    balanced:    { a_down: 0.70, a_up: 0.35, m_down: 0.90, m_up: 0.85, n_up: 3, buf_up: 1.1, buf_emerg: 1.0, hold: 6.0 },
    // direction 1 (19/12/2026): faster up-switch, tuned in the simulator (models/abr_mlp_eval.py): n_up 1, hold 2 s, m_up 0.9
    responsive:  { a_down: 0.70, a_up: 0.35, m_down: 0.90, m_up: 0.90, n_up: 1, buf_up: 1.1, buf_emerg: 1.0, hold: 2.0 },
    quality:     { a_down: 0.65, a_up: 0.35, m_down: 0.92, m_up: 0.82, n_up: 4, buf_up: 1.4, buf_emerg: 1.0, hold: 8.0 }
  };

  const STORAGE_KEY = 'abrcam_bw_est_v1';
  const STORAGE_TTL_MS = 15 * 60 * 1000;

  function loadSavedBwKbps() {
    try {
      if (typeof localStorage === 'undefined') return null;
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const obj = JSON.parse(raw);
      if (!obj || typeof obj.kbps !== 'number' || Date.now() - obj.ts > STORAGE_TTL_MS) return null;
      return obj.kbps * 0.5; // 50% conservative safety decay on resume
    } catch (_) {
      return null;
    }
  }

  function saveBwKbps(kbps) {
    try {
      if (typeof localStorage !== 'undefined' && kbps > 100) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ kbps: Math.round(kbps), ts: Date.now() }));
      }
    } catch (_) {}
  }

  class HybridCore {
    // bw: BANDWIDTH of every level in kbit/s, ascending
    constructor(bw, params) {
      this.bw = bw; this.p = Object.assign({}, DEFAULTS, params || {});
      this.est = null; this.streak = 0; this.lastDown = -1e9;
    }
    _best(est, margin) {
      let t = 0;
      for (let i = 0; i < this.bw.length; i++) if (margin * est >= this.bw[i]) t = i;
      return t;
    }
    // level: level of the segment just downloaded; kbit: its size; durS: its load time (s);
    // bufS: seconds of video buffered ahead; nowS: clock (s). Returns the level for the next segment.
    onSegment(level, kbit, durS, bufS, nowS) {
      const p = this.p, s = kbit / Math.max(durS, 0.05);
      if (this.est === null) this.est = s;
      else this.est += (s < this.est ? p.a_down : p.a_up) * (s - this.est);
      const cur = level;
      let target = this._best(this.est, p.m_down);
      if (target < cur) {
        if (bufS < p.buf_emerg) target = Math.min(target, this._best(Math.min(this.est, s), 0.7));
        this.streak = 0; this.lastDown = nowS;
        return target;
      }
      const ok = cur < this.bw.length - 1 && p.m_up * this.est >= this.bw[cur + 1] &&
                 bufS >= p.buf_up && nowS - this.lastDown >= p.hold;
      this.streak = ok ? this.streak + 1 : 0;
      if (this.streak >= p.n_up) { this.streak = 0; return cur + 1; }
      return cur;
    }
  }

  // Experimental (19/12/2026, ?abr=q): tabular Q-policy trained in models/abr_ml_bench.py, table in q_policy.js (generated).
  // Same interface as HybridCore. The throughput state is ladder-relative (edges are multiples of the BANDWIDTH of each rendition).
  // If the ladder of the manifest differs from the training ladder by more than data.ladder_tolerance, or has not 3 levels,
  // it hands every decision to HybridCore (safe fallback), `fellBack` tells which.
  class QCore {
    constructor(bw, data) {
      this.bw = bw; this.d = data; this.est = null; this.p = Object.assign({}, DEFAULTS);
      this.fellBack = !(bw.length === data.train_bw.length &&
        bw.every((x, i) => Math.abs(x / data.train_bw[i] - 1) <= data.ladder_tolerance));
      this.fb = this.fellBack ? new HybridCore(bw) : null;
      this.edges = this.fellBack ? [] : data.edge_f.map(e => bw[e[0]] * e[1]);
    }
    _best(est, margin) {
      let t = 0;
      for (let i = 0; i < this.bw.length; i++) if (margin * est >= this.bw[i]) t = i;
      return t;
    }
    onSegment(level, kbit, durS, bufS, nowS) {
      if (this.fb) { this.fb.est = this.est; const o = this.fb.onSegment(level, kbit, durS, bufS, nowS); this.est = this.fb.est; return o; }
      const d = this.d, s = kbit / Math.max(durS, 0.05);
      if (this.est === null) this.est = s; else this.est += (s < this.est ? d.a_down : d.a_up) * (s - this.est);
      let e = 0; for (const x of this.edges) if (x < this.est) e++;
      let b = 0; for (const x of d.buf_edges) if (x < bufS) b++;
      const tr = s < 0.7 * this.est ? 0 : (s < 1.2 * this.est ? 1 : 2);
      const st = ((level * (d.buf_edges.length + 1) + b) * d.n_est + e) * 3 + tr;
      const row = d.q[st]; let best = 0;
      for (let a = 1; a <= Math.min(level + 1, this.bw.length - 1); a++) if (row[a] > row[best]) best = a;
      return best;
    }
  }

  // Experimental (19/12/2026, ?abr=mlp): tiny MLP (16-32-32-3) trained with DQN in models/abr_mlp.py, weights in mlp_policy.js (generated).
  // Inputs are ladder-relative; same ladder guard and HybridCore fallback as QCore. Forward pass: about 2 k multiply-adds.
  class MLPCore {
    constructor(bw, data) {
      this.bw = bw; this.d = data; this.est = null; this.p = Object.assign({}, DEFAULTS); this.hist = [];
      this.fellBack = !(bw.length === data.train_bw.length &&
        bw.every((x, i) => Math.abs(x / data.train_bw[i] - 1) <= data.ladder_tolerance));
      this.fb = this.fellBack ? new HybridCore(bw) : null;
    }
    _best(est, margin) {
      let t = 0;
      for (let i = 0; i < this.bw.length; i++) if (margin * est >= this.bw[i]) t = i;
      return t;
    }
    _forward(x) {
      const [W1, b1, W2, b2, W3, b3] = this.d.params;
      const dense = (v, W, b, relu) => b.map((bj, j) => { let a = bj; for (let i = 0; i < v.length; i++) a += v[i] * W[i][j]; return relu ? Math.max(a, 0) : a; });
      return dense(dense(dense(x, W1, b1, true), W2, b2, true), W3, b3, false);
    }
    onSegment(level, kbit, durS, bufS, nowS) {
      if (this.fb) { this.fb.est = this.est; const o = this.fb.onSegment(level, kbit, durS, bufS, nowS); this.est = this.fb.est; return o; }
      const d = this.d, s = kbit / Math.max(durS, 0.05);
      if (this.est === null) this.est = s; else this.est += (s < this.est ? d.a_down : d.a_up) * (s - this.est);
      this.hist.push(s); if (this.hist.length > d.hist) this.hist.shift();
      const h = this.hist.slice(); while (h.length < d.hist) h.unshift(h[0]);
      const x = h.map(v => Math.min(Math.max(Math.log2(Math.max(v, 50) / this.bw[1]), -4), 5) / 3);
      x.push(Math.min(Math.max(bufS, 0), 6) / 4);
      for (let i = 0; i < 3; i++) x.push(level === i ? 1 : 0);
      for (let i = 0; i < 3; i++) x.push(this.bw[i] / this.bw[2]);
      const q = this._forward(x); let best = 0;
      for (let a = 1; a <= Math.min(level + 1, this.bw.length - 1); a++) if (q[a] > q[best]) best = a;
      return best;
    }
  }

  // Week 7 (20/12/2026): the numbers that explain one decision of HybridCore, for the session log. Pure: it reads the core after
  // onSegment() and changes nothing, so the decisions (and the 4000 test vectors) are untouched.
  //   down_below  the estimate under which the current level is left at once   = BANDWIDTH(level) / m_down      (null at the lowest level)
  //   up_above    the estimate from which the next level is considered         = BANDWIDTH(level + 1) / m_up   (null at the highest level)
  //   streak      segments in a row that met the up conditions (est, buffer, hold), n_up are needed
  //   why         text for the row in which the level changed (ASCII, no comma: it goes into the CSV)
  // For QCore / MLPCore (learned policies) there are no such thresholds: only a short note on a switch.
  function describe(core, level, target, bufS, nowS, names) {
    const nm = i => (names && names[i]) || ('L' + i);
    const info = { est: Math.round(core.est || 0), down_below: null, up_above: null, streak: null, n_up: null, hold: null, last_down_at: null, why: '' };
    if (!(core instanceof HybridCore)) {
      if (target !== level) info.why = 'learned policy: ' + nm(level) + ' to ' + nm(target);
      return info;
    }
    const p = core.p, bw = core.bw;
    if (level > 0) info.down_below = Math.round(bw[level] / p.m_down);
    if (level < bw.length - 1) info.up_above = Math.round(bw[level + 1] / p.m_up);
    info.streak = core.streak; info.n_up = p.n_up; info.hold = p.hold;
    info.last_down_at = core.lastDown > -1e8 ? core.lastDown : null;
    if (target < level) {
      info.why = 'est ' + info.est + ' < ' + info.down_below + ' kb/s (' + Math.round(bw[level]) + '/' + p.m_down + ')';
      if (bufS < p.buf_emerg) info.why += '; buffer ' + bufS.toFixed(1) + ' s < ' + p.buf_emerg + ' s so lower still';
    } else if (target > level) {
      info.why = 'est ' + info.est + ' >= ' + info.up_above + ' kb/s (' + Math.round(bw[level + 1]) + '/' + p.m_up + ') for ' + p.n_up +
                 ' segments; buffer ' + bufS.toFixed(1) + ' s >= ' + p.buf_up + ' s';
    }
    return info;
  }

  function makeController(Hls, options) {
    const opts = Object.assign({
      preset: 'balanced',
      rememberBw: true,
      capToPlayerSize: false,
      postAppendBuffer: true,
      coreFactory: null,         // (bwKbps[], params) => core; default HybridCore (?abr=q passes a QCore)
      onDecision: null           // (info, {level, target}) after every segment: describe() of that decision (session log, week 7)
    }, options || {});
    const presetParams = PRESETS[opts.preset] || PRESETS.balanced;

    return class HybridAbrController {
      constructor(hls) {
        this.hls = hls; this.core = null; this.target = 0; this.lastSampleKbps = 0;
        this.ttfbMs = 50;
        this.opts = opts;
        this.bwEstimator = {                       // read by hls.bandwidthEstimate and others
          getEstimate: () => (this.core && this.core.est ? this.core.est * 1000 : 0),
          getEstimateTTFB: () => this.ttfbMs,
          canEstimate: () => !!(this.core && this.core.est),
          defaultEstimate: 500000,
          sample() {}, sampleTTFB() {}, update() {}, destroy() {}
        };
        hls.on(Hls.Events.MANIFEST_PARSED, this.onManifest, this);
        hls.on(Hls.Events.FRAG_LOADED, this.onFragLoaded, this);
      }
      _viewportCapLevel() {
        const levels = this.hls.levels || [];
        if (!this.opts.capToPlayerSize || !levels.length) return levels.length - 1;
        const v = this.hls.media;
        if (!v || !v.clientHeight) return levels.length - 1;
        const dpr = (typeof window !== 'undefined' && window.devicePixelRatio) ? window.devicePixelRatio : 1;
        const physH = v.clientHeight * dpr;
        let cap = 0;
        for (let i = 0; i < levels.length; i++) {
          if (levels[i].height <= physH * 1.15) cap = i;
        }
        return cap;
      }
      onManifest() {
        const bws = this.hls.levels.map(l => l.bitrate / 1000);
        this.core = this.opts.coreFactory ? this.opts.coreFactory(bws, Object.assign({}, presetParams, this.opts.params || {}))
                                          : new HybridCore(bws, Object.assign({}, presetParams, this.opts.params || {}));
        const saved = this.opts.rememberBw ? loadSavedBwKbps() : null;
        if (saved !== null) {
          this.core.est = saved;
          this.target = Math.min(this.core._best(saved, this.core.p.m_up), this._viewportCapLevel());
        } else {
          this.target = 0;
        }
      }
      onFragLoaded(_, data) {
        if (!this.core || (data.frag.type && data.frag.type !== 'main')) return;
        const st = data.frag.stats, durS = (st.loading.end - st.loading.start) / 1000;
        if (!(durS > 0) || !st.loaded) return;
        if (st.loading.first && st.loading.first >= st.loading.start) {
          const sampleTtfb = st.loading.first - st.loading.start;
          this.ttfbMs = Math.round(0.7 * this.ttfbMs + 0.3 * sampleTtfb);
        }
        const v = this.hls.media; let buf = 0;
        if (v && v.buffered.length) buf = Math.max(0, v.buffered.end(v.buffered.length - 1) - v.currentTime);
        // Week 5 fix (T15): include the just-downloaded segment duration so buf_up reflects post-append buffer
        const effBuf = this.opts.postAppendBuffer ? buf + (data.frag.duration || 0) : buf;
        const rawTarget = this.core.onSegment(data.frag.level, st.loaded * 8 / 1000, durS, effBuf, performance.now() / 1000);
        this.target = Math.min(rawTarget, this._viewportCapLevel());
        if (typeof this.opts.onDecision === 'function') {
          try {
            const names = (this.hls.levels || []).map(l => (l.height || '?') + 'p');
            this.opts.onDecision(describe(this.core, data.frag.level, this.target, effBuf, performance.now() / 1000, names),
                                 { level: data.frag.level, target: this.target });
          } catch (_) {}                      // the log must never disturb the decision
        }
        if (this.opts.rememberBw && this.core.est) saveBwKbps(this.core.est);
      }
      get firstAutoLevel() { return this.target; }
      get forcedAutoLevel() { return -1; }
      get nextAutoLevel() { return this.target; }
      // hls.js writes this after load errors (error-controller switchLevel). Its search for an alternate level walks
      // (i + loadLevel) % levels.length, so from the LOWEST level the first candidate is the HIGHEST one. Board test
      // T43 (19/12/2026, noisy Wi-Fi): 360p -> 720p during the 1.2 Mbit/s step, buffer drained, 2 stalls. A forced
      // level at or below the current target is accepted (leave a failing level); a forced rise is ignored, rises are
      // this controller's own decision, one step at a time.
      set nextAutoLevel(n) {
        const lvl = Math.max(0, n | 0);
        if (lvl <= this.target) this.target = lvl;
        else this.forcedRiseIgnored = (this.forcedRiseIgnored || 0) + 1;
      }
      resetEstimator() { if (this.core) this.core.est = null; }
      destroy() {
        this.hls.off(Hls.Events.MANIFEST_PARSED, this.onManifest, this);
        this.hls.off(Hls.Events.FRAG_LOADED, this.onFragLoaded, this);
      }
    };
  }

  const api = { HybridCore, QCore, MLPCore, DEFAULTS, PRESETS, makeController, describe };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.HybridAbr = api;
})(typeof self !== 'undefined' ? self : this);
