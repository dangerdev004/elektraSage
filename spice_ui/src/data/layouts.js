// Hand-made drawings for circuits the SPICE agent generates (the spice_tier functions).
//
// The generator only returns netlist text, so each circuit here has a fixed layout (part positions on the 16 px
// grid). The VALUES are not copied: they are read from the generated netlist by reference name (R1, C1, Rf ...),
// so the drawing always shows what the agent actually generated. Nothing is guessed: if the netlist does not have
// the cards a layout expects, drawCircuit() returns null and the caller keeps only the editable netlist box.
//
// drawCircuit(name, netlistText) -> { title, elements, refs, notes } | null
//   elements: tuples for Editor.loadElements   refs: the netlist reference of each element (null for wires, labels...)
//   analysis: { type, params } read from the netlist's .tran / .ac line (null if there is none the editor can run)
//   notes: things the drawing cannot show exactly (for example a pulse source drawn as a sine)

import { validateParams } from '../sim/analysis.js';

/** Parse the element cards of a netlist: ref -> { nodes: [...], rest: [...] }. Skips .subckt bodies and directives. */
export function parseCards(text) {
  const cards = new Map();
  let inSub = false;
  for (const raw of String(text ?? '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line[0] === '*') continue;
    const low = line.toLowerCase();
    if (low.startsWith('.subckt')) { inSub = true; continue; }
    if (low.startsWith('.ends')) { inSub = false; continue; }
    if (inSub || line[0] === '.' || line[0] === '+') continue;
    const tok = line.split(/\s+/);
    const ref = tok[0];
    const kind = ref[0].toUpperCase();
    const npins = { R: 2, C: 2, L: 2, V: 2, I: 2, D: 2, X: 0 }[kind];
    if (npins === undefined) continue;
    if (kind === 'X') {
      // X card: nodes..., subcircuit name, then optional name=value params
      const body = tok.slice(1).filter((t) => !t.includes('='));
      cards.set(ref, { nodes: body.slice(0, -1), rest: tok.slice(1).filter((t) => t.includes('=')), model: body[body.length - 1], kind });
    } else {
      cards.set(ref, { nodes: tok.slice(1, 1 + npins), rest: tok.slice(1 + npins), kind });
    }
  }
  return cards;
}

const SI = [[1e12, 'T'], [1e9, 'G'], [1e6, 'Meg'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'u'], [1e-9, 'n'], [1e-12, 'p']];
/** 1591.549 -> "1.59155k": engineering notation, 6 significant digits (a rounding error of about 1 part in a million). */
export function si(x) {
  if (!Number.isFinite(x)) return '';
  if (x === 0) return '0';
  const a = Math.abs(x);
  const [scale, suffix] = SI.find(([s]) => a >= s * 0.9999995) ?? SI[SI.length - 1];
  return `${Number((x / scale).toPrecision(6))}${suffix}`;
}

const numOf = (s) => Number(String(s).replace(/^[A-Za-z]+=/, ''));

class Layout {
  constructor(cards) { this.cards = cards; this.elements = []; this.refs = []; this.notes = []; this.missing = []; }
  card(ref) {
    const c = this.cards.get(ref);
    if (!c) this.missing.push(ref);
    return c;
  }
  add(tuple, ref = null) { this.elements.push(tuple); this.refs.push(ref); }
  wire(x1, y1, x2, y2) { this.add(['WireElm', x1, y1, x2, y2]); }
  gnd(x, y) { this.add(['GroundElm', x, y, x, y + 16]); }
  label(x, y, name, dir = 'up') {
    const [dx, dy] = { up: [0, -16], right: [16, 0], left: [-16, 0], down: [0, 16] }[dir];
    this.add(['LabeledNodeElm', x, y, x + dx, y + dy, name]);
  }
  /** A two-pin R, C or L whose first netlist pin is at (x1, y1). The value comes from the netlist. */
  passive(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const kind = ref[0].toUpperCase();
    const type = { R: 'ResistorElm', C: 'CapacitorElm', L: 'InductorElm' }[kind];
    const unit = { R: 'Ω', C: 'F', L: 'H' }[kind];
    this.add([type, x1, y1, x2, y2, `${si(numOf(c.rest[0]))}${unit}`], ref);
  }
  /** A voltage source with + at (x1, y1). SIN/PULSE sources are drawn as a sine of the same size and frequency. */
  source(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const text = c.rest.join(' ');
    let amp = 1; let freq = 1000;
    let m = /SIN\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)/i.exec(text);
    if (m) {
      amp = numOf(m[2]); freq = numOf(m[3]);
      if (numOf(m[1]) !== 0) this.notes.push(`${ref}: the generator's DC offset (${m[1]} V) is not drawn.`);
    } else if ((m = /PULSE\(\s*([^\s)]+)\s+([^\s)]+)\s+[^\s)]+\s+[^\s)]+\s+[^\s)]+\s+[^\s)]+\s+([^\s)]+)\s*\)/i.exec(text))) {
      amp = (numOf(m[2]) - numOf(m[1])) / 2; freq = 1 / numOf(m[3]);
      this.notes.push(`${ref}: the generator uses a pulse (${m[1]} to ${m[2]} V); the drawing has a sine of the same size and frequency.`);
    } else {
      this.notes.push(`${ref}: source "${text}" is not drawn exactly (a 1 V, 1 kHz sine is shown).`);
    }
    this.add(['ACVoltageElm', x1, y1, x2, y2, `${si(amp)} V, ${si(freq)} Hz`], ref);
  }
  opamp(ref, x, y, params) {
    if (!this.card(ref)) return;
    this.add(['OpAmpElm', x, y, x + 64, y, undefined, params], ref);
  }
}

// ---- layouts -----------------------------------------------------------------------------------------------------

/** RC / RL first-order filters: a series part from `in` to `out`, a shunt part from `out` to ground. */
function firstOrder(series, shunt) {
  return (L) => {
    L.source('Vin', 128, 160, 128, 256);
    L.gnd(128, 256);
    L.wire(128, 160, 160, 160);
    L.label(160, 160, 'in');
    L.wire(160, 160, 192, 160);
    L.passive(series, 192, 160, 288, 160);
    L.wire(288, 160, 352, 160);
    L.passive(shunt, 352, 160, 352, 256);
    L.wire(128, 256, 352, 256);
    L.wire(352, 160, 400, 160);
    L.label(400, 160, 'out', 'right');
    L.wire(400, 160, 432, 160);
  };
}

/** Extra op-amp settings in the X card (the differentiator sets gain=1000) carried over to the drawn part. */
function opampParams(L) {
  const m = /gain=(\S+)/i.exec((L.cards.get('XU1')?.rest ?? []).join(' '));
  return m ? { gain: m[1] } : undefined;
}

/** Inverting op-amp stage: Vin -- [in part] -- n1 -(+)- XU1 ; [feedback part] from n1 to out ; + input grounded. */
function invertingStage(inRef, fbRef) {
  return (L) => {
    L.source('Vin', 96, 176, 96, 256);
    L.gnd(96, 256);
    L.wire(96, 176, 112, 176);
    L.label(112, 176, 'in');
    L.wire(112, 176, 128, 176);
    L.passive(inRef, 128, 176, 208, 176);
    L.wire(208, 176, 224, 176);
    L.wire(224, 176, 256, 176);
    L.opamp('XU1', 256, 192, opampParams(L));
    L.wire(224, 176, 224, 128);
    L.passive(fbRef, 224, 128, 336, 128);
    L.wire(336, 128, 336, 192);
    L.wire(320, 192, 336, 192);
    L.wire(336, 192, 384, 192);
    L.label(384, 192, 'out', 'right');
    L.wire(256, 208, 256, 240);
    L.gnd(256, 240);
  };
}

const NONINVERTING = (L) => {
  L.source('Vin', 96, 208, 96, 288);
  L.gnd(96, 288);
  L.wire(96, 208, 224, 208);
  L.label(224, 208, 'in', 'down');
  L.wire(224, 208, 256, 208);
  L.opamp('XU1', 256, 192);
  L.wire(224, 176, 256, 176);
  L.wire(192, 176, 224, 176);
  L.passive('Rg', 192, 176, 112, 176);
  L.gnd(112, 176);
  L.wire(224, 176, 224, 128);
  L.passive('Rf', 336, 128, 224, 128);
  L.wire(336, 128, 336, 192);
  L.wire(320, 192, 336, 192);
  L.wire(336, 192, 384, 192);
  L.label(384, 192, 'out', 'right');
};

const FOLLOWER = (L) => {
  L.source('Vin', 96, 208, 96, 288);
  L.gnd(96, 288);
  L.wire(96, 208, 224, 208);
  L.label(224, 208, 'in', 'down');
  L.wire(224, 208, 256, 208);
  L.opamp('XU1', 256, 192);
  L.wire(224, 176, 256, 176);
  L.wire(224, 128, 224, 176);
  L.wire(224, 128, 336, 128);
  L.wire(336, 128, 336, 192);
  L.wire(320, 192, 336, 192);
  L.wire(336, 192, 352, 192);
  L.label(352, 192, 'out');
  L.wire(352, 192, 368, 192);
  L.passive('Rload', 368, 192, 368, 272);
  L.gnd(368, 272);
};

const SUMMING = (L) => {
  L.source('V1', 64, 112, 64, 192);
  L.gnd(64, 192);
  L.wire(64, 112, 80, 112);
  L.label(80, 112, 'in1');
  L.wire(80, 112, 112, 112);
  L.passive('R1', 112, 112, 192, 112);
  L.wire(192, 112, 224, 112);
  L.source('V2', 64, 336, 64, 416);
  L.gnd(64, 416);
  L.wire(64, 336, 80, 336);
  L.label(80, 336, 'in2');
  L.wire(80, 336, 112, 336);
  L.passive('R2', 112, 336, 192, 336);
  L.wire(192, 336, 224, 336);
  L.wire(224, 112, 224, 176);
  L.wire(224, 176, 224, 336);
  L.wire(224, 176, 256, 176);
  L.opamp('XU1', 256, 192);
  L.wire(224, 112, 224, 64);
  L.passive('Rf', 224, 64, 336, 64);
  L.wire(336, 64, 336, 192);
  L.wire(320, 192, 336, 192);
  L.wire(336, 192, 384, 192);
  L.label(384, 192, 'out', 'right');
  L.wire(256, 208, 256, 240);
  L.gnd(256, 240);
};

export const LAYOUTS = {
  rc_lowpass: { title: 'RC low-pass filter', draw: firstOrder('R1', 'C1') },
  rc_highpass: { title: 'RC high-pass filter', draw: firstOrder('C1', 'R1') },
  rl_lowpass: { title: 'RL low-pass filter', draw: firstOrder('L1', 'R1') },
  rl_highpass: { title: 'RL high-pass filter', draw: firstOrder('R1', 'L1') },
  inverting_amplifier: { title: 'Inverting amplifier', draw: invertingStage('Rin', 'Rf') },
  integrator: { title: 'Inverting integrator', draw: invertingStage('R1', 'C1'), notes: ['The generator sets an initial condition on C1 (IC=...) and runs with "uic"; the drawing starts from zero.'] },
  differentiator: { title: 'Inverting differentiator', draw: invertingStage('C1', 'Rf') },
  noninverting_amplifier: { title: 'Non-inverting amplifier', draw: NONINVERTING },
  voltage_follower: { title: 'Voltage follower', draw: FOLLOWER },
  summing_amplifier: { title: 'Inverting summing amplifier', draw: SUMMING },
};

/** The analysis the generated netlist asks for, as the editor's { type, params } (tran and ac only; null otherwise). */
export function analysisFromNetlist(text) {
  for (const raw of String(text ?? '').split(/\r?\n/)) {
    const t = raw.trim().split(/\s+/);
    const cmd = t[0]?.toLowerCase();
    let a = null;
    if (cmd === '.tran' && t.length >= 3) a = { type: 'tran', params: { step: t[1], stop: t[2] } };
    else if (cmd === '.ac' && t.length >= 5) a = { type: 'ac', params: { sweep: t[1].toLowerCase(), points: t[2], fstart: t[3], fstop: t[4] } };
    if (a) return validateParams(a.type, a.params).length ? null : a;
  }
  return null;
}

/** The circuits that have a drawing. */
export const drawable = (name) => Object.prototype.hasOwnProperty.call(LAYOUTS, name);

export function drawCircuit(name, netlistText) {
  if (!drawable(name)) return null;
  const spec = LAYOUTS[name];
  const L = new Layout(parseCards(netlistText));
  spec.draw(L);
  if (L.missing.length) return null;
  return { title: spec.title, elements: L.elements, refs: L.refs, analysis: analysisFromNetlist(netlistText), notes: [...(spec.notes ?? []), ...L.notes] };
}
