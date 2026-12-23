// node tests/test_abr_q_port.js - the JS QCore must give the same decisions as the Python QPolicy (models/abr_ml_bench.py).
// Vectors: tests/abr_q_vectors.json, made by models/export_q_policy.py (same rounded table as web/q_policy.js).
const fs = require('fs'), path = require('path');
const { QCore, HybridCore } = require('../web/hybrid_abr.js');
const data = require('../web/q_policy.js');
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'abr_q_vectors.json')));
let n = 0, bad = 0;
for (const c of cases) {
  const core = new QCore(c.bw, data);
  if (core.fellBack) { bad++; console.log('unexpected fallback for ladder', c.bw); continue; }
  for (const e of c.events) {
    const out = core.onSegment(e.level, e.kbit, e.dur, e.buf, e.now); n++;
    if (out !== e.out) { bad++; if (bad < 5) console.log('MISMATCH', JSON.stringify(e), 'js=', out); }
  }
}
console.log(`${n} Q decisions checked, ${bad} mismatches`);
// ladder outside the tolerance: behave exactly like HybridCore
const odd = [500, 900, 1400, 2000], q = new QCore(odd, data), h = new HybridCore(odd);
let fb = 0;
for (const e of cases[0].events.slice(0, 100)) {
  if (q.onSegment(e.level % 4, e.kbit, e.dur, e.buf, e.now) !== h.onSegment(e.level % 4, e.kbit, e.dur, e.buf, e.now)) fb++;
}
if (!q.fellBack) { bad++; console.log('4-level ladder did not trigger the fallback'); }
if (fb) { bad++; console.log(`fallback differs from HybridCore in ${fb} decisions`); }
const far = new QCore([670, 1575, 3600], data);
if (!far.fellBack) { bad++; console.log('ladder 18 % off did not trigger the fallback'); }
console.log(bad ? `${bad} failures` : 'fallback checks ok');
process.exit(bad ? 1 : 0);
