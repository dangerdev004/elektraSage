// Tests for the built-in 555 Timer part. Run with: node tests/timer555.test.mjs
// No solver is involved: these check the symbol (pins and order) and the deck text. Real ngspice is NOT run here.
import assert from 'node:assert/strict';
import { buildCircuitNetlist } from '../src/sim/netlist.js';
import { Editor } from '../src/canvas/editor.js';
import { getDef, pinNames } from '../src/canvas/parts.js';
import { SAMPLES } from '../src/data/samples.js';

let n = 0;
const test = async (name, fn) => { await fn(); n++; console.log('ok -', name); };
const build = (list, analysis = { type: 'tran', params: { step: '2u', stop: '10m' } }) => {
  const ed = new Editor();
  ed.loadElements(list);
  return buildCircuitNetlist({ elements: ed.els, terminalsOf: (e) => ed.terminals(e), title: 't', analysis });
};

await test('symbol: eight pins in SPICE order, on the expected sides', () => {
  const ed = new Editor();
  ed.loadElements([['TimerElm', 304, 208, 400, 208]]);
  const t = ed.terminals(ed.els[0]);
  assert.equal(t.length, 8);
  assert.deepEqual(pinNames(ed.els[0]), ['GND', 'TRIG', 'OUT', 'RESET', 'CTRL', 'THR', 'DIS', 'VCC']);
  const at = (i) => `${t[i].x},${t[i].y}`;
  assert.equal(at(0), '352,256'); // GND bottom
  assert.equal(at(7), '352,160'); // VCC top
  assert.equal(at(1), '304,192'); // TRIG left
  assert.equal(at(2), '400,208'); // OUT right
  assert.equal(getDef('TimerElm').label, '555 Timer');
  for (const p of t) assert.ok(p.x % 16 === 0 && p.y % 16 === 0, 'pins on the grid');
});

await test('555 sample circuit builds: X instance, built-in model, initial latch state, no errors', () => {
  const r = build(SAMPLES.timer555.elements);
  assert.deepEqual(r.errors, []);
  assert.match(r.text, /^X1 0 thr out vcc ctl thr dis vcc NE555_BI$/m);
  assert.match(r.text, /^\.subckt NE555_BI gnd trig out reset ctrl thr dis vcc$/m);
  assert.match(r.text, /^\.ends NE555_BI$/m);
  assert.match(r.text, /^\.nodeset V\(x1\.q\)=0$/m);
  assert.deepEqual(r.libs, []); // no model-library file needed
  assert.equal((r.text.match(/^\.subckt /gm) ?? []).length, 1);
  assert.ok(r.text.indexOf('.subckt NE555_BI') < r.text.indexOf('X1 0 thr'), 'definition comes before the instance');
  assert.equal(r.text.split('\n')[0], 't', 'line 1 is the title, so ngspice does not swallow a model line');
  assert.equal(r.text.trimEnd().split('\n').at(-1), '.end');
});

await test('two timers: one definition, two instances, one nodeset each', () => {
  const list = [...SAMPLES.timer555.elements, ['TimerElm', 608, 208, 704, 208]];
  const r = build(list);
  assert.equal((r.text.match(/^\.subckt NE555_BI/gm) ?? []).length, 1);
  assert.equal((r.text.match(/^X\d+ .* NE555_BI$/gm) ?? []).length, 2);
  assert.equal((r.text.match(/^\.nodeset V\(x\d\.q\)=0$/gm) ?? []).length, 2);
});

await test('packing a circuit with a 555 is refused with a clear message', () => {
  const ed = new Editor();
  ed.loadElements([...SAMPLES.timer555.elements, ['PortElm', 96, 16, 112, 16, 'p']]);
  const r = buildCircuitNetlist({ elements: ed.els, terminalsOf: (e) => ed.terminals(e), title: 't', analysis: null, pack: { name: 'blk' } });
  assert.ok(r.errors.some((e) => /555 timer/.test(e)), r.errors.join('|'));
});

console.log(`\n${n} tests passed`);
