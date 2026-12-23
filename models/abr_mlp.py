#!/usr/bin/env python3
"""Tiny-MLP ABR policy trained with DQN-style reinforcement learning in the closed-loop simulator (Pensieve / Fugu direction, scaled down).

Input (ladder-relative, 16 numbers): the last 8 segment speeds log2(s / BW[1]) / 3, buffer / 4 s, one-hot of the current level, declared
size of each rendition relative to the top one ("next segment sizes").  Output: Q-value of the three levels; the greedy action among
0..level+1 is taken (up-switch one step at a time, as in Hybrid).  Reward = bitrate(Mbit/s) - mu_stall*stall_s - |dq| - switch cost.
Domain randomisation: ladder +-8 %, buffer observation offset +-0.5 s, random start level, random traces and noise.

Usage: python3 abr_mlp.py [--iters 160] [--out DIR]     (numpy only; torch is not installed on the laptop or the Pi)
"""
import argparse, json, math, os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import abr_ml_bench as b
import abr_custom as ac

H = 8
N_IN = H + 1 + 3 + 3
HID = 32
GAMMA = 0.95
R_SCALE = 0.25


def obs(hist, buf, level, bw):
    h = hist[-H:]; h = [h[0]] * (H - len(h)) + list(h)
    x = [float(np.clip(math.log2(max(v, 50.0) / bw[1]), -4.0, 5.0)) / 3.0 for v in h]
    x.append(min(max(buf, 0.0), 6.0) / 4.0)
    x += [1.0 if level == i else 0.0 for i in range(3)]
    x += [bw[i] / bw[2] for i in range(3)]
    return np.array(x)


class Net:
    def __init__(self, rng=None, params=None):
        if params is not None: self.W1, self.b1, self.W2, self.b2, self.W3, self.b3 = [np.array(p, float) for p in params]; return
        he = lambda i, o: rng.normal(0, math.sqrt(2.0 / i), (i, o))
        self.W1, self.b1 = he(N_IN, HID), np.zeros(HID)
        self.W2, self.b2 = he(HID, HID), np.zeros(HID)
        self.W3, self.b3 = he(HID, 3) * 0.1, np.zeros(3)
    def params(self): return [self.W1, self.b1, self.W2, self.b2, self.W3, self.b3]
    def copy(self): return Net(params=[p.copy() for p in self.params()])
    def forward(self, x, cache=False):
        z1 = x @ self.W1 + self.b1; h1 = np.maximum(z1, 0)
        z2 = h1 @ self.W2 + self.b2; h2 = np.maximum(z2, 0)
        q = h2 @ self.W3 + self.b3
        return (q, (x, z1, h1, z2, h2)) if cache else q
    def grads(self, x, a, target, mask_w=None):
        q, (x, z1, h1, z2, h2) = self.forward(x, cache=True)
        n = len(x); err = q[np.arange(n), a] - target
        err = np.clip(err, -1.0, 1.0)                       # Huber
        dq = np.zeros_like(q); dq[np.arange(n), a] = err / n
        gW3 = h2.T @ dq; gb3 = dq.sum(0)
        d2 = (dq @ self.W3.T) * (z2 > 0); gW2 = h1.T @ d2; gb2 = d2.sum(0)
        d1 = (d2 @ self.W2.T) * (z1 > 0); gW1 = x.T @ d1; gb1 = d1.sum(0)
        return [gW1, gb1, gW2, gb2, gW3, gb3], float((err ** 2).mean())


class Adam:
    def __init__(self, params, lr=1e-3): self.p = params; self.lr = lr; self.m = [np.zeros_like(x) for x in params]; self.v = [np.zeros_like(x) for x in params]; self.t = 0
    def step(self, grads):
        self.t += 1
        for i, (p, g) in enumerate(zip(self.p, grads)):
            self.m[i] = 0.9 * self.m[i] + 0.1 * g; self.v[i] = 0.999 * self.v[i] + 0.001 * g * g
            p -= self.lr * (self.m[i] / (1 - 0.9 ** self.t)) / (np.sqrt(self.v[i] / (1 - 0.999 ** self.t)) + 1e-8)


class MLPPolicy:
    name = "tiny-MLP RL policy"
    def __init__(self, net, eps=0.0, rng=None, train=False, buf_off=0.0, replay=None):
        self.net, self.eps, self.rng, self.train, self.buf_off, self.replay = net, eps, rng, train, buf_off, replay
        self.hist = []; self.prev = None; self.stall0 = 0.0; self.bw = list(b.BW)
    def on_segment(self, level, kbit, dur_net, dur_total, buf, now):
        self.hist.append(kbit / max(dur_total, 0.05))
        x = obs(self.hist, buf + self.buf_off, level, self.bw)
        if self.train and self.prev is not None:
            px, pa, plevel0 = self.prev
            stall = getattr(self, "stall_total", 0.0) - self.stall0
            dq = abs(b.Q_MBPS[level] - b.Q_MBPS[plevel0])
            r = b.Q_MBPS[level] - b.MU_STALL * stall - b.MU_SMOOTH * dq - (b.SW_COST if dq > 0 else 0.0)
            self.replay.add(px, pa, r * R_SCALE, x, level)
        self.stall0 = getattr(self, "stall_total", 0.0)
        legal = min(level + 1, 2)
        if self.train and self.rng.random() < self.eps: a = int(self.rng.integers(0, legal + 1))
        else:
            q = self.net.forward(x); a = int(np.argmax(q[:legal + 1]))
        self.prev = (x, a, level)
        return a


class Replay:
    def __init__(self, cap=250000):
        self.cap = cap; self.x = np.zeros((cap, N_IN)); self.a = np.zeros(cap, int); self.r = np.zeros(cap)
        self.x2 = np.zeros((cap, N_IN)); self.lv2 = np.zeros(cap, int); self.n = 0; self.i = 0
    def add(self, x, a, r, x2, lv2):
        self.x[self.i], self.a[self.i], self.r[self.i], self.x2[self.i], self.lv2[self.i] = x, a, r, x2, lv2
        self.i = (self.i + 1) % self.cap; self.n = min(self.n + 1, self.cap)
    def sample(self, rng, k):
        j = rng.integers(0, self.n, k); return self.x[j], self.a[j], self.r[j], self.x2[j], self.lv2[j]


def set_ladder(bw, real):
    b.BW[:] = bw; b.REAL[:] = real; b.Q_MBPS[:] = [r / 1000.0 for r in real]


def train(iters, seed=7, log=print):
    rng = np.random.default_rng(seed); net = Net(rng); target = net.copy(); opt = Adam(net.params(), 1e-3)
    rep = Replay(); base_bw, base_real = list(b.BW), list(b.REAL)
    val = [(b.sched_rw(np.random.default_rng(900 + k))[0], 300.0, b.lognormal(0.2), 900 + k) for k in range(6)] + \
          [(b.sched_dips2(np.random.default_rng(950 + k))[0], 300.0, b.lognormal(0.2), 950 + k) for k in range(6)] + \
          [(b.volatile_profile(1000 + k)[0], 480.0, b.lognormal(0.15), 1000 + k) for k in range(4)]
    def score(n):
        set_ladder(base_bw, base_real); tot = 0.0
        for sch, T, nf, sd in val:
            sch = [(t, r / b.m.LINK_EFF) if False else (t, r) for t, r in sch]
            tot += b.summarise(b.run(MLPPolicy(n), sch, T, noise_fn=nf, seed=sd))["qoe_min"]
        return tot / len(val)
    best = (-1e9, net.copy()); t0 = time.time()
    for it in range(iters):
        eps = max(0.05, 0.5 * (1 - it / (0.7 * iters)))
        for _ in range(25):
            bw = [x * float(rng.uniform(0.92, 1.08)) for x in base_bw]; set_ladder(bw, [x * float(rng.uniform(0.89, 0.93)) for x in bw])
            sch, T, nf = b.train_trace(rng)
            pol = MLPPolicy(net, eps=eps, rng=rng, train=True, buf_off=float(rng.uniform(-0.5, 0.5)), replay=rep)
            pol.bw = list(b.BW)
            b.run(pol, sch, T, noise_fn=nf, seed=int(rng.integers(1e9)), start_level=int(rng.integers(0, 3)))
        for _ in range(300):
            x, a, r, x2, lv2 = rep.sample(rng, 128)
            q2 = target.forward(x2); legal = np.minimum(lv2 + 1, 2)
            q2 = np.where(np.arange(3)[None, :] <= legal[:, None], q2, -1e9).max(axis=1)
            g, loss = net.grads(x, a, r + GAMMA * q2)
            opt.step(g)
        target = net.copy()
        if (it + 1) % max(1, iters // 10) == 0:
            sc = score(net)
            if sc > best[0]: best = (sc, net.copy())
            log(f"  iter {it+1}/{iters}  eps {eps:.2f}  replay {rep.n}  loss {loss:.4f}  validation QoE/min {sc:.2f}  ({time.time()-t0:.0f} s)")
    set_ladder(base_bw, base_real)
    return best[1]


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(); ap.add_argument("--iters", type=int, default=160); ap.add_argument("--mu-stall", type=float, default=25.0)
    ap.add_argument("--out", default=os.path.join(here, "..", "results", "week7"))
    a = ap.parse_args()
    b.MU_STALL = a.mu_stall
    b.BW[:] = [670, 1575, 3043]; b.REAL[:] = [620, 1422, 2725]; b.Q_MBPS[:] = [r / 1000.0 for r in b.REAL]
    net = train(a.iters)
    os.makedirs(a.out, exist_ok=True)
    json.dump([p.tolist() for p in net.params()], open(os.path.join(a.out, f"abr_mlp_weights_mu{a.mu_stall:g}.json"), "w"))
    print("saved abr_mlp_weights.json")


if __name__ == "__main__":
    main()
