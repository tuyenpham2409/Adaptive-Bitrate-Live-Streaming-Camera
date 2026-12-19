#!/usr/bin/env python3
"""Sim comparison on the live ladder: Hybrid (rule-based), Hybrid tuned (direction 1), tabular Q, tiny-MLP RL policy.
Scenarios: volatile profile (seeds 0-9 and the seed 777 that is used on the Pi), T33 step profile + cafe noise, random walk, 3 s dips."""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import abr_ml_bench as b, abr_custom as ac, abr_mlp as mp

def main():
    here = os.path.dirname(os.path.abspath(__file__)); res = os.path.join(here, "..", "results", "week7")
    b.MU_STALL = 25.0
    b.BW[:] = [670, 1575, 3043]; b.REAL[:] = [620, 1422, 2725]; b.Q_MBPS[:] = [r / 1000.0 for r in b.REAL]
    nets = {m: mp.Net(params=json.load(open(os.path.join(res, f"abr_mlp_weights_mu{m}.json")))) for m in (25, 60, 120)}
    Q = np.round(np.load(os.path.join(res, "abr_q_table_live_mu25.npy")), 3)
    pool = b.cafe_noise_pool(os.path.join(here, "..", "data", "week7", "pi")); cafe = lambda r: float(r.choice(pool))
    schB, TB = ac.sched_B(os.path.join(here, "..", "data", "week3"))
    V = {
      "Hybrid base": lambda: ac.Hybrid(),
      "Hybrid n_up=2 hold=3 m_up=.9": lambda: ac.Hybrid(n_up=2, hold=3.0, m_up=0.9),
      "Hybrid n_up=1 hold=2 m_up=.9": lambda: ac.Hybrid(n_up=1, hold=2.0, m_up=0.9),
      "tabular Q": lambda: b.QPolicy(Q),
      "MLP RL mu=25": lambda: mp.MLPPolicy(nets[25]),
      "MLP RL mu=60": lambda: mp.MLPPolicy(nets[60]),
      "MLP RL mu=120": lambda: mp.MLPPolicy(nets[120]),
    }
    scen = [
      ("volatile profile seeds 0-9 (noise 15 %)", lambda s: b.volatile_profile(s), b.lognormal(0.15), 10),
      ("volatile profile seed 777 (the Pi run), 10 noise seeds", lambda s: b.volatile_profile(777), b.lognormal(0.15), 10),
      ("T33 steps + cafe noise", lambda s: (schB, TB), cafe, 20),
      ("random walk (15 %)", lambda s: ac.sched_random_walk(s), b.lognormal(0.15), 10),
      ("3 s dips (15 %)", lambda s: ac.sched_dips(), b.lognormal(0.15), 10)]
    rows = []
    for sn, gen, nf, n in scen:
        for vn, mk in V.items():
            d = pd.DataFrame([b.summarise(b.run(mk(), *gen(s), noise_fn=nf, seed=s)) for s in range(n)])
            rows.append(dict(scenario=sn, controller=vn, avg_kbps=d.avg_kbps.mean(), pct720=d.pct720.mean(), sw_min=d.sw_min.mean(),
                             stalls_per_run=d.stalls.mean(), stall_s_per_run=d.stall_s.mean(), qoe_min=d.qoe_min.mean()))
    out = pd.DataFrame(rows); out.to_csv(os.path.join(res, "abr_mlp_eval.csv"), index=False)
    pd.set_option("display.width", 200); print(out.round(2).to_string(index=False))

if __name__ == "__main__": main()
