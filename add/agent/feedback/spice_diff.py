"""
spice_diff.py - diff two SPICE netlists into DiffItems for diff_explainer.explain_changes.

Code finds the facts here; the LLM only phrases them (see diff_explainer.py).

Two matching modes
  name mode      parts are matched by reference name (R1, Rf, C1 ...), case-insensitive. Used when the edited text still
                 uses the generator's names, e.g. the user edited the netlist text box.
  value mode     used when the names clearly do not line up (the canvas renumbers parts R1, R2... and invents node
                 names). Parts are compared per type by their values only, with no identity and no connections. The
                 reply says so, because "which resistor changed" is then a guess for anything but a lone swap.

What is compared
  R, C, L        value (and, in name mode, the two nodes)
  other parts    nodes (name mode) and the rest of the card as text
  .subckt        compared as a whole; the body is never listed
  directives     .ac/.tran/.dc/.op/.options/.ic/.nodeset as text; .model per name; .param per name
Ignored: title (first line), comments, blank lines, .end, case, whitespace, 'gnd' vs '0'.

Not detected: renamed parts (read as removed + added), a part moved to other nodes in value mode.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .explainer import DiffItem

NAMES = {"r": "resistor", "c": "capacitor", "l": "inductor", "v": "voltage source", "i": "current source",
         "d": "diode", "q": "transistor", "m": "MOSFET", "j": "JFET", "x": "subcircuit instance",
         "s": "switch", "w": "switch", "b": "behavioural source", "e": "controlled source",
         "g": "controlled source", "f": "controlled source", "h": "controlled source", "k": "coupling",
         "u": "device", "z": "device", "t": "transmission line", "o": "device"}
VALUE_PARTS = {"r": ("resistance", "ohm"), "c": ("capacitance", "F"), "l": ("inductance", "H")}
NODE_COUNT = {"r": 2, "c": 2, "l": 2, "v": 2, "i": 2, "d": 2, "b": 2, "f": 2, "h": 2,
              "q": 3, "j": 3, "z": 3, "m": 4, "s": 4, "w": 2, "e": 4, "g": 4}
ANALYSES = (".ac", ".tran", ".dc", ".op", ".tf", ".noise", ".pz", ".sens", ".disto")
NAME_MATCH_MIN = 0.5      # below this share of baseline names found in the edit, switch to value mode
_SUFFIX = {"t": 1e12, "g": 1e9, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
_NUM = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)([a-z]*)$", re.I)


def spice_num(tok: str):
    """SPICE number -> float, or None if the token is not a plain number (a {expression}, a name, a model...)."""
    t = tok.strip().lower()
    m = _NUM.match(t)
    if not m:
        return None
    base, suf = float(m.group(1)), m.group(2)
    if not suf:
        return base
    if suf.startswith("meg"):
        return base * 1e6
    if suf.startswith("mil"):
        return base * 25.4e-6
    if suf[0] in _SUFFIX:
        return base * _SUFFIX[suf[0]]
    return base          # trailing unit letters such as 'ohm', 'f', 'h', 'hz': SPICE ignores them



_LIT = re.compile(r"(?<![A-Za-z0-9_.])[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?(?:meg|mil|[tgkmunpf])?(?![A-Za-z0-9_])", re.I)
REL_TOL = 1e-3            # the canvas writes 6 significant digits; a change below 0.1 % is not reported


def _skeleton(text: str):
    """(text with every number replaced by '#', [numbers]) so '1.59155e-7' and '1.591549431e-07' compare equal."""
    nums: list = []

    def sub(m):
        v = spice_num(m.group(0))
        if v is None:
            return m.group(0)
        nums.append(v)
        return "#"
    return _LIT.sub(sub, _norm(text)), nums


def same_text(a: str, b: str) -> bool:
    sa, na = _skeleton(a)
    sb, nb = _skeleton(b)
    return sa == sb and len(na) == len(nb) and all(math.isclose(x, y, rel_tol=REL_TOL, abs_tol=1e-30) for x, y in zip(na, nb))


def _canon_source(rest: list) -> str:
    """V/I source card -> 'dc ac wave' in a fixed order, so 'DC 0 AC 1 SIN(...)' equals 'SIN(...) AC 1'."""
    text = " ".join(rest)
    wave = re.search(r"\b(sin|pulse|exp|sffm|am|pwl|dc)\s*\(([^)]*)\)", text, re.I)
    body = text.replace(wave.group(0), " ") if wave else text
    ac = re.search(r"\bac\s+(\S+)(?:\s+(\S+))?", body, re.I)
    if ac:
        body = body.replace(ac.group(0), " ")
    dc = re.search(r"\bdc\s+(\S+)", body, re.I)
    dcv = dc.group(1) if dc else (body.split()[0] if body.split() else "0")
    parts = [f"dc {dcv}", f"ac {ac.group(1)}" if ac else "ac 0"]
    if wave:
        parts.append(f"{wave.group(1).lower()}({wave.group(2)})")
    return " ".join(parts)


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


class Netlist:
    def __init__(self, text: str):
        self.parts: dict = {}       # key (lower name) -> dict(name, kind, nodes, value, rest)
        self.subckts: dict = {}     # name -> normalised body
        self.models: dict = {}      # name -> normalised card
        self.params: dict = {}      # name -> normalised value
        self.directives: dict = {}  # first word -> normalised full line(s)
        self._parse(text)

    def _logical_lines(self, text: str) -> list:
        out: list = []
        lines = str(text or "").replace("\r", "").split("\n")
        for idx, raw in enumerate(lines):
            if idx == 0:
                continue                                  # the first line of a SPICE deck is the title
            line = raw.split(";")[0].rstrip() if ";" in raw else raw.rstrip()
            s = line.strip()
            if not s or s.startswith("*"):
                continue
            if s.startswith("+") and out:
                out[-1] += " " + s[1:].strip()
            else:
                out.append(s)
        return out

    def _parse(self, text: str) -> None:
        body: list = []
        sub = None
        for line in self._logical_lines(text):
            low = line.lower()
            if low.startswith(".subckt"):
                sub = low.split()[1] if len(low.split()) > 1 else "?"
                body = [_norm(line)]
                continue
            if low.startswith(".ends"):
                if sub is not None:
                    self.subckts[sub] = "\n".join(body)
                sub, body = None, []
                continue
            if sub is not None:
                body.append(_norm(line))
                continue
            if low.startswith(".end") and low.split()[0] == ".end":
                continue
            if line[0] == ".":
                self._directive(line)
            else:
                self._part(line)

    def _directive(self, line: str) -> None:
        tok = _norm(line).split()
        word = tok[0]
        if word == ".model" and len(tok) > 1:
            self.models[tok[1]] = " ".join(tok[2:])
        elif word == ".param":
            for pair in re.findall(r"([A-Za-z_]\w*)\s*=\s*(\{[^}]*\}|\S+)", line):
                self.params[pair[0].lower()] = pair[1].lower()
        else:
            self.directives[word] = (self.directives.get(word, "") + " | " if word in self.directives else "") + _norm(line)

    def _part(self, line: str) -> None:
        tok = line.split()
        name = tok[0]
        kind = name[0].lower()
        args = tok[1:]
        if kind == "x":
            pos = []
            for t in args:
                if "=" in t:
                    break
                pos.append(t)
            nodes, rest = [n.lower() for n in pos[:-1]], [t.lower() for t in [pos[-1]] + args[len(pos):]] if pos else []
        else:
            n = NODE_COUNT.get(kind, 2)
            nodes, rest = [t.lower() for t in args[:n]], [t.lower() for t in args[n:]]
        nodes = ["0" if x == "gnd" else x for x in nodes]
        value = None
        if kind in VALUE_PARTS and rest:
            value = spice_num(rest[0])
        self.parts[name.lower()] = {"name": name, "kind": kind, "nodes": nodes, "value": value, "rest": rest}


def component_count(text: str) -> int:
    return len(Netlist(text).parts)


def _same_value(a, b) -> bool:
    return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=1e-30)


def _text_item(label: str, param: str, old, new) -> DiffItem:
    if old is None:
        return DiffItem(label=label, kind="added", param=param, new=new)
    if new is None:
        return DiffItem(label=label, kind="removed", param=param, old=old)
    return DiffItem(label=label, kind="changed", param=param, old=old, new=new)


def _part_text(p: dict) -> str:
    return _canon_source(p["rest"]) if p["kind"] in "vi" else " ".join(p["rest"])


def _pair_parts(a: Netlist, b: Netlist, exact: bool = False) -> tuple:
    """(pairs, only_a, only_b). Same name -> pair. Then, unless `exact` (identities are known), per part type one
    leftover on each side -> pair (renamed)."""
    pairs = [(pa, b.parts[k], False) for k, pa in a.parts.items() if k in b.parts]
    left_a = [p for k, p in a.parts.items() if k not in b.parts]
    left_b = [p for k, p in b.parts.items() if k not in a.parts]
    for kind in ([] if exact else sorted({p["kind"] for p in left_a})):
        la = [p for p in left_a if p["kind"] == kind]
        lb = [p for p in left_b if p["kind"] == kind]
        if len(la) == 1 and len(lb) == 1:
            pairs.append((la[0], lb[0], True))
            left_a.remove(la[0])
            left_b.remove(lb[0])
    return pairs, left_a, left_b


def _name_mode(a: Netlist, b: Netlist, exact: bool = False) -> list:
    items: list = []
    pairs, only_a, only_b = _pair_parts(a, b, exact)
    fwd, rev = {"0": "0"}, {"0": "0"}          # baseline node -> workspace node: node NAMES may differ, wiring may not

    def fits(order: list, cur: list) -> bool:
        return len(order) == len(cur) and all(fwd.get(x, y) == y and rev.get(y, x) == x for x, y in zip(order, cur))

    for pa, pb, renamed in pairs:
        label = pa["name"]
        tag = f"now named {pb['name']}" if renamed else ""
        orders = [pa["nodes"]] + ([pa["nodes"][::-1]] if pa["kind"] in "rl" and len(pa["nodes"]) == 2 else [])
        ok = next((o for o in orders if fits(o, pb["nodes"])), None)
        if ok is None:
            items.append(DiffItem(label=label, kind="topology", param="connection",
                                  note="; ".join(x for x in (f"pins {' '.join(pa['nodes'])} no longer match the rest of the wiring", tag) if x)))
        else:
            for x, y in zip(ok, pb["nodes"]):
                fwd[x], rev[y] = y, x
        if pa["kind"] in VALUE_PARTS and pa["value"] is not None and pb["value"] is not None:
            if not _same_value(pa["value"], pb["value"]):
                param, unit = VALUE_PARTS[pa["kind"]]
                items.append(DiffItem(label=label, kind="changed", param=param, old=pa["value"], new=pb["value"],
                                      unit=unit, note=tag))
            if not same_text(" ".join(pa["rest"][1:]), " ".join(pb["rest"][1:])):
                items.append(DiffItem(label=label, kind="changed", param="settings",
                                      old=" ".join(pa["rest"][1:]) or "-", new=" ".join(pb["rest"][1:]) or "-"))
        elif not same_text(_part_text(pa), _part_text(pb)):
            param = "source" if pa["kind"] in "vi" else "settings"
            items.append(DiffItem(label=label, kind="changed", param=param, old=_part_text(pa) or "-",
                                  new=_part_text(pb) or "-", note=tag))
        elif tag and ok is not None:
            pass                                   # renamed only: not a change the user made to the circuit
    items += [_removed(p["name"], p) for p in only_a]
    items += [_added(p["name"], p) for p in only_b]
    return items


def _desc(p: dict) -> str:
    if p["kind"] in VALUE_PARTS and p["value"] is not None:
        return VALUE_PARTS[p["kind"]][0]
    return "settings"


def _added(label: str, p: dict) -> DiffItem:
    if p["kind"] in VALUE_PARTS and p["value"] is not None:
        param, unit = VALUE_PARTS[p["kind"]]
        return DiffItem(label=label, kind="added", param=param, new=p["value"], unit=unit,
                        note=f"{NAMES.get(p['kind'], 'part')} between {' '.join(p['nodes'])}")
    return DiffItem(label=label, kind="added", param="settings", new=_part_text(p) or "-",
                    note=f"{NAMES.get(p['kind'], 'part')} on {' '.join(p['nodes'])}")


def _removed(label: str, p: dict) -> DiffItem:
    if p["kind"] in VALUE_PARTS and p["value"] is not None:
        param, unit = VALUE_PARTS[p["kind"]]
        return DiffItem(label=label, kind="removed", param=param, old=p["value"], unit=unit,
                        note=f"{NAMES.get(p['kind'], 'part')} between {' '.join(p['nodes'])}")
    return DiffItem(label=label, kind="removed", param="settings", old=_part_text(p) or "-",
                    note=f"{NAMES.get(p['kind'], 'part')} on {' '.join(p['nodes'])}")


def _value_key(p: dict):
    if p["kind"] in VALUE_PARTS and p["value"] is not None:
        return float(f"{p['value']:.6g}")
    return _part_text(p)


def _value_mode(a: Netlist, b: Netlist) -> list:
    """No identity: per part type, compare the multisets of values. A lone swap within a type is a 'changed'."""
    items: list = []
    for kind in sorted({p["kind"] for p in [*a.parts.values(), *b.parts.values()]}):
        ca = Counter(_value_key(p) for p in a.parts.values() if p["kind"] == kind)
        cb = Counter(_value_key(p) for p in b.parts.values() if p["kind"] == kind)
        gone, new = list((ca - cb).elements()), list((cb - ca).elements())
        noun = NAMES.get(kind, "part")
        if len(gone) == 1 and len(new) == 1:
            if kind in VALUE_PARTS:
                param, unit = VALUE_PARTS[kind]
                items.append(DiffItem(label=f"the {noun} that was {_fmt(gone[0])}", kind="changed", param=param,
                                      old=gone[0], new=new[0], unit=unit))
            else:
                items.append(DiffItem(label=f"one {noun}", kind="changed", param="settings", old=gone[0], new=new[0]))
            continue
        for v in gone:
            items.append(_gen(noun, kind, "removed", v))
        for v in new:
            items.append(_gen(noun, kind, "added", v))
    return items


def _fmt(v) -> str:
    from .explainer import fmt_si
    return fmt_si(float(v)) if isinstance(v, (int, float)) else str(v)


def _gen(noun: str, kind: str, how: str, v) -> DiffItem:
    if kind in VALUE_PARTS:
        param, unit = VALUE_PARTS[kind]
        kw = {"old": v} if how == "removed" else {"new": v}
        return DiffItem(label=f"a {noun} of {_fmt(v)}{unit}", kind=how, param=param, unit=unit, **kw)
    kw = {"old": v} if how == "removed" else {"new": v}
    return DiffItem(label=f"a {noun}", kind=how, param="settings", **kw)


def _shared(a: Netlist, b: Netlist) -> list:
    items: list = []
    for name in sorted(set(a.subckts) | set(b.subckts)):
        sa, sb = a.subckts.get(name), b.subckts.get(name)
        label = f"subcircuit {name}"
        if sa is None:
            items.append(DiffItem(label=label, kind="added", param="definition"))
        elif sb is None:
            items.append(DiffItem(label=label, kind="removed", param="definition"))
        elif not same_text(sa, sb):
            items.append(DiffItem(label=label, kind="changed", param="definition", note="its definition was edited"))
    for name in sorted(set(a.models) | set(b.models)):
        ma, mb = a.models.get(name), b.models.get(name)
        if (ma is None) != (mb is None) or (ma is not None and not same_text(ma, mb)):
            items.append(_text_item(f"model {name}", "model card", ma, mb))
    for name in sorted(set(a.params) | set(b.params)):
        pa, pb = a.params.get(name), b.params.get(name)
        if (pa is None) != (pb is None) or (pa is not None and not same_text(pa, pb)):
            na, nb = (spice_num(pa) if pa else None), (spice_num(pb) if pb else None)
            if na is not None and nb is not None:
                items.append(DiffItem(label=f".param {name}", kind="changed", param="value", old=na, new=nb))
            else:
                items.append(_text_item(f".param {name}", "value", pa, pb))
    for word in sorted(set(a.directives) | set(b.directives)):
        da, db = a.directives.get(word), b.directives.get(word)
        if (da is None) != (db is None) or (da is not None and not same_text(da, db)):
            param = "analysis" if word in ANALYSES else "setting"
            items.append(_text_item(word, param, da, db))
    return items


def match_mode(base_text: str, cur_text: str) -> str:
    """'name' when the edit still uses the generator's part names, else 'value' (see the module docstring)."""
    a, b = Netlist(base_text), Netlist(cur_text)
    if not a.parts:
        return "name"
    return "name" if sum(1 for k in a.parts if k in b.parts) / len(a.parts) >= NAME_MATCH_MIN else "value"


VALUE_MODE_NOTE = ("Part names in your workspace differ from the generated circuit, so parts were compared by value only. "
                   "Connections were not compared, and which part changed is a best match.")


def _relabel(cur: Netlist, base: Netlist, base_refs: dict, cur_refs: dict) -> None:
    """Give every workspace part the name it had in the baseline, found through the canvas element id. A part whose id
    is not in the baseline is new and keeps its own name (prefixed 'new ' if that name is already taken)."""
    base_name = {str(i): r for i, r in base_refs.items()}
    id_of = {str(r).lower(): str(i) for i, r in cur_refs.items()}
    parts: dict = {}
    for key, p in cur.parts.items():
        ident = id_of.get(key)
        if ident is not None and ident in base_name:
            name = base_name[ident]
            parts[name.lower()] = dict(p, name=name)
        else:
            name = f"new {p['name']}" if key in base.parts else p["name"]
            parts["~new~" + name.lower()] = dict(p, name=name)
    cur.parts = parts


def diff_netlists(base_text: str, cur_text: str, base_refs: dict | None = None, cur_refs: dict | None = None) -> list:
    """DiffItems describing how cur_text differs from base_text. Raises ValueError if either has no parts at all.

    base_refs / cur_refs: {canvas element id: part name} for each text (the canvas builder returns this map). When both
    are given, parts are matched by element id, which stays right when the canvas renumbers parts after a delete."""
    a, b = Netlist(base_text), Netlist(cur_text)
    if not a.parts:
        raise ValueError("the saved baseline netlist has no circuit parts")
    if not b.parts:
        raise ValueError("the workspace netlist has no circuit parts")
    exact = bool(base_refs) and bool(cur_refs)
    if exact:
        _relabel(b, a, base_refs, cur_refs)
    by_name = exact or match_mode(base_text, cur_text) == "name"
    return (_name_mode(a, b, exact) if by_name else _value_mode(a, b)) + _shared(a, b)
