// node tests/test_abr_port.js  - the JS HybridCore must give the same decisions as the Python Hybrid.
const fs = require('fs'), path = require('path');
const { HybridCore, makeController } = require('../web/hybrid_abr.js');
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, 'abr_vectors.json')));
let n = 0, bad = 0;
for (const c of cases) {
  const core = new HybridCore(c.bw);
  for (const e of c.events) {
    const out = core.onSegment(e.level, e.kbit, e.dur, e.buf, e.now); n++;
    if (out !== e.out) { bad++; if (bad < 5) console.log('MISMATCH', e, 'js=', out); }
  }
}
console.log(`${n} decisions checked, ${bad} mismatches`);

// hls.js writes nextAutoLevel after load errors; from level 0 its error controller picks the highest level (wrap-around).
// The controller must take a forced drop or hold, and ignore a forced rise (board test T43, 19/12/2026).
const Hls = { Events: { MANIFEST_PARSED: 'manifestParsed', FRAG_LOADED: 'fragLoaded' } };
const ctl = new (makeController(Hls, { rememberBw: false }))({ on() {}, off() {}, levels: [] });
const check = (name, from, forced, want) => {
  ctl.target = from; ctl.nextAutoLevel = forced;
  if (ctl.target !== want) { bad++; console.log(`FORCED-LEVEL FAIL ${name}: target ${from}, forced ${forced}, got ${ctl.target}, want ${want}`); }
};
check('rise from the lowest level (wrap-around)', 0, 2, 0);
check('rise by one', 1, 2, 1);
check('forced drop is accepted', 2, 0, 0);
check('forced equal level', 1, 1, 1);
check('negative value', 1, -3, 0);
console.log(bad ? `${bad} failures` : 'forced-level guard: 5 checks ok');
process.exit(bad ? 1 : 0);
