// node tests/test_abr_describe.js - describe() in web/hybrid_abr.js explains a Hybrid decision for the session log (week 7, 20/12/2026).
// It must be pure (the decisions and the 4000 test vectors of test_abr_port.js stay as they are) and the thresholds must follow the rule
// of HybridCore: down at once when m_down * est < BANDWIDTH(level); up when m_up * est >= BANDWIDTH(level + 1) for n_up segments.
const { HybridCore, describe, PRESETS } = require('../web/hybrid_abr.js');
let bad = 0;
const check = (ok, msg) => { if (!ok) { bad++; console.log('FAIL', msg); } };
const bw = [670, 1575, 3043], names = ['360p', '540p', '720p'], P = PRESETS.balanced;

// thresholds at every level
let c = new HybridCore(bw, P); c.est = 2100;
let d = describe(c, 1, 1, 3, 100, names);
check(d.down_below === Math.round(1575 / P.m_down) && d.up_above === Math.round(3043 / P.m_up), 'thresholds at 540p ' + JSON.stringify(d));
check(describe(c, 0, 0, 3, 100, names).down_below === null, 'no down threshold at the lowest level');
check(describe(c, 2, 2, 3, 100, names).up_above === null, 'no up threshold at the highest level');
check(d.why === '', 'no reason without a switch');

// a down decision names the rule that fired
c = new HybridCore(bw, P);
let t = c.onSegment(2, 1000, 1.0, 3.0, 100);                 // 1000 kb/s segment at 720p: est 1000, 0.9 * 1000 < 3043
check(t === 0, 'core went down to 360p, got ' + t);
d = describe(c, 2, t, 3.0, 100, names);
check(d.why === 'est 1000 < ' + Math.round(3043 / P.m_down) + ' kb/s (3043/' + P.m_down + ')', 'down reason: ' + d.why);
check(!/,/.test(d.why), 'the reason must not contain a comma (CSV)');
c = new HybridCore(bw, P); t = c.onSegment(2, 1000, 1.0, 0.5, 100);
check(/lower still/.test(describe(c, 2, t, 0.5, 100, names).why), 'emergency buffer is named');

// an up decision comes after n_up segments in a row, the streak is visible before
c = new HybridCore(bw, P); c.est = 5000; const streaks = [];
for (let i = 0; i < P.n_up; i++) { t = c.onSegment(1, 5000, 1.0, 3.0, 100 + i); streaks.push(describe(c, 1, t, 3.0, 100 + i, names).streak); }
check(t === 2 && JSON.stringify(streaks.slice(0, -1)) === '[1,2]', 'streak before the up-switch ' + JSON.stringify(streaks) + ' target ' + t);
d = describe(c, 1, t, 3.0, 102, names);
check(/^est 5000 >= 3580 kb\/s \(3043\/0.85\) for 3 segments/.test(d.why), 'up reason: ' + d.why);
// the hold after a down-switch is reported
c = new HybridCore(bw, P); c.onSegment(2, 1000, 1.0, 3.0, 100);
d = describe(c, 0, 0, 3.0, 102, names);
check(d.last_down_at === 100 && d.hold === P.hold, 'hold data ' + JSON.stringify(d));

// pure: the core is not changed
c = new HybridCore(bw, P); c.onSegment(1, 2000, 1.0, 3.0, 50);
const before = JSON.stringify(c); describe(c, 1, 0, 3.0, 51, names); describe(c, 1, 2, 3.0, 51, names);
check(JSON.stringify(c) === before, 'describe() changed the core');

// learned policies: no thresholds, a short note on a switch
const fake = { est: 1800, bw, p: P, streak: 0, lastDown: -1e9 };
d = describe(fake, 1, 2, 3, 1, names);
check(d.down_below === null && d.up_above === null && /learned policy: 540p to 720p/.test(d.why), 'policy note ' + JSON.stringify(d));

console.log(bad ? bad + ' describe() checks failed' : 'describe() checks passed');
process.exit(bad ? 1 : 0);
