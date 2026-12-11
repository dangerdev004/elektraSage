// Checks the hand-made drawings in src/data/layouts.js against the netlists the spice_tier generators produce.
// Run with: node tests/layouts.test.mjs
// Fixture: tests/fixtures/spice_netlists.json = the generators' output at default values (made with Python from spice_tier1).
// What this proves: each drawing is wired exactly like the generated netlist (same nets, pin by pin) and carries
// the same values. What it does NOT prove: that the drawing looks tidy, or that ngspice gives the same curves
// (the drawn sources are sines where the generator uses pulses).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildCircuitNetlist, analyzeNodes } from '../src/sim/netlist.js';
import { Editor } from '../src/canvas/editor.js';
import { drawCircuit, drawable, LAYOUTS, parseCards, si, analysisFromNetlist } from '../src/data/layouts.js';

const FIX = JSON.parse(readFileSync(new URL('./fixtures/spice_netlists.json', import.meta.url), 'utf8'));
let n = 0;
const test = (name, fn) => { fn(); n++; console.log('ok -', name); };

// pin order of the drawn part for each generator pin (op amp: generator "inp inn out", drawn part: - + out)
const PIN_MAP = { OpAmpElm: [1, 0, 2] };
const num = (s) => Number(String(s).replace(/^[A-Za-z]+=/, ''));

test('si(): engineering notation keeps 6 digits and round-trips', () => {
  assert.equal(si(1000), '1k');
  assert.equal(si(1.591549431e-07), '159.155n');
  assert.equal(si(0.1591549431), '159.155m');
  assert.equal(si(10000), '10k');
  assert.equal(si(2e6), '2Meg');
  for (const x of [1.591549431e-07, 0.1591549431, 3300, 4.7e-9]) assert.ok(Math.abs(num(si(x).replace('Meg', 'e6').replace('k', 'e3').replace('m', 'e-3').replace('u', 'e-6').replace('n', 'e-9')) - x) / x < 2e-6);
});

test('parseCards(): reads R/C/L/V and X cards, skips directives and subcircuit bodies', () => {
  const c = parseCards(FIX.differentiator);
  assert.deepEqual(c.get('C1').nodes, ['in', 'n1']);
  assert.deepEqual(c.get('XU1').nodes, ['0', 'n1', 'out']);
  assert.deepEqual(c.get('XU1').rest, ['gain=1000']);
  assert.ok(!c.has('Rd') && !c.has('Bout'), 'subckt body ignored');
});

test('every circuit with a layout has a fixture, and an unknown name has no drawing', () => {
  for (const name of Object.keys(LAYOUTS)) assert.ok(FIX[name], `fixture for ${name}`);
  assert.equal(drawable('nope'), false);
  assert.equal(drawCircuit('nope', ''), null);
});

test('analysis: the .tran / .ac line of the generated netlist is carried over', () => {
  assert.deepEqual(analysisFromNetlist(FIX.rc_lowpass), { type: 'ac', params: { sweep: 'dec', points: '20', fstart: '10', fstop: '100000' } });
  assert.deepEqual(analysisFromNetlist(FIX.inverting_amplifier), { type: 'tran', params: { step: '5e-06', stop: '0.004' } });
  assert.deepEqual(analysisFromNetlist(FIX.integrator), { type: 'tran', params: { step: '5e-06', stop: '0.004' } }); // "uic" is dropped
  assert.equal(analysisFromNetlist('.op\n'), null);
  assert.equal(analysisFromNetlist('.tran 1 0.001\n'), null, 'a step larger than the stop time is refused, not passed on');
  for (const name of Object.keys(LAYOUTS)) assert.ok(drawCircuit(name, FIX[name]).analysis, `${name} has an analysis`);
});

test('a netlist that lacks the expected parts gives no drawing (never a wrong one)', () => {
  assert.equal(drawCircuit('rc_lowpass', 'Vin in 0 DC 0 AC 1 SIN(0 1 1000)\nR1 in out 1000\n.end\n'), null);
});

for (const name of Object.keys(LAYOUTS)) {
  test(`${name}: drawing is wired like the generated netlist and carries its values`, () => {
    const gen = parseCards(FIX[name]);
    const d = drawCircuit(name, FIX[name]);
    assert.ok(d, 'has a drawing');
    const ed = new Editor();
    ed.loadElements(d.elements);
    assert.equal(ed.els.length, d.refs.length);
    const terminalsOf = (e) => ed.terminals(e);
    for (const e of ed.els) for (const t of terminalsOf(e)) assert.ok(t.x % 16 === 0 && t.y % 16 === 0, `${e.type} pin off the grid`);

    const deck = buildCircuitNetlist({ elements: ed.els, terminalsOf, title: name, analysis: { type: 'tran', params: { step: '10u', stop: '4m' } } });
    assert.deepEqual(deck.errors, [], 'the drawn circuit builds');
    checkWiring(ed, d, gen, deck);
  });
}

function checkWiring(ed, d, gen, deck) {
  const terminalsOf = (e) => ed.terminals(e);
  const nodes = analyzeNodes(ed.els, terminalsOf);
  const g2c = new Map(); const c2g = new Map();
  const drawnRefs = new Set();
  ed.els.forEach((el, i) => {
    const ref = d.refs[i];
    if (!ref) return;
    drawnRefs.add(ref);
    const g = gen.get(ref);
    const map = PIN_MAP[el.type] ?? g.nodes.map((_, k) => k);
    assert.equal(g.nodes.length, map.length, `${ref}: pin count`);
    g.nodes.forEach((gnet, k) => {
      const cnet = nodes.nodeOfTerminal(el, map[k]);
      if (g2c.has(gnet)) assert.equal(g2c.get(gnet), cnet, `${ref} pin ${k}: generator net "${gnet}" is drawn as two different nets`);
      if (c2g.has(cnet)) assert.equal(c2g.get(cnet), gnet, `${ref} pin ${k}: drawn net "${cnet}" joins generator nets "${c2g.get(cnet)}" and "${gnet}"`);
      g2c.set(gnet, cnet); c2g.set(cnet, gnet);
    });
  });
  // every generator card is drawn, and ground is ground
  for (const ref of gen.keys()) assert.ok(drawnRefs.has(ref), `generator part ${ref} is missing from the drawing`);
  assert.equal(g2c.get('0'), '0', 'ground is ground');
  // no stray nets in the drawing
  assert.deepEqual([...new Set(nodes.nodeNames)].sort(), [...c2g.keys()].sort(), 'no extra nets in the drawing');
  // labels carry the generator's net names where the generator has a net of that name
  for (const el of ed.els) if (el.type === 'LabeledNodeElm') assert.ok(g2c.has(String(el.value)), `label "${el.value}" is not a generator net`);
  // values
  const cdeck = parseCards(deck.text);
  ed.els.forEach((el, i) => {
    const ref = d.refs[i];
    if (!ref || !['ResistorElm', 'CapacitorElm', 'InductorElm'].includes(el.type)) return;
    const want = num(gen.get(ref).rest[0]);
    const got = num(cdeck.get(deck.refs.get(el.id)).rest[0]);
    assert.ok(Math.abs(got - want) <= 2e-6 * Math.abs(want), `${ref}: drawn ${got} vs generated ${want}`);
  });
}

console.log(`\n${n} layout tests passed`);
