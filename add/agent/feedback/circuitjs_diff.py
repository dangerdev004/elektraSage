"""Diff two CircuitJS dumps (generated baseline vs current workspace) into DiffItems.

Runs on the circuit TEXT that CircuitJS already exports, using your existing parser
(agent.cascade.dump). No Java JSON export needed.

Matching has no stable component IDs to use (dumps carry none), so it works from position:
  1. same type at the same coordinates            -> same component (compare its values)
  2. leftover same-type parts within MOVE_MAX     -> same component, moved
  3. everything else                              -> removed / added
Wires are not matched one by one; their changes are summed into a single item.
Ground symbols, output markers, scopes, hints and header options are ignored.

Limits (be honest about them in the UI):
  * a component dragged far away reads as "removed" plus "added";
  * labels are positional ("resistor 2" = second resistor in the generated circuit), not names;
  * baseline and workspace must be in the same dump dialect (legacy or xml).
"""
from __future__ import annotations

import math
from typing import Optional

from agent.cascade import dump          # your existing parser (add/agent/cascade/dump.py)
from .explainer import DiffItem

MOVE_MAX = 160          # total Manhattan distance of both endpoints, in dump units (10 grid steps)
WIRE = "w"
IGNORED = {"g", "O"}    # ground symbol, output marker: not components

NAMES = {"r": "resistor", "c": "capacitor", "l": "inductor", "d": "diode", "z": "zener diode",
         "v": "voltage source", "170": "sweep source", "g": "ground", "O": "output marker",
         "a": "op-amp", "t": "transistor", "f": "MOSFET", "s": "switch", "150": "AND gate",
         "151": "NAND gate", "152": "OR gate", "153": "NOR gate", "154": "XOR gate"}
# legacy dumps: (index into Element.tail, parameter name, unit)
LEGACY_VALUE = {"r": (0, "resistance", "ohm"), "c": (0, "capacitance", "F"),
                "l": (0, "inductance", "H")}


def _name(etype: str) -> str:
    return NAMES.get(etype, f"element type {etype}")


def _is_component(e) -> bool:
    return e.type != WIRE and e.type not in IGNORED


def component_count(text: str) -> int:
    """Number of real components (no wires, grounds or markers). Pass to explain_changes."""
    return sum(1 for e in dump.parse(text).elements if _is_component(e))


def _same(a, b) -> bool:
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)
    return math.isclose(fa, fb, rel_tol=1e-9, abs_tol=1e-12)


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return s


def _wire_key(e):
    a, b = sorted([e.p1, e.p2])
    return (a, b)


def _dist(a, b) -> int:
    return abs(a.x1 - b.x1) + abs(a.y1 - b.y1) + abs(a.x2 - b.x2) + abs(a.y2 - b.y2)


def _labels(elements, prefix: str = "") -> dict:
    """index -> 'resistor 2' (ordinal among components of that type, in dump order)."""
    seen: dict = {}
    out = {}
    for i, e in enumerate(elements):
        if not _is_component(e):
            continue
        seen[e.type] = seen.get(e.type, 0) + 1
        out[i] = f"{prefix}{_name(e.type)} {seen[e.type]}"
    return out


# Fields CircuitJS rewrites on every simulation step. They differ between two dumps of the SAME circuit, so comparing
# them reports edits the user never made. Index into Element.tail. capacitor: voltage across it; inductor: its current;
# op-amp: its two live output values (seen in a real workspace dump: 0.0000659 -> 0.41 with no edit).
STATE_FIELDS = {"c": {1}, "l": {1}, "a": {3, 4}}


def _without_state(etype: str, tail: list, start: int = 0) -> list:
    skip = STATE_FIELDS.get(etype, set())
    return [x for k, x in enumerate(tail[start:], start) if k not in skip]


def _fields_differ(etype: str, ta: list, tb: list, start: int = 0) -> bool:
    """Compare the design fields of two element lines. Newer CircuitJS builds append default fields that an older dump
    does not have, so only the fields both lines have are compared."""
    ra, rb = _without_state(etype, ta, start), _without_state(etype, tb, start)
    n = min(len(ra), len(rb))
    return any(not _same(x, y) for x, y in zip(ra[:n], rb[:n]))


def _value_items(label: str, a, b, ignore_flags: bool = False) -> list:
    items = []
    if a.attrs is not None or b.attrs is not None:           # xml dialect: compare attributes
        aa, bb = a.attrs or {}, b.attrs or {}
        for key in sorted(set(aa) | set(bb)):
            if not _same(aa.get(key), bb.get(key)):
                items.append(DiffItem(label, "changed", key, _num(aa.get(key)), _num(bb.get(key))))
    elif a.type in LEGACY_VALUE and a.tail and b.tail:
        idx, param, unit = LEGACY_VALUE[a.type]
        if not _same(a.tail[idx], b.tail[idx]):
            items.append(DiffItem(label, "changed", param, _num(a.tail[idx]), _num(b.tail[idx]), unit))
        if _fields_differ(a.type, a.tail, b.tail, idx + 1):
            ra, rb = _without_state(a.type, a.tail, idx + 1), _without_state(b.type, b.tail, idx + 1)
            items.append(DiffItem(label, "changed", "other settings", " ".join(ra) or "-", " ".join(rb) or "-"))
    else:                                                    # other element types: raw settings
        if _fields_differ(a.type, a.tail, b.tail):
            items.append(DiffItem(label, "changed", "settings", " ".join(_without_state(a.type, a.tail)) or "-",
                                  " ".join(_without_state(b.type, b.tail)) or "-"))
    if not ignore_flags and str(a.flags) != str(b.flags):
        items.append(DiffItem(label, "changed", "flags (orientation or options)", a.flags, b.flags))
    return items


MODEL_PREFIXES = ("! ", ". ")     # custom logic ('!') and custom composite ('.') model definitions, one line each


def _split_models(text: str):
    """(text without model-definition lines, {model name: normalised line}). The parser cannot read these lines."""
    keep, models = [], {}
    for line in str(text).replace("\r", "").split("\n"):
        if line.startswith(MODEL_PREFIXES):
            parts = line.split(None, 2)
            models[parts[1] if len(parts) > 1 else line] = " ".join(line.split())
        else:
            keep.append(line)
    return "\n".join(keep), models


def _model_items(a: dict, b: dict) -> list:
    out = []
    for name in sorted(set(a) | set(b)):
        if name not in b:
            out.append(DiffItem(label=f"model {name}", kind="removed", param="definition"))
        elif name not in a:
            out.append(DiffItem(label=f"model {name}", kind="added", param="definition"))
        elif a[name] != b[name]:
            out.append(DiffItem(label=f"model {name}", kind="changed", param="definition", note="its definition was edited"))
    return out


def diff_dumps(base_text: str, cur_text: str, ignore_flags: bool = False) -> list:
    """DiffItems describing how cur_text differs from base_text. Raises ValueError if unreadable.

    ignore_flags: skip the per-element flags field. Use it when base_text is the generator's own text and cur_text is a
    CircuitJS dump: CircuitJS sets default flag bits when it loads a circuit, which are not edits."""
    base_text, base_models = _split_models(base_text)
    cur_text, cur_models = _split_models(cur_text)
    try:
        base, cur = dump.parse(base_text), dump.parse(cur_text)
    except Exception as exc:                                 # parser errors vary by dialect
        raise ValueError(f"could not read a circuit dump: {exc}") from exc
    if base.dialect != cur.dialect:
        raise ValueError(f"baseline is '{base.dialect}' dialect but the workspace is "
                         f"'{cur.dialect}'; they cannot be compared")

    be, ce = base.elements, cur.elements
    blabel, clabel = _labels(be), _labels(ce)
    b_idx = [i for i, e in enumerate(be) if _is_component(e)]
    c_idx = [i for i, e in enumerate(ce) if _is_component(e)]

    pairs, exact = [], {}
    for j in c_idx:                                          # step 1: same type, same place
        e = ce[j]
        exact.setdefault((e.type, e.p1, e.p2), []).append(j)
    left_b = []
    for i in b_idx:
        e = be[i]
        bucket = exact.get((e.type, e.p1, e.p2))
        if bucket:
            pairs.append((i, bucket.pop(0), False))
        else:
            left_b.append(i)
    left_c = [j for bucket in exact.values() for j in bucket]

    for i in list(left_b):                                   # step 2: nearby same type = moved
        cands = [(j, _dist(be[i], ce[j])) for j in left_c if ce[j].type == be[i].type]
        cands = [c for c in cands if c[1] <= MOVE_MAX]
        if cands:
            j = min(cands, key=lambda c: (c[1], c[0]))[0]
            pairs.append((i, j, True))
            left_b.remove(i)
            left_c.remove(j)

    items: list = []
    for i, j, moved in sorted(pairs):
        label = blabel[i]
        if moved:
            items.append(DiffItem(label, "topology", note="moved, so its connections may have changed"))
        items.extend(_value_items(label, be[i], ce[j], ignore_flags))
    for i in left_b:
        e = be[i]
        old = e.tail_float(LEGACY_VALUE[e.type][0]) if e.type in LEGACY_VALUE else None
        unit = LEGACY_VALUE[e.type][2] if e.type in LEGACY_VALUE else ""
        items.append(DiffItem(blabel[i], "removed", old=old, unit=unit))
    counts: dict = {}
    for j in sorted(left_c):
        e = ce[j]
        counts[e.type] = counts.get(e.type, 0) + 1
        new = e.tail_float(LEGACY_VALUE[e.type][0]) if e.type in LEGACY_VALUE else None
        param = LEGACY_VALUE[e.type][1] if e.type in LEGACY_VALUE else "value"
        unit = LEGACY_VALUE[e.type][2] if e.type in LEGACY_VALUE else ""
        items.append(DiffItem(f"new {_name(e.type)} {counts[e.type]}", "added", param, new=new, unit=unit))

    bw = {}
    for e in be:
        if e.type == WIRE:
            bw[_wire_key(e)] = bw.get(_wire_key(e), 0) + 1
    cw = {}
    for e in ce:
        if e.type == WIRE:
            cw[_wire_key(e)] = cw.get(_wire_key(e), 0) + 1
    gone = sum(max(0, n - cw.get(k, 0)) for k, n in bw.items())
    new = sum(max(0, n - bw.get(k, 0)) for k, n in cw.items())
    if gone or new:
        items.append(DiffItem("wiring", "topology",
                              note=f"{gone} wire segment(s) removed and {new} added, "
                                   "so some connections have changed"))
    items.extend(_model_items(base_models, cur_models))
    return items
