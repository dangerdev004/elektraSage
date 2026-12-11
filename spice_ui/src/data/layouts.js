// Hand-made drawings for circuits the SPICE agent generates (the spice_tier functions).
//
// The generator only returns netlist text, so each circuit here has a fixed layout (part positions on the 16 px
// grid). The VALUES are not copied: they are read from the generated netlist by reference name (R1, C1, Rf ...),
// so the drawing always shows what the agent actually generated. Nothing is guessed: if the netlist does not have
// the cards a layout expects, drawCircuit() returns null and the caller keeps only the editable netlist box.
//
// drawCircuit(name, netlistText) -> { title, elements, refs, notes } | null
//   elements: tuples for Editor.loadElements   refs: the netlist reference of each element (null for wires, labels...)
//   analysis: { type, params } read from the netlist's .tran / .ac / .dc / .op line (null if there is none the editor can run)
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
    const npins = { R: 2, C: 2, L: 2, V: 2, I: 2, D: 2, Q: 3, M: 4, X: 0 }[kind];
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

/** A SPICE number: 1e-6, 4.7e-9, 10k, 10n, 2Meg (SPICE reads "m" as milli, "meg" as mega). NaN if it is not one. */
export function spiceNum(text) {
  const t = String(text).replace(/^[A-Za-z]+=/, '').trim();
  const plain = Number(t);
  if (t !== '' && Number.isFinite(plain)) return plain;
  const m = /^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)([a-z]*)/i.exec(t);
  if (!m) return NaN;
  const low = m[2].toLowerCase();
  const mult = low.startsWith('meg') ? 1e6 : { t: 1e12, g: 1e9, k: 1e3, m: 1e-3, u: 1e-6, n: 1e-9, p: 1e-12, f: 1e-15 }[low[0]];
  return low === '' ? parseFloat(m[1]) : (mult === undefined ? parseFloat(m[1]) : parseFloat(m[1]) * mult);
}
const numOf = spiceNum;

/** The .model cards: name (lower case) -> { type, params: { IS: '1e-14', ... } } (parameter names upper case, values as written). */
export function parseModels(text) {
  const models = new Map();
  for (const raw of String(text ?? '').split(/\r?\n/)) {
    const m = /^\.model\s+(\S+)\s+(\w+)\s*\(?([^)]*)\)?/i.exec(raw.trim());
    if (!m) continue;
    const params = {};
    for (const t of m[3].split(/\s+/)) { const kv = /^([A-Za-z]\w*)=(.+)$/.exec(t); if (kv) params[kv[1].toUpperCase()] = kv[2]; }
    models.set(m[1].toLowerCase(), { type: m[2].toLowerCase(), params });
  }
  return models;
}

class Layout {
  constructor(cards, text) {
    this.cards = cards; this.text = String(text ?? ''); this.models = parseModels(text);
    this.elements = []; this.refs = []; this.notes = []; this.missing = []; this.aliases = {};
  }
  card(ref) {
    const c = this.cards.get(ref);
    if (!c) this.missing.push(ref);
    return c;
  }
  add(tuple, ref = null) { this.elements.push(tuple); this.refs.push(ref); }
  wire(x1, y1, x2, y2) { this.add(['WireElm', x1, y1, x2, y2]); }
  /** Wires through the points x1,y1, x2,y2, x3,y3 ... (a wire ends at every point, so other parts can join there). */
  path(...p) { for (let i = 0; i + 3 < p.length; i += 2) this.wire(p[i], p[i + 1], p[i + 2], p[i + 3]); }
  gnd(x, y) { this.add(['GroundElm', x, y, x, y + 16]); }
  label(x, y, name, dir = 'up') {
    const [dx, dy] = { up: [0, -16], right: [16, 0], left: [-16, 0], down: [0, 16] }[dir];
    this.add(['LabeledNodeElm', x, y, x + dx, y + dy, name]);
  }
  /** The editor reserves names such as n1; a net called n1 in the generator is labelled `name` in the drawing. */
  alias(net, name) { this.aliases[net] = name; }
  /** A two-pin R, C or L whose first netlist pin is at (x1, y1). The value comes from the netlist. */
  passive(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const kind = ref[0].toUpperCase();
    const type = { R: 'ResistorElm', C: 'CapacitorElm', L: 'InductorElm' }[kind];
    const unit = { R: 'Ω', C: 'F', L: 'H' }[kind];
    this.add([type, x1, y1, x2, y2, `${si(numOf(c.rest[0]))}${unit}`], ref);
  }
  /** A voltage source with + at (x1, y1). SIN and PULSE sources are drawn as a sine of the same size, frequency and offset. */
  source(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const text = c.rest.join(' ');
    let amp = 1; let freq = 1000; let off = 0;
    let m = /SIN\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)/i.exec(text);
    if (m) {
      off = numOf(m[1]); amp = numOf(m[2]); freq = numOf(m[3]);
    } else if ((m = PULSE.exec(text))) {
      const lo = numOf(m[1]); const hi = numOf(m[2]);
      amp = (hi - lo) / 2; off = (hi + lo) / 2; freq = 1 / numOf(m[7]);
      this.notes.push(`${ref}: the generator uses a pulse (${m[1]} to ${m[2]} V); the drawing has a sine of the same size and frequency.`);
    } else {
      this.notes.push(`${ref}: source "${text}" is not drawn exactly (a 1 V, 1 kHz sine is shown).`);
    }
    this.add(['ACVoltageElm', x1, y1, x2, y2, `${si(amp)} V, ${si(freq)} Hz`, off !== 0 ? { offset: si(off) } : undefined], ref);
  }
  /** A DC supply with + at (x1, y1). */
  dc(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const m = /^(?:DC\s+)?(\S+)/i.exec(c.rest.join(' '));
    this.add(['DCVoltageElm', x1, y1, x2, y2, `${si(numOf(m?.[1]))} V`], ref);
  }
  /** A logic-level pulse source (to ground) at (x, y), drawn with the editor's clock part (square wave from 0 V, starting high). */
  clock(ref, x, y) {
    const c = this.card(ref);
    if (!c) return;
    const m = PULSE.exec(c.rest.join(' '));
    if (!m) { this.missing.push(ref); return; }
    const v1 = numOf(m[1]); const v2 = numOf(m[2]); const tr = numOf(m[4]); const tf = numOf(m[5]); const pw = numOf(m[6]); const per = numOf(m[7]);
    const hi = Math.max(v1, v2);
    const high = (pw + (tr + tf) / 2) / per;
    const duty = Math.min(99, Math.max(1, Math.round(100 * (v2 > v1 ? high : 1 - high))));
    this.add(['ClockElm', x, y, x - 16, y, `${si(hi)} V, ${si(1 / per)} Hz`, { duty: String(duty) }], ref);
    this.notes.push(`${ref}: drawn with the editor's clock part, which starts at 0 V and has no delay.`);
  }
  diode(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const mod = this.models.get(String(c.rest[0]).toLowerCase());
    this.add(['DiodeElm', x1, y1, x2, y2, undefined, pick(mod?.params, ['IS', 'N', 'RS', 'CJO', 'TT'])], ref);
  }
  zener(ref, x1, y1, x2, y2) {
    const c = this.card(ref);
    if (!c) return;
    const mod = this.models.get(String(c.rest[0]).toLowerCase());
    const bv = numOf(mod?.params?.BV);
    if (!(bv > 0)) { this.missing.push(ref); return; }
    this.add(['ZenerElm', x1, y1, x2, y2, `${si(bv)} V`, pick(mod.params, ['IS', 'IBV'])], ref);
  }
  /** A BJT whose base is at (x, y); collector at (x+32, y-16) and emitter at (x+32, y+16) (swapped when mirrored). */
  bjt(ref, x, y, { pnp = false, mirror = false } = {}) {
    const c = this.card(ref);
    if (!c) return;
    const mod = this.models.get(String(c.rest[0]).toLowerCase());
    this.add([pnp ? 'PTransistorElm' : 'NTransistorElm', x, y, x + 32, y, undefined, pick(mod?.params, ['BF', 'BR', 'IS', 'VAF']), mirror], ref);
  }
  /** A level-1 MOSFET whose gate is at (x, y); drain at (x+32, y-16) and source at (x+32, y+16) (swapped when mirrored). */
  mos(ref, x, y, { pmos = false, mirror = false } = {}) {
    const c = this.card(ref);
    if (!c) return;
    const mod = this.models.get(String(c.rest[0]).toLowerCase());
    const params = pick(mod?.params, ['VTO', 'KP', 'LAMBDA']) ?? {};
    for (const t of c.rest.slice(1)) { const kv = /^(W|L)=(.+)$/i.exec(t); if (kv) params[kv[1].toUpperCase()] = kv[2]; }
    this.add([pmos ? 'PMosfetElm' : 'NMosfetElm', x, y, x + 32, y, undefined, Object.keys(params).length ? params : undefined, mirror], ref);
  }
  opamp(ref, x, y, params) {
    if (!this.card(ref)) return;
    this.add(['OpAmpElm', x, y, x + 64, y, undefined, params], ref);
  }
  /** The built-in 555: pins in the generator's order (GND TRIG OUT RESET CTRL THR DIS VCC). Body from (x, y) to (x+96, y). */
  timer(ref, x, y) {
    if (!this.card(ref)) return;
    this.add(['TimerElm', x, y, x + 96, y], ref);
  }
  /** Start-up values: the generator's .ic line(s) as a SPICE Directive part. Every net it names must have a label. */
  ic(x, y) {
    const lines = this.text.split(/\r?\n/).map((s) => s.trim()).filter((s) => /^\.ic\b/i.test(s));
    if (!lines.length) return;
    let t = lines.join('\n');
    for (const [net, name] of Object.entries(this.aliases)) t = t.replace(new RegExp(`V\\(${net}\\)`, 'gi'), `V(${name})`);
    this.add(['DirectiveElm', x, y, x + 48, y, t]);
  }
}

const PULSE = /PULSE\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)/i;
/** The listed keys of a model's parameter table (undefined when none are there). */
function pick(params, keys) {
  const out = {};
  for (const k of keys) if (params?.[k] !== undefined) out[k] = params[k];
  return Object.keys(out).length ? out : undefined;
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


// ---- op-amp filters and stages -----------------------------------------------------------------------------------

const ALLPASS = (L) => {
  L.source('Vin', 96, 208, 96, 288); L.gnd(96, 288);
  L.path(96, 208, 144, 208, 144, 160, 144, 96);
  L.label(144, 160, 'in', 'left');
  L.passive('Rg1', 144, 96, 224, 96);
  L.wire(224, 96, 256, 96);
  L.passive('Rg2', 256, 96, 352, 96);
  L.path(256, 96, 256, 176, 320, 176);
  L.path(352, 96, 416, 96, 416, 192);
  L.opamp('XU1', 320, 192);
  L.path(384, 192, 416, 192, 448, 192);
  L.label(448, 192, 'out', 'right');
  L.passive('R1', 144, 208, 224, 208);
  L.path(224, 208, 272, 208, 320, 208);
  L.passive('C1', 272, 208, 272, 288); L.gnd(272, 288);
};

/** Multiple-feedback 2nd-order filter. rin: in->a, shunt: a->ground, top: a->out, mid: a->b, fb: b->out. */
const mfb = (rin, shunt, top, mid, fb) => (L) => {
  L.source('Vin', 96, 176, 96, 256); L.gnd(96, 256);
  L.wire(96, 176, 112, 176); L.label(112, 176, 'in'); L.wire(112, 176, 144, 176);
  L.passive(rin, 144, 176, 224, 176);
  L.wire(224, 176, 256, 176);
  L.passive(shunt, 256, 176, 256, 256); L.gnd(256, 256);
  L.wire(256, 176, 256, 64);
  L.passive(top, 256, 64, 368, 64);
  L.path(368, 64, 480, 64, 480, 128, 480, 192);
  L.passive(mid, 256, 176, 336, 176);
  L.wire(336, 176, 384, 176);
  L.passive(fb, 336, 176, 336, 128);
  L.wire(336, 128, 480, 128);
  L.opamp('XU1', 384, 192);
  L.wire(448, 192, 480, 192); L.label(480, 192, 'out', 'right');
  L.wire(384, 208, 384, 240); L.gnd(384, 240);
};

const DIFFAMP = (L) => {
  L.source('V1', 64, 144, 64, 224); L.gnd(64, 224);
  L.wire(64, 144, 80, 144); L.label(80, 144, 'in1'); L.wire(80, 144, 112, 144);
  L.passive('R1', 112, 144, 192, 144);
  L.path(192, 144, 256, 144, 256, 176, 320, 176);
  L.wire(256, 144, 256, 64);
  L.passive('Rf', 256, 64, 368, 64);
  L.path(368, 64, 416, 64, 416, 192);
  L.opamp('XU1', 320, 192);
  L.wire(384, 192, 416, 192); L.label(416, 192, 'out', 'right');
  L.source('V2', 64, 352, 64, 432); L.gnd(64, 432);
  L.wire(64, 352, 80, 352); L.label(80, 352, 'in2'); L.wire(80, 352, 112, 352);
  L.passive('R3', 112, 352, 192, 352);
  L.path(192, 352, 256, 352, 256, 208, 320, 208);
  L.passive('R4', 256, 352, 256, 432); L.gnd(256, 432);
};

/** Sallen-Key 2nd-order filter with gain. s1: in->a, s2: a->b, fb: a->out, sh: b->ground. */
const sallenKey = (s1, s2, fb, sh) => (L) => {
  L.source('Vin', 96, 208, 96, 288); L.gnd(96, 288);
  L.wire(96, 208, 112, 208); L.label(112, 208, 'in'); L.wire(112, 208, 128, 208);
  L.passive(s1, 128, 208, 192, 208);
  L.wire(192, 208, 208, 208);
  L.passive(s2, 208, 208, 288, 208);
  L.wire(288, 208, 384, 208);
  L.passive(sh, 288, 208, 288, 288); L.gnd(288, 288);
  L.passive(fb, 208, 208, 208, 112);
  L.path(208, 112, 208, 48, 480, 48, 480, 96);
  L.opamp('XU1', 384, 192);
  L.path(384, 176, 368, 176, 368, 144, 368, 96);
  L.passive('Rg', 368, 144, 304, 144); L.gnd(304, 144);
  L.passive('Rf', 480, 96, 368, 96);
  L.path(480, 96, 480, 192);
  L.wire(448, 192, 480, 192); L.label(480, 192, 'out', 'right');
};

const TWIN_T = (L) => {
  L.source('Vin', 64, 208, 64, 288); L.gnd(64, 288);
  L.wire(64, 208, 96, 208); L.label(96, 208, 'in'); L.wire(96, 208, 112, 208);
  L.path(112, 128, 112, 208, 112, 288);
  L.passive('Ra', 112, 128, 192, 128);
  L.wire(192, 128, 224, 128);
  L.passive('C3', 224, 128, 224, 208); L.gnd(224, 208);
  L.passive('Rb', 224, 128, 304, 128);
  L.wire(304, 128, 352, 128);
  L.passive('Ca', 112, 288, 192, 288);
  L.wire(192, 288, 224, 288);
  L.passive('R3', 224, 288, 224, 368); L.gnd(224, 368);
  L.passive('Cb', 224, 288, 304, 288);
  L.wire(304, 288, 352, 288);
  L.path(352, 128, 352, 208, 352, 288);
  L.label(352, 208, 'out', 'right');
};

const BINARY_DAC = (L) => {
  [96, 144, 192, 240].forEach((y, i) => {
    L.clock(`Vb${i}`, 112, y);
    L.wire(112, y, 128, y);
    L.passive(`R${i}`, 128, y, 208, y);
    L.wire(208, y, 224, y);
  });
  L.path(224, 96, 224, 144, 224, 192, 224, 240);
  L.wire(224, 192, 320, 192);
  L.opamp('XU1', 320, 208);
  L.wire(320, 224, 320, 256); L.gnd(320, 256);
  L.wire(224, 96, 224, 48);
  L.passive('Rf', 336, 48, 224, 48);
  L.path(336, 48, 400, 48, 400, 208);
  L.path(384, 208, 400, 208);
  L.label(400, 208, 'out', 'right');
};

// ---- oscillators and the Schmitt trigger -------------------------------------------------------------------------

const PHASE_SHIFT = (L) => {
  L.alias('n1', 'p1');
  L.opamp('XU1', 320, 192);
  L.path(320, 176, 288, 176, 288, 96);
  L.passive('Rf', 400, 96, 288, 96);
  L.path(400, 96, 448, 96, 448, 192, 448, 336);
  L.wire(384, 192, 448, 192); L.label(448, 192, 'out', 'right');
  L.wire(320, 208, 320, 240); L.gnd(320, 240);
  L.passive('C1', 448, 336, 368, 336);
  L.passive('R1', 368, 336, 368, 416); L.gnd(368, 416);
  L.label(368, 336, 'p1');
  L.passive('C2', 368, 336, 288, 336);
  L.passive('R2', 288, 336, 288, 416); L.gnd(288, 416);
  L.passive('C3', 288, 336, 208, 336);
  L.passive('R3', 208, 336, 208, 240);
  L.path(208, 240, 208, 176, 288, 176);
  L.ic(64, 448);
};

const WIEN = (L) => {
  L.opamp('XU1', 320, 192);
  L.path(320, 176, 288, 176, 288, 96);
  L.passive('Rg', 288, 176, 208, 176); L.gnd(208, 176);
  L.passive('Rf2', 368, 96, 288, 96);
  L.path(368, 96, 368, 48, 368, 0);
  L.path(288, 96, 288, 48, 288, 0);
  L.diode('D1', 368, 48, 288, 48);
  L.diode('D2', 288, 0, 368, 0);
  L.passive('Rf1', 448, 96, 368, 96);
  L.path(448, 96, 448, 192, 448, 336);
  L.wire(384, 192, 448, 192); L.label(448, 192, 'out', 'right');
  L.passive('R1', 448, 336, 368, 336);
  L.passive('C1', 368, 336, 288, 336);
  L.passive('R2', 288, 336, 288, 416); L.gnd(288, 416);
  L.wire(288, 336, 240, 336);
  L.passive('C2', 240, 336, 240, 416); L.gnd(240, 416);
  L.path(288, 336, 288, 272, 288, 208, 320, 208);
  L.label(288, 272, 'inp', 'left');
  L.ic(64, 448);
};

/** Triangle (Rint) and sawtooth (two diode branches) generators: integrator + Schmitt-type comparator. */
const oscillator = (saw) => (L) => {
  const wave = saw ? 'saw' : 'tri';
  L.opamp('XU1', 256, 256);
  L.path(256, 240, 224, 240, 224, 176);
  L.passive('C1', 224, 176, 384, 176);
  L.path(320, 256, 384, 256);
  L.path(384, 176, 384, 256, 384, 336);
  L.label(384, 256, wave, 'right');
  L.wire(256, 272, 256, 304); L.gnd(256, 304);
  L.passive('R1', 384, 336, 464, 336);
  L.path(464, 400, 464, 336, 464, 272, 544, 272);
  L.passive('Rfb', 640, 400, 464, 400);
  L.opamp('XU2', 544, 256);
  L.wire(544, 240, 528, 240); L.gnd(528, 240);
  L.wire(608, 256, 640, 256);
  L.label(640, 256, 'sq', 'right');
  if (saw) {
    L.path(640, 64, 640, 112, 640, 256, 640, 400);
    L.diode('Dfall', 640, 112, 560, 112);
    L.passive('Rfall', 560, 112, 464, 112);
    L.passive('Rrise', 464, 64, 560, 64);
    L.diode('Drise', 560, 64, 640, 64);
    L.wire(464, 64, 464, 112);
    L.label(560, 112, 'a1', 'down'); L.label(560, 64, 'b1', 'up');
  } else {
    L.path(640, 112, 640, 256, 640, 400);
    L.passive('Rint', 640, 112, 544, 112);
  }
  L.path(saw ? 464 : 544, 112, 160, 112, 160, 176, 160, 240, 224, 240);
  L.label(160, 176, 'ni', 'left');
  L.ic(64, 448);
};

const SCHMITT = (L) => {
  L.source('Vnz', 64, 96, 64, 176);
  L.source('Vsw', 64, 176, 64, 256); L.gnd(64, 256);
  L.label(64, 176, 'sw', 'left');
  L.wire(64, 96, 96, 96); L.label(96, 96, 'in');
  L.path(96, 96, 304, 96, 304, 176, 352, 176);
  L.opamp('XU1', 352, 192);
  L.wire(288, 208, 352, 208);
  L.path(288, 208, 288, 240, 288, 272);
  L.dc('Vcc', 160, 240, 160, 320); L.gnd(160, 320);
  L.wire(160, 240, 192, 240);
  L.passive('R2', 192, 240, 288, 240);
  L.passive('R3', 288, 272, 288, 352); L.gnd(288, 352);
  L.path(416, 192, 448, 192, 448, 272);
  L.label(448, 192, 'out', 'right');
  L.passive('Rf', 448, 272, 352, 272);
  L.wire(352, 272, 288, 272);
};

const REGULATOR = (L) => {
  L.source('Vin', 64, 128, 64, 208); L.gnd(64, 208);
  L.path(64, 128, 112, 128, 160, 128, 432, 128);
  L.label(112, 128, 'vin');
  L.passive('Rz', 160, 128, 160, 208);
  L.zener('Dz', 160, 288, 160, 208); L.gnd(160, 288);
  L.path(160, 208, 224, 208, 224, 240, 272, 240);
  L.opamp('XU1', 272, 224);
  L.wire(272, 208, 256, 208); L.label(256, 208, 'fb');
  L.wire(336, 224, 400, 224);
  L.bjt('Q1', 400, 224);
  L.wire(432, 208, 432, 128);
  L.path(432, 240, 432, 288, 480, 288, 576, 288, 672, 288);
  L.passive('R1', 480, 288, 480, 368);
  L.label(480, 368, 'fb', 'left');
  L.passive('R2', 480, 368, 480, 448); L.gnd(480, 448);
  L.passive('Cout', 576, 288, 576, 368); L.gnd(576, 368);
  L.passive('RL', 672, 288, 672, 368); L.gnd(672, 368);
  L.label(672, 288, 'out', 'right');
};

// ---- transistor circuits -----------------------------------------------------------------------------------------

const CMOS = (L) => {
  L.source('Vin', 64, 240, 64, 320); L.gnd(64, 320);
  L.path(64, 240, 112, 240, 160, 240);
  L.label(112, 240, 'in');
  L.path(192, 176, 160, 176, 160, 240, 160, 304, 192, 304);
  L.mos('Mp', 192, 176, { pmos: true, mirror: true });
  L.mos('Mn', 192, 304);
  L.dc('Vdd', 64, 96, 64, 176); L.gnd(64, 176);
  L.path(64, 96, 160, 96, 224, 96, 224, 160);
  L.label(160, 96, 'vdd');
  L.path(224, 192, 224, 240, 224, 288);
  L.path(224, 240, 288, 240);
  L.passive('CL', 288, 240, 288, 320); L.gnd(288, 320);
  L.label(288, 240, 'out', 'right');
  L.wire(224, 320, 224, 352); L.gnd(224, 352);
};

/** The bias divider, input coupling and supply shared by the two single-transistor amplifiers. */
const biasNetwork = (L) => {
  L.dc('Vcc', 64, 96, 64, 176); L.gnd(64, 176);
  L.path(64, 96, 160, 96, 256, 96, 352, 96);
  L.label(160, 96, 'vcc');
  L.passive('R1', 256, 96, 256, 160);
  L.path(256, 160, 256, 240, 320, 240);
  L.passive('R2', 256, 240, 256, 320); L.gnd(256, 320);
  L.source('Vin', 96, 240, 96, 320); L.gnd(96, 320);
  L.path(96, 240, 112, 240, 160, 240); L.label(112, 240, 'in');
  L.passive('Cin', 160, 240, 224, 240);
  L.wire(224, 240, 256, 240);
  L.bjt('Q1', 320, 240);
};

const BJT_CE = (L) => {
  biasNetwork(L);
  L.passive('Rc', 352, 96, 352, 160);
  L.path(352, 160, 352, 192, 352, 224);
  L.passive('Cout', 352, 192, 432, 192);
  L.wire(432, 192, 464, 192);
  L.passive('RL', 464, 192, 464, 272); L.gnd(464, 272);
  L.label(464, 192, 'out', 'right');
  L.wire(352, 256, 352, 272);
  L.passive('Re', 352, 272, 352, 352); L.gnd(352, 352);
};

const BJT_EF = (L) => {
  biasNetwork(L);
  L.wire(352, 224, 352, 96);
  L.wire(352, 256, 352, 272); L.label(352, 272, 'out', 'right');
  L.passive('Re', 352, 272, 352, 352); L.gnd(352, 352);
};

const CLASS_B = (L) => {
  L.dc('Vcc', 64, 96, 64, 176); L.gnd(64, 176);
  L.path(64, 96, 160, 96, 256, 96); L.label(160, 96, 'vcc');
  L.bjt('Q1', 224, 176);
  L.wire(256, 160, 256, 96);
  L.bjt('Q2', 224, 272, { pnp: true, mirror: true });
  L.path(256, 192, 256, 224, 256, 256);
  L.wire(256, 224, 320, 224);
  L.passive('RL', 320, 224, 320, 304); L.gnd(320, 304);
  L.label(320, 224, 'out', 'right');
  L.path(224, 176, 192, 176, 192, 224, 192, 272, 224, 272);
  L.source('Vin', 96, 224, 96, 304); L.gnd(96, 304);
  L.path(96, 224, 128, 224, 192, 224); L.label(128, 224, 'in');
  L.dc('Vee', 64, 368, 64, 448); L.gnd(64, 448);
  L.path(64, 368, 160, 368, 256, 368); L.label(160, 368, 'vee');
  L.wire(256, 288, 256, 368);
};

const RECTIFIER = (L) => {
  L.diode('D1', 192, 224, 192, 160);
  L.diode('D2', 352, 224, 352, 160);
  L.diode('D3', 192, 288, 192, 224);
  L.diode('D4', 352, 288, 352, 224);
  L.wire(192, 160, 192, 128); L.wire(352, 160, 352, 128);
  L.path(192, 128, 272, 128, 352, 128, 432, 128, 496, 128);
  L.label(272, 128, 'out');
  L.passive('C1', 432, 128, 432, 208); L.gnd(432, 208);
  L.passive('RL', 496, 128, 496, 208); L.gnd(496, 208);
  L.path(192, 288, 192, 320, 272, 320, 352, 320, 352, 288);
  L.gnd(272, 320);
  L.path(192, 224, 144, 224, 144, 400, 240, 400);
  L.passive('Rs', 320, 400, 240, 400);
  L.source('Vs', 320, 400, 400, 400);
  L.path(352, 224, 400, 224, 400, 336, 400, 400);
  L.passive('Rfloat', 400, 336, 480, 336); L.gnd(480, 336);
};

const MOS_CS = (L) => {
  L.dc('Vdd', 64, 96, 64, 176); L.gnd(64, 176);
  L.path(64, 96, 160, 96, 320, 96); L.label(160, 96, 'vdd');
  L.passive('Rd', 320, 96, 320, 160);
  L.path(320, 160, 320, 192, 320, 224);
  L.mos('M1', 288, 240);
  L.passive('Cout', 320, 192, 400, 192);
  L.wire(400, 192, 432, 192);
  L.passive('RL', 432, 192, 432, 240); L.gnd(432, 240);
  L.label(432, 192, 'out', 'right');
  L.source('Vin', 96, 240, 96, 320); L.gnd(96, 320);
  L.path(96, 240, 112, 240, 288, 240); L.label(112, 240, 'g');
  L.wire(320, 256, 320, 272);
  L.passive('Rs', 320, 272, 320, 352);
  L.passive('Cs', 448, 272, 448, 352);
  L.wire(320, 272, 448, 272);
  L.wire(320, 352, 320, 400); L.wire(448, 352, 448, 400);
  L.dc('Vss', 64, 400, 64, 480); L.gnd(64, 480);
  L.path(64, 400, 192, 400, 320, 400, 448, 400); L.label(192, 400, 'vss', 'down');
};

const MIRROR = (L) => {
  L.dc('Vdd', 96, 64, 96, 144); L.gnd(96, 144);
  L.path(96, 64, 160, 64, 256, 64); L.label(160, 64, 'vdd');
  L.passive('Rref', 256, 64, 256, 144);
  L.path(256, 144, 256, 192, 224, 192, 224, 240);
  L.path(256, 192, 352, 192, 352, 240);
  L.wire(256, 224, 256, 192);
  L.mos('M1', 224, 240);
  L.mos('M2', 352, 240);
  L.wire(256, 256, 256, 288); L.gnd(256, 288);
  L.wire(384, 256, 384, 288); L.gnd(384, 288);
  L.wire(384, 224, 384, 192);
  L.passive('RL', 384, 112, 384, 192);
  L.dc('Vout', 480, 112, 480, 192); L.gnd(480, 192);
  L.path(384, 112, 432, 112, 480, 112); L.label(432, 112, 'vo');
};

// ---- 555 timer circuits ------------------------------------------------------------------------------------------

/** Pins of the 555 at (320, 224): TRG (320,208) CTL (320,224) THR (320,240) OUT (416,224) RST (416,208) DIS (416,240) GND (368,272) VCC (368,176). */
const timerCommon = (L, raX) => {
  L.dc('Vcc', 96, 96, 96, 176); L.gnd(96, 176);
  L.path(96, 96, 160, 96, 368, 96, raX, 96);
  L.label(160, 96, 'vcc');
  L.timer('X1', 320, 224);
  L.wire(368, 176, 368, 96);
  L.wire(368, 272, 368, 288); L.gnd(368, 288);
  L.wire(320, 224, 240, 224);
  L.passive('Cc', 240, 224, 240, 304); L.gnd(240, 304);
  L.path(320, 240, 304, 240, 304, 336, 304, 352);
  L.label(304, 336, 'thr', 'right');
  L.passive('C1', 304, 352, 304, 432); L.gnd(304, 432);
  L.path(416, 208, 432, 208, 432, 160); L.label(432, 160, 'reset', 'right');
  L.dc('Vrst', raX + 128, 96, raX + 128, 176); L.gnd(raX + 128, 176);
  L.wire(raX + 128, 96, raX + 96, 96); L.label(raX + 96, 96, 'reset', 'left');
  L.path(416, 224, 480, 224, raX + 32, 224);
  L.label(480, 224, 'out', 'down');
  L.passive('Rload', raX + 32, 224, raX + 32, 304); L.gnd(raX + 32, 304);
};

const ASTABLE = (L) => {
  timerCommon(L, 544);
  L.path(320, 208, 304, 208, 304, 160);
  L.passive('Rtt', 224, 160, 304, 160);
  L.label(224, 160, 'thr', 'left');
  L.path(304, 352, 432, 352);
  L.passive('Rb', 432, 288, 432, 352);
  L.path(416, 240, 432, 240, 432, 288);
  L.label(432, 288, 'dis', 'right');
  L.passive('Ra', 544, 96, 544, 176);
  L.label(544, 176, 'dis', 'right');
};

const MONOSTABLE = (L) => {
  timerCommon(L, 544);
  L.path(320, 208, 304, 208, 304, 160, 256, 160);
  L.clock('Vtrig', 256, 160);
  L.path(304, 352, 432, 352);
  L.passive('Rtd', 432, 352, 432, 288);
  L.path(416, 240, 432, 240, 432, 288);
  L.passive('R1', 544, 96, 544, 176);
  L.label(544, 176, 'thr', 'right');
};

const BIT_NOTE = 'The generator\'s bit sources are pulses that start low; the editor\'s clock starts high, so the drawn input code counts down where the generator\'s counts up.';
const IC_NOTE = 'The generator starts from "uic" and capacitor IC= values, which the editor lacks; its start-up voltages are carried as a .ic directive.';
const MODEL_NOTE = 'Diode and transistor models carry the generator\'s main parameters; the rest stay at SPICE defaults.';
const OPAMP_NOTE = 'Op-amps are the editor\'s ideal op-amp (gain 100k, 15 V limit), as in the generator.';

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
  allpass_filter: { title: 'First-order all-pass filter', draw: ALLPASS },
  butterworth_lowpass_2nd: { title: 'Butterworth low-pass (2nd order, multiple feedback)', draw: mfb('R1', 'C1', 'R3', 'R2', 'C2') },
  butterworth_highpass_2nd: { title: 'Butterworth high-pass (2nd order, multiple feedback)', draw: mfb('C1', 'Rg', 'Cf', 'C2', 'Rf') },
  differential_amplifier: { title: 'Differential amplifier', draw: DIFFAMP },
  sallen_key_lowpass: { title: 'Sallen-Key low-pass', draw: sallenKey('R1', 'R2', 'C1', 'C2') },
  sallen_key_highpass: { title: 'Sallen-Key high-pass', draw: sallenKey('C1', 'C2', 'R1', 'R2') },
  twin_t_notch: { title: 'Twin-T notch filter', draw: TWIN_T },
  binary_weighted_dac: { title: 'Binary-weighted DAC', draw: BINARY_DAC, notes: [BIT_NOTE] },
  phase_shift_oscillator: { title: 'Phase-shift oscillator', draw: PHASE_SHIFT, notes: [IC_NOTE] },
  wien_bridge_oscillator: { title: 'Wien-bridge oscillator', draw: WIEN, notes: [IC_NOTE, MODEL_NOTE] },
  triangle_wave_oscillator: { title: 'Triangle-wave oscillator', draw: oscillator(false), notes: [IC_NOTE] },
  sawtooth_wave_oscillator: { title: 'Sawtooth-wave oscillator', draw: oscillator(true), notes: [IC_NOTE, MODEL_NOTE] },
  schmitt_trigger: { title: 'Schmitt trigger', draw: SCHMITT },
  linear_voltage_regulator: { title: 'Linear voltage regulator (op-amp, zener, pass transistor)', draw: REGULATOR, notes: [MODEL_NOTE] },
  cmos_inverter: { title: 'CMOS inverter', draw: CMOS, notes: [MODEL_NOTE] },
  bjt_common_emitter: { title: 'Common-emitter amplifier', draw: BJT_CE, notes: [MODEL_NOTE] },
  bjt_emitter_follower: { title: 'Emitter follower', draw: BJT_EF, notes: [MODEL_NOTE] },
  class_b_pushpull: { title: 'Class-B push-pull output stage', draw: CLASS_B, notes: [MODEL_NOTE] },
  full_wave_rectifier: { title: 'Full-wave bridge rectifier', draw: RECTIFIER, notes: ['The diode model\'s breakdown (BV, IBV) is not drawn; the other parameters are.'] },
  mosfet_common_source: { title: 'MOSFET common-source amplifier', draw: MOS_CS, notes: [MODEL_NOTE] },
  mosfet_current_mirror: { title: 'MOSFET current mirror', draw: MIRROR, notes: [MODEL_NOTE] },
  timer555_astable: {
    title: '555 astable oscillator', draw: ASTABLE,
    notes: ['The drawing uses the editor\'s built-in 555 model, not the generator\'s subcircuit; the frequency should agree closely but not exactly.'],
  },
  timer555_monostable: {
    title: '555 monostable (one-shot)', draw: MONOSTABLE,
    notes: ['The drawing uses the editor\'s built-in 555 model, not the generator\'s subcircuit.',
      'The trigger is the editor\'s 100 Hz clock: high, then low for 100 us. It also starts at 0 V, so the one-shot fires once at t = 0 and again at 9.9 ms (the generator fires at 0.2 ms). The run time is extended to 25 ms to show both.'],
    analysis: (a) => ({ ...a, params: { ...a.params, stop: '25m' } }),
  },
};

/** The analysis the generated netlist asks for, as the editor's { type, params } (tran, ac, dc and op; null otherwise). */
export function analysisFromNetlist(text) {
  for (const raw of String(text ?? '').split(/\r?\n/)) {
    const t = raw.trim().split(/\s+/);
    const cmd = t[0]?.toLowerCase();
    let a = null;
    if (cmd === '.tran' && t.length >= 3) a = { type: 'tran', params: { step: t[1], stop: t[2] } };
    else if (cmd === '.ac' && t.length >= 5) a = { type: 'ac', params: { sweep: t[1].toLowerCase(), points: t[2], fstart: t[3], fstop: t[4] } };
    else if (cmd === '.dc' && t.length >= 5) a = { type: 'dc', params: { source: t[1], start: t[2], stop: t[3], step: t[4] } };
    else if (cmd === '.op') a = { type: 'op', params: {} };
    if (a) return validateParams(a.type, a.params).length ? null : a;
  }
  return null;
}

/** The circuits that have a drawing. */
export const drawable = (name) => Object.prototype.hasOwnProperty.call(LAYOUTS, name);

const SOURCE_TYPES = new Set(['DCVoltageElm', 'RailElm', 'ACVoltageElm', 'ACRailElm', 'LogicInputElm', 'ClockElm']);

/** A DC sweep names a source. The editor calls its sources V1, V2 ... in drawing order, so translate the generator's name. */
function editorSourceName(L, name) {
  let k = 0;
  for (let i = 0; i < L.elements.length; i++) {
    if (SOURCE_TYPES.has(L.elements[i][0])) k++;
    if (L.refs[i] && L.refs[i].toLowerCase() === String(name).toLowerCase()) return SOURCE_TYPES.has(L.elements[i][0]) ? `V${k}` : null;
  }
  return null;
}

export function drawCircuit(name, netlistText) {
  if (!drawable(name)) return null;
  const spec = LAYOUTS[name];
  const L = new Layout(parseCards(netlistText), netlistText);
  spec.draw(L);
  if (L.missing.length) return null;
  // a start-up directive may only name nets that carry a label in the drawing
  const labels = new Set(L.elements.filter((e) => e[0] === 'LabeledNodeElm').map((e) => String(e[5]).toLowerCase()));
  for (const e of L.elements) {
    if (e[0] !== 'DirectiveElm') continue;
    for (const m of String(e[5]).matchAll(/V\(([^)]+)\)/gi)) if (!labels.has(m[1].toLowerCase())) return null;
  }
  let analysis = analysisFromNetlist(netlistText);
  if (analysis?.type === 'dc') {
    const source = editorSourceName(L, analysis.params.source);
    analysis = source ? { ...analysis, params: { ...analysis.params, source } } : null;
  }
  if (analysis && spec.analysis) analysis = spec.analysis(analysis);
  const notes = [...(spec.notes ?? []), ...L.notes];
  if (L.elements.some((e) => e[0] === 'OpAmpElm')) notes.push(OPAMP_NOTE);
  return { title: spec.title, elements: L.elements, refs: L.refs, analysis, notes, aliases: L.aliases };
}
