#!/usr/bin/env python3
"""Quick benchmark: can a learned controller beat the rule-based Hybrid ABR?  (19/12/2026, deliberately small)

Same closed-loop player model as models/abr_custom.py (1 s segments, live edge, sync=3, three renditions).
Candidates, all with the same interface on_segment(level, kbit, dur_net, dur_total, buf, now):

  Hybrid      the team's rule-based controller (web/hybrid_abr.js)
  RobustMPC   NO learning: harmonic-mean throughput + max-error discount + 3-segment look-ahead (Yin et al. 2015)
  ML-MPC      learned throughput predictor (gradient boosting, 25 % quantile = pessimistic) + the same look-ahead
              planner (the idea of Fugu, Yan et al. NSDI 2020, scaled down)
  Q-learning  tabular Q-policy trained in this simulator (the idea of Pensieve, Mao et al. SIGCOMM 2017, scaled down)

Training uses random traces (random walk, steps, short dips; seeds >= 1000 and own noise).  Test = seeds 0-9 of the scenarios of
abr_custom.py, the REAL step profile of T33, and a "cafe" scenario whose per-segment noise is resampled from the measured
frag_kbps/limit ratios of T42-T45 (real data, never used for training).

Usage: python3 abr_ml_bench.py [--out DIR] [--episodes N]
"""
import argparse, glob, math, os, sys, time, json
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import abr_sim as m
import abr_custom as ac

BW, REAL, SEG = ac.BW, ac.REAL, m.SEG
NLV = len(BW)
Q_MBPS = [r / 1000.0 for r in REAL]
MU_STALL, MU_SMOOTH = 6.0, 1.0           # QoE = sum(q) - MU_STALL*stall_s - MU_SMOOTH*|dq|  (Pensieve form; stalls are costly in live)
BMAX = 3.5
SW_COST = 1.0                              # extra training-only cost per level change (flicker is unpleasant, Pensieve's |dq| alone is too weak here)


# ---------------------------------------------------------------- closed loop with an arbitrary noise function
def run(ctrl, sched, t_end, noise_fn=None, seed=0, sync=3, dt=0.05, start_level=2):
    """Copy of abr_custom.run with noise_fn(rng)->factor instead of a fixed lognormal sigma (check at the end of main)."""
    rng = np.random.default_rng(seed)
    level = start_level; sw = 0; stalls = 0; stall_s = 0.0
    play = 0.0; have = float(sync - 1); seg = sync - 1; stalled = False; infl = None
    lv = []; bufs = []; t = 0.0
    while t < t_end:
        edge = t + sync * m.SEG
        if have - play > (0.5 if stalled else 1e-9):
            play += dt; stalled = False
        else:
            if not stalled: stalls += 1; stalled = True
            stall_s += dt
        if infl is None and edge >= seg + 1:
            f = noise_fn(rng) if noise_fn else 1.0
            infl = {"left": REAL[level] * m.SEG, "ttfb": m.TTFB, "t0": t, "lvl": level, "f": f, "xfer": 0.0, "rate": 1.0}
        if infl is not None:
            if infl["ttfb"] > 0: infl["ttfb"] -= dt
            else:
                infl["rate"] = m.capacity(sched, t) * infl["f"]
                infl["left"] -= infl["rate"] * dt; infl["xfer"] += dt
            if infl["left"] <= 0:
                kbit = REAL[infl["lvl"]] * m.SEG
                d_tot = t - infl["t0"] + dt
                d_xfer = infl["xfer"] + infl["left"] / infl["rate"]
                have += m.SEG; seg += 1
                ctrl.stall_total = stall_s            # true stall seconds so far, for learners that need an exact reward
                new = ctrl.on_segment(infl["lvl"], kbit, d_tot - m.TTFB, d_xfer + 0.01, have - play + ac.BUF_BIAS, t)
                if new != level: sw += 1
                level = new; infl = None
        lv.append(level); bufs.append(have - play)
        t += dt
    return dict(level=np.array(lv), buf=np.array(bufs), stalls=stalls, stall_s=stall_s, switches=sw, n=len(lv) * dt)


def summarise(r):
    lv = r["level"]; qs = np.array([REAL[i] for i in lv]); q = np.array([Q_MBPS[i] for i in lv])
    mins = r["n"] / 60.0
    # QoE per minute, Pensieve form with 1 segment per second: sum(q) - MU_STALL*stall_s - MU_SMOOTH*sum|dq|
    qoe = (q.mean() * r["n"] - MU_STALL * r["stall_s"] - MU_SMOOTH * np.abs(np.diff(q)).sum()) / mins
    return dict(avg_kbps=qs.mean(), pct720=100 * np.mean(lv == 2), pct360=100 * np.mean(lv == 0),
                sw_min=r["switches"] / mins, stalls=r["stalls"], stall_s=r["stall_s"], qoe_min=qoe)


# ---------------------------------------------------------------- traces
def sched_steps(rng, dur=300.0):
    out, t = [], 0.0
    while t < dur:
        out.append((t, float(rng.choice([600, 900, 1200, 1800, 2500, 3500, 5000, 8000, 20000])) / m.LINK_EFF))
        t += float(rng.uniform(8, 50))
    return out, dur

def sched_rw(rng, dur=300.0, step=None):
    step = step or float(rng.uniform(2, 8)); sig = float(rng.uniform(0.3, 0.7))
    x = math.log(rng.uniform(1200, 5000)); out = []
    for k in range(int(dur / step)):
        x = float(np.clip(x + rng.normal(0, sig) + 0.1 * (math.log(2500) - x), math.log(700), math.log(8000)))
        out.append((k * step, math.exp(x) / m.LINK_EFF))
    return out, dur

def sched_dips2(rng, dur=300.0):
    base = float(rng.choice([2500, 5000, 8000])); out = [(0.0, base / m.LINK_EFF)]; t = float(rng.uniform(5, 20))
    while t < dur:
        d = float(rng.uniform(2, 6)); out += [(t, float(rng.uniform(500, 1200)) / m.LINK_EFF), (t + d, base / m.LINK_EFF)]
        t += d + float(rng.uniform(10, 40))
    return out, dur

def train_trace(rng):
    k = rng.integers(0, 3)
    sch, T = [sched_steps, sched_rw, sched_dips2][k](rng)
    sig = float(rng.uniform(0.0, 0.4)); tail = float(rng.choice([0.0, 0.0, 0.03, 0.06]))
    def nf(r):
        f = math.exp(r.normal(0, sig)) if sig else 1.0
        return f * float(r.uniform(0.2, 0.5)) if tail and r.random() < tail else f
    return sch, T, nf

def volatile_profile(seed, dur=480.0, step=5.0):
    """Fast-changing link: log random walk 0.9-6 Mbit/s every 5 s (mean reversion to 2.5 Mbit/s) plus a 3 s dip to 700 kbit/s every ~40 s.
    Returns [(t, tc limit kbit/s)] - the same list drives the sim (which applies LINK_EFF itself) and scripts/tc_profile.sh on the Pi."""
    rng = np.random.default_rng(seed); x = math.log(2500.0); out = []; t = 0.0; nxt = 25.0 + float(rng.uniform(0, 20))
    while t < dur:
        x = float(np.clip(x + rng.normal(0, 0.5) + 0.12 * (math.log(2500) - x), math.log(900), math.log(6000)))
        out.append((t, round(math.exp(x) / 50.0) * 50.0)); t += step
    # dips are applied on a 1 s grid so that they are exactly 3 s long
    fine = []
    for a, r in out:
        for k in range(int(step)): fine.append([a + k, r])
    t = nxt
    while t < dur - 5:
        for row in fine:
            if t <= row[0] < t + 3: row[1] = 700.0
        t += 40.0 + float(rng.uniform(-5, 5))
    comp = [tuple(fine[0])]
    for a, r in fine[1:]:
        if r != comp[-1][1]: comp.append((a, r))
    return comp, dur

def lognormal(sig):
    return (lambda r: float(math.exp(r.normal(0, sig)))) if sig else None


def cafe_noise_pool(root):
    """per-segment ratio frag_kbps / tc-limit from T42-T45 (limited steps only, first 10 s of each step skipped)."""
    pool = []
    sec = lambda c: sum(int(x) * k for x, k in zip(c.split(":"), (3600, 60, 1)))
    for t in ("t42", "t43", "t44", "t45"):
        a = pd.read_csv(glob.glob(f"{root}/{t}/abr_log*.csv")[0]); tc = pd.read_csv(glob.glob(f"{root}/{t}/tc_steps*.csv")[0])
        tt = np.array([sec(c) for c in a.clock]); steps = [(sec(c), r) for c, r in zip(tc.clock, tc.rate)]
        for i, (t0, r) in enumerate(steps):
            if r == "none": continue
            t1 = steps[i + 1][0] if i + 1 < len(steps) else t0 + 60
            lim = m.parse_rate(r) * m.LINK_EFF
            sel = (tt >= t0 + 10) & (tt < t1)
            pool += list(a.frag_kbps.values[sel] / lim)
    pool = np.clip(np.array(pool), 0.15, 3.0)
    return pool


# ---------------------------------------------------------------- planner shared by the MPC controllers
BUF_TARGET, LAMBDA_BUF = 2.0, 3.0

def plan(pred, buf, level, H=4):
    """enumerate level sequences (up-switch only +1 per step, down any), return the first action of the best one.
    Segment sizes are the manifest BANDWIDTH (what the player knows), and every step pays for a buffer below
    BUF_TARGET: with no penalty, or only a terminal one, a short receding horizon plans 'one more 720p step, then drop' forever
    and sustains a 10 % deficit (154 stalls at the 2.5 Mbit/s step in the first runs)."""
    best, best_a = -1e9, level
    def rec(h, b, prev, qoe, first):
        nonlocal best, best_a
        if h == H:
            if qoe > best: best, best_a = qoe, first
            return
        for a in range(0, min(prev + 1, NLV - 1) + 1):
            t_dl = BW[a] * SEG / max(pred, 50.0) + m.TTFB
            stall = max(0.0, t_dl - b)
            nb = min(max(b - t_dl, 0.0) + SEG, BMAX)
            rec(h + 1, nb, a, qoe + Q_MBPS[a] - MU_STALL * stall - MU_SMOOTH * abs(Q_MBPS[a] - Q_MBPS[prev])
                - LAMBDA_BUF * max(0.0, BUF_TARGET - nb), first if h else a)
    rec(0, buf, level, 0.0, level)
    return best_a


class RobustMPC:
    name = "RobustMPC (no ML)"
    def __init__(self):
        self.h = []; self.last_pred = None; self.errs = []
    def on_segment(self, level, kbit, dur_net, dur_total, buf, now):
        s = kbit / max(dur_total, 0.05); self.h.append(s)
        if self.last_pred: self.errs.append(abs(self.last_pred - s) / s)
        w = self.h[-5:]; hm = len(w) / sum(1.0 / x for x in w)
        pred = hm / (1.0 + max(self.errs[-5:] or [0.0]))
        self.last_pred = hm
        return plan(pred, buf, level)


def feats(h, buf, level):
    w = np.log(np.array(h[-8:] if len(h) >= 1 else [1000.0]))
    w = np.concatenate([np.full(8 - len(w), w[0]), w])
    return np.concatenate([w[-5:], [w.mean(), w.std(), w.min(), buf, level]])


class MLMPC:
    name = "ML-MPC (GBM predictor)"
    def __init__(self, model):
        self.model = model; self.h = []
    def on_segment(self, level, kbit, dur_net, dur_total, buf, now):
        self.h.append(kbit / max(dur_total, 0.05))
        pred = float(np.exp(self.model.predict(feats(self.h, buf, level)[None, :])[0]))
        return plan(pred, buf, level)


class Collector:
    """random-ish controller used only to gather (features -> next log throughput) pairs."""
    name = "collector"
    def __init__(self, rng): self.h = []; self.X = []; self.y = []; self.rng = rng; self.prev = None; self.base = ac.Hybrid()
    def on_segment(self, level, kbit, dur_net, dur_total, buf, now):
        s = kbit / max(dur_total, 0.05)
        if self.prev is not None: self.X.append(self.prev); self.y.append(math.log(s))
        self.h.append(s); self.prev = feats(self.h, buf, level)
        a = self.base.on_segment(level, kbit, dur_net, dur_total, buf, now)
        return int(self.rng.integers(0, NLV)) if self.rng.random() < 0.3 else a


def train_predictor(n_traces=300, seed=1000):
    from sklearn.ensemble import HistGradientBoostingRegressor
    X, y = [], []
    for k in range(n_traces):
        rng = np.random.default_rng(seed + k); sch, T, nf = train_trace(rng); c = Collector(rng)
        run(c, sch, T, noise_fn=nf, seed=seed + k, start_level=int(rng.integers(0, NLV))); X += c.X; y += c.y
    X, y = np.array(X), np.array(y)
    mdl = HistGradientBoostingRegressor(loss="quantile", quantile=0.25, max_iter=120, max_depth=4, learning_rate=0.1, random_state=0)
    mdl.fit(X, y)
    return mdl, len(y)


# ---------------------------------------------------------------- tabular Q-learning
# The throughput state is ladder-relative: bin edges are fixed multiples of the BANDWIDTH of each rendition (declared in the master
# playlist), so the policy does not depend on a particular absolute ladder.  First version used absolute edges (500, 800, 1100, ...):
# on the 19/12 ladder the 360p sustainability threshold (670 / 0.9 = 745 kbit/s) fell inside one bin and the policy stalled 10x more than Hybrid.
EDGE_F = [(0, 0.9), (0, 1.15), (0, 1.6), (1, 0.9), (1, 1.15), (1, 1.4), (2, 0.9), (2, 1.15), (2, 1.6), (2, 2.5)]
BUF_EDGES = [0.8, 1.5, 2.5, 3.5]
N_EST = len(EDGE_F) + 1
N_STATES = NLV * (len(BUF_EDGES) + 1) * N_EST * 3

def est_edges(bw):
    e = [bw[i] * f for i, f in EDGE_F]
    assert all(x < y for x, y in zip(e, e[1:])), e
    return e

class QPolicy:
    name = "Q-learning (tabular)"
    def __init__(self, Q, eps=0.0, rng=None, alpha=0.1, gamma=0.9, train=False):
        self.Q, self.eps, self.rng, self.alpha, self.gamma, self.train = Q, eps, rng, alpha, gamma, train
        self.edges = est_edges(BW)
        self.est = None; self.prev_s = None; self.prev_a = None; self.prev_level = None; self.last_now = None; self.last_buf = 0.0
    def state(self, level, buf, s):
        e = int(np.searchsorted(self.edges, self.est)); b = int(np.searchsorted(BUF_EDGES, buf))
        tr = 0 if s < 0.7 * self.est else (1 if s < 1.2 * self.est else 2)
        return ((level * (len(BUF_EDGES) + 1) + b) * N_EST + e) * 3 + tr
    def on_segment(self, level, kbit, dur_net, dur_total, buf, now):
        s = kbit / max(dur_total, 0.05)
        self.est = s if self.est is None else self.est + (0.7 if s < self.est else 0.35) * (s - self.est)
        st = self.state(level, buf, s)
        if self.train and self.prev_s is not None:
            stall = max(0.0, (now - self.last_now) - self.last_buf)
            dq = abs(Q_MBPS[level] - Q_MBPS[self.prev_level]) if self.prev_level is not None else 0.0
            r = Q_MBPS[level] - MU_STALL * stall - MU_SMOOTH * dq - (SW_COST if dq > 0 else 0.0)
            self.Q[self.prev_s, self.prev_a] += self.alpha * (r + self.gamma * self.Q[st].max() - self.Q[self.prev_s, self.prev_a])
        allowed = list(range(0, min(level + 1, NLV - 1) + 1))
        if self.train and self.rng.random() < self.eps: a = int(self.rng.choice(allowed))
        else: a = max(allowed, key=lambda x: self.Q[st, x])
        self.prev_s, self.prev_a, self.prev_level, self.last_now, self.last_buf = st, a, level, now, buf
        return a


def train_q(episodes, seed=5000, log=None, jitter=True):
    Q = np.zeros((N_STATES, NLV)); rng = np.random.default_rng(seed); best = (-1e9, Q.copy())
    base_bw, base_real = list(BW), list(REAL)
    val = [(sched_rw(np.random.default_rng(900 + k))[0], 300.0, lognormal(0.2), 900 + k) for k in range(6)] + \
          [(sched_dips2(np.random.default_rng(950 + k))[0], 300.0, lognormal(0.2), 950 + k) for k in range(6)]
    def set_ladder(bw, real):
        BW[:] = bw; REAL[:] = real; Q_MBPS[:] = [r / 1000.0 for r in real]
    def score(Qx):
        set_ladder(base_bw, base_real); tot = 0.0
        for sch, T, nf, sd in val:
            tot += summarise(run(QPolicy(Qx), sch, T, noise_fn=nf, seed=sd))["qoe_min"]
        return tot / len(val)
    for ep in range(episodes):
        if jitter:     # each episode: a slightly different ladder (declared +-8 % per rendition, real = 0.89-0.93 x declared)
            bw = [x * float(rng.uniform(0.92, 1.08)) for x in base_bw]; set_ladder(bw, [x * float(rng.uniform(0.89, 0.93)) for x in bw])
        eps = max(0.03, 0.4 * (1 - ep / (0.8 * episodes)))
        sch, T, nf = train_trace(rng)
        run(QPolicy(Q, eps=eps, rng=rng, train=True), sch, T, noise_fn=nf, seed=int(rng.integers(1e9)), start_level=int(rng.integers(0, NLV)))
        if (ep + 1) % max(1, episodes // 10) == 0:
            sc = score(Q)
            if sc > best[0]: best = (sc, Q.copy())
            if log: log(f"  Q-learning episode {ep+1}/{episodes}: validation QoE/min {sc:.3f}")
    set_ladder(base_bw, base_real)
    return best[1]


# ---------------------------------------------------------------- evaluation
def main():
    global MU_STALL, LAMBDA_BUF
    here = os.path.dirname(__file__)
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(here, "..", "results", "week7"))
    ap.add_argument("--episodes", type=int, default=3000)
    ap.add_argument("--mu-stall", type=float, default=MU_STALL, help="stall penalty per second in the planner / Q reward / QoE column")
    ap.add_argument("--ladder", choices=["sim", "live"], default="sim",
                    help="sim = week-3 ladder (691/1461/2891 declared, 628/1328/2628 real); live = ladder of the Pi on 19/12 (declared 670/1575/3043, "
                         "real 620/1422/2725 kbit/s from the segment sizes). The Q-policy that goes to the browser is trained on 'live'.")
    ap.add_argument("--buf-lambda", type=float, default=LAMBDA_BUF, help="MPC penalty per second of final buffer below target")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    MU_STALL, LAMBDA_BUF = a.mu_stall, a.buf_lambda
    if a.ladder == "live":                     # in place: ac.BW / ac.REAL / BW / REAL / Q_MBPS are the same list objects everywhere
        BW[:] = [670, 1575, 3043]; REAL[:] = [620, 1422, 2725]; Q_MBPS[:] = [r / 1000.0 for r in REAL]
    print(f"MU_STALL={MU_STALL} LAMBDA_BUF={LAMBDA_BUF} ladder={a.ladder} BW={BW} REAL={REAL}")
    root = os.path.join(here, "..", "data", "week7", "pi")
    t0 = time.time()

    # sanity: the copy of the loop must equal abr_custom.run for a fixed lognormal noise
    schB, TB = ac.sched_B(os.path.join(here, "..", "data", "week3"))
    r1 = ac.run(ac.Hybrid(), schB, TB, noise=0.1, seed=3); r2 = run(ac.Hybrid(), schB, TB, noise_fn=lognormal(0.1), seed=3)
    print("loop check vs abr_custom.run: differing level samples =", int((np.array(r1.level) != r2["level"]).sum()), "stalls", r1.stalls, r2["stalls"])

    print("training the throughput predictor ...")
    mdl, n = train_predictor(); print(f"  {n} samples, {time.time()-t0:.0f} s")
    print(f"training Q-learning ({a.episodes} episodes) ...")
    Q = train_q(a.episodes, log=print); print(f"  done, {time.time()-t0:.0f} s")
    np.save(os.path.join(a.out, f"abr_q_table_{a.ladder}_mu{MU_STALL:g}.npy"), Q)

    pool = cafe_noise_pool(root)
    print(f"cafe noise pool: {len(pool)} segments, median ratio {np.median(pool):.2f}, p5 {np.percentile(pool,5):.2f}, share < 0.5: {np.mean(pool<0.5)*100:.1f} %")
    cafe_nf = lambda r: float(r.choice(pool))

    makers = [("Hybrid (rule-based)", lambda: ac.Hybrid()), ("RobustMPC (no ML)", RobustMPC),
              ("ML-MPC (GBM predictor)", lambda: MLMPC(mdl)), ("Q-learning (tabular)", lambda: QPolicy(Q))]
    scen = [
      ("T33 real step profile, no noise",   lambda s: (schB, TB), None, 1),
      ("T33 profile + lognormal 10 %",      lambda s: (schB, TB), lognormal(0.10), 10),
      ("random walk 0.9-6 Mbit/s (15 %)",   lambda s: ac.sched_random_walk(s), lognormal(0.15), 10),
      ("3 s dips to 0.7 Mbit/s (15 %)",     lambda s: ac.sched_dips(), lognormal(0.15), 10),
      ("T33 profile + cafe noise (T42-45)", lambda s: (schB, TB), cafe_nf, 20),
    ]
    rows = []
    for sname, gen, nf, nseed in scen:
        for cname, mk in makers:
            ds = []
            for s in range(nseed):
                sch, T = gen(s); ds.append(summarise(run(mk(), sch, T, noise_fn=nf, seed=s)))
            df = pd.DataFrame(ds)
            rows.append(dict(scenario=sname, controller=cname, runs=nseed, avg_kbps=df.avg_kbps.mean(), pct720=df.pct720.mean(),
                             sw_min=df.sw_min.mean(), stalls_per_run=df.stalls.mean(), stall_s_per_run=df.stall_s.mean(),
                             runs_with_stall=int((df.stalls > 0).sum()), qoe_min=df.qoe_min.mean()))
    res = pd.DataFrame(rows); res.to_csv(os.path.join(a.out, f"abr_ml_bench_{a.ladder}_mu{MU_STALL:g}_buf{LAMBDA_BUF:g}.csv"), index=False)
    pd.set_option("display.width", 220)
    print(res.round(2).to_string(index=False))
    print(f"total {time.time()-t0:.0f} s")


if __name__ == "__main__":
    main()
