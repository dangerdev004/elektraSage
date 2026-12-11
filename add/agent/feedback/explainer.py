"""Diff explainer: code finds the differences, the LLM only words them.

Pieces (everything is deterministic except the `llm` callable you pass in):
  baseline store  -> baseline_path / save_baseline / load_baseline
  diff items      -> DiffItem (map your existing diff output into these)
  decision rules  -> explain_changes (no baseline / no change / huge / llm)
  prompt          -> build_prompt
  number guard    -> check_numbers (rejects numbers that are not in the data)
  fallback        -> fallback_text (plain list written by code, no LLM)

Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field as dc_field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

DISCLAIMER = "I haven't checked whether this circuit still meets your requirement."
NO_BASELINE_MSG = "There's no generated circuit to compare against."
NO_CHANGE_MSG = "The workspace matches the generated circuit."
HUGE_MSG = (
    "The workspace circuit is a different circuit from the one that was generated, "
    "so I won't list individual edits. " + DISCLAIMER
)

HUGE_MIN_ITEMS = 5   # starting guess: tune on real examples
HUGE_FRACTION = 0.5  # starting guess: tune on real examples
REL_TOL = 0.01       # a number in the answer may differ from the data by 1%

_KINDS = {"added", "removed", "changed", "topology"}


# --------------------------------------------------------------------------
# Baseline store (one JSON file per session; a new generation overwrites it)
# --------------------------------------------------------------------------
_SAFE = re.compile(r"[^A-Za-z0-9_-]")


def baseline_path(session_id: str, base_dir: str = "baselines") -> str:
    return os.path.join(base_dir, _SAFE.sub("_", str(session_id)) + ".json")


def save_baseline(path: str, circuit_type: str, spec: dict, circuit: Any,
                  component_count: Optional[int] = None) -> None:
    record = {
        "circuit_type": circuit_type,
        "spec": spec,
        "circuit": circuit,
        "component_count": component_count,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f)
        os.replace(tmp, path)  # atomic: a crash never leaves a half-written file
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def load_baseline(path: str) -> Optional[dict]:
    """Return the baseline dict, or None if missing, unreadable or malformed."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or "spec" not in record or "circuit_type" not in record:
        return None
    return record


# --------------------------------------------------------------------------
# Diff items
# --------------------------------------------------------------------------
def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


@dataclass
class DiffItem:
    label: str                 # component label as the generator named it, e.g. "R1"
    kind: str                  # "added" | "removed" | "changed" | "topology"
    param: str = "value"       # what changed, e.g. "resistance"
    old: Any = None
    new: Any = None
    unit: str = ""
    note: str = ""             # free text from your code, e.g. a connection change
    pct_change: Optional[float] = dc_field(init=False, default=None)
    ratio: Optional[float] = dc_field(init=False, default=None)

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(f"kind must be one of {sorted(_KINDS)}, got {self.kind!r}")
        if _is_num(self.old) and _is_num(self.new) and self.old != 0:
            self.pct_change = (self.new - self.old) / abs(self.old) * 100.0
            self.ratio = self.new / self.old


def items_from_dicts(rows: list) -> list:
    """Convenience: build DiffItems from dicts that use the same field names."""
    return [DiffItem(**row) for row in rows]


# --------------------------------------------------------------------------
# Number formatting and parsing
# --------------------------------------------------------------------------
_SI = [(1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"),
       (1e-6, "u"), (1e-9, "n"), (1e-12, "p")]


def fmt_si(x: float) -> str:
    if x == 0:
        return "0"
    a = abs(x)
    for scale, prefix in _SI:
        if a >= scale:
            return f"{x / scale:.4g}{prefix}"
    return f"{x:.3g}"


def _fmt_val(v: Any, unit: str = "") -> str:
    if v is None:
        return "-"
    if _is_num(v):
        return fmt_si(float(v)) + unit
    return str(v)


_UNITS = {"f", "h", "hz", "v", "a", "s", "w", "ohm", "ohms", "db", "%"}
_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "\u00b5": 1e-6, "\u03bc": 1e-6,
           "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
_NUM_RE = re.compile(
    r"(?<![0-9.])([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*([A-Za-z%\u00b5\u03bc]*)"
)


def _scale(suffix: str) -> float:
    if not suffix:
        return 1.0
    low = suffix.lower()
    if low in _UNITS:
        return 1.0
    if low.startswith("meg") and (low[3:] == "" or low[3:] in _UNITS):
        return 1e6
    p = suffix[0]
    if p in _PREFIX and (suffix[1:] == "" or suffix[1:].lower() in _UNITS):
        return _PREFIX[p]
    return 1.0  # unknown word after the number: leave the number unscaled


def parse_numbers(text: str) -> list:
    """All numbers in `text`, in base units ('10 kohm' -> 10000.0, '4.7uF' -> 4.7e-06)."""
    text = (text.replace("\u2212", "-").replace("\u2126", "ohm").replace("\u03a9", "ohm"))
    return [float(m.group(1)) * _scale(m.group(2)) for m in _NUM_RE.finditer(text)]


# --------------------------------------------------------------------------
# Number guard
# --------------------------------------------------------------------------
def _allowed_numbers(items: list, spec: Any) -> set:
    allowed: set = set()

    def add(v: Any) -> None:
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            allowed.add(abs(float(v)))
        elif isinstance(v, str):
            allowed.update(abs(x) for x in parse_numbers(v))
        elif isinstance(v, dict):
            for x in v.values():
                add(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                add(x)

    for it in items:
        for v in (it.old, it.new, it.pct_change, it.ratio, it.note, it.label):
            add(v)
    add(spec)
    allowed.update(float(n) for n in range(1, len(items) + 1))  # "two changes", etc.
    return allowed


def _clean(text: str, labels: list) -> str:
    text = re.sub(r"(?m)^[ \t]*\d+[.)][ \t]+", "", text)  # "1. " list markers
    for lab in sorted(set(labels), key=len, reverse=True):  # "R1" is a label, not a number
        text = re.sub(r"(?<![A-Za-z0-9_])" + re.escape(lab) + r"(?![A-Za-z0-9_])", " ", text,
                      flags=re.IGNORECASE)
    return text


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= REL_TOL * max(abs(a), abs(b))


def check_numbers(text: str, items: list, spec: Any = None) -> tuple:
    """(ok, offending_numbers). Every number in `text` must appear in the diff or spec.

    Strict on purpose: a rounded number outside 1%, a number only written as a
    word ('ten'), or a number copied from the docstring is rejected or unseen.
    """
    allowed = _allowed_numbers(items, spec)
    cleaned = _clean(text, [i.label for i in items])
    bad = [n for n in parse_numbers(cleaned)
           if not any(_close(abs(n), a) for a in allowed)]
    return (not bad, bad)


# --------------------------------------------------------------------------
# Prompt and fallback
# --------------------------------------------------------------------------
def describe_item(i: DiffItem) -> str:
    if i.kind == "added":
        s = f"{i.label}: added ({i.param} {_fmt_val(i.new, i.unit)})"
    elif i.kind == "removed":
        s = f"{i.label}: removed (was {_fmt_val(i.old, i.unit)})"
    elif i.kind == "topology":
        s = f"{i.label}: connection change"
    else:
        s = (f"{i.label}: {i.param} changed from {_fmt_val(i.old, i.unit)} "
             f"to {_fmt_val(i.new, i.unit)}")
        if i.pct_change is not None:
            s += f" ({i.pct_change:+.1f}%, ratio {i.ratio:.3g})"
    if i.note:
        s += f" - {i.note}"
    return s


def build_prompt(spec: dict, docstring: str, items: list) -> str:
    changes = "\n".join("- " + describe_item(i) for i in items)
    spec_txt = json.dumps(spec, indent=2, ensure_ascii=False, default=str)
    doc = (docstring or "").strip()[:1500] or "(none)"
    return f"""You explain how a user's edited circuit differs from the circuit a generator produced.

Rules:
- Describe only the changes listed below. Do not mention any other component.
- Use numbers exactly as written below. Never calculate, convert, round or estimate a number.
- Do not write formulas.
- Do not say whether the circuit still meets the user's requirement. That has not been checked.
- You may say what a change tends to do in general (for example, a smaller resistor tends to raise a cutoff), phrased as "likely", using the circuit description. Give no numbers for such effects.
- Plain language, short: one sentence per change, then at most two sentences of likely effects.

Confirmed requirement (what the circuit was generated from):
{spec_txt}

Circuit description:
{doc}

Changes made by the user:
{changes}
"""


def fallback_text(items: list) -> str:
    lines = "\n".join("- " + describe_item(i) for i in items)
    return f"Changes from the generated circuit:\n{lines}\n\n{DISCLAIMER}"


# --------------------------------------------------------------------------
# Orchestrator
# --------------------------------------------------------------------------
def _result(text: str, source: str, attempts: int = 0) -> dict:
    return {"text": text, "source": source, "attempts": attempts}


def explain_changes(baseline: Optional[dict], items: list, llm: Callable[[str], str],
                    docstring: str = "", baseline_size: Optional[int] = None,
                    max_retries: int = 1) -> dict:
    """Return {"text", "source", "attempts"}.

    source is one of: no_baseline, no_change, huge_diff, llm, fallback, llm_error.
    The LLM is called only when there is a baseline and a non-huge, non-empty diff.
    """
    if not baseline:
        return _result(NO_BASELINE_MSG, "no_baseline")
    if not items:
        return _result(NO_CHANGE_MSG, "no_change")

    size = baseline_size if baseline_size is not None else baseline.get("component_count")
    threshold = max(HUGE_MIN_ITEMS, int(HUGE_FRACTION * size)) if size else HUGE_MIN_ITEMS
    if len(items) > threshold:
        return _result(HUGE_MSG, "huge_diff")

    prompt = build_prompt(baseline["spec"], docstring, items)
    attempts = 0
    for _ in range(1 + max_retries):
        attempts += 1
        try:
            text = llm(prompt)
        except Exception:
            return _result(fallback_text(items), "llm_error", attempts)
        text = (text or "").strip()
        if not text:
            continue
        ok, _bad = check_numbers(text, items, baseline["spec"])
        if ok:
            if DISCLAIMER not in text:
                text += "\n\n" + DISCLAIMER
            return _result(text, "llm", attempts)
    return _result(fallback_text(items), "fallback", attempts)


def ollama_llm(client=None, model: str = "gpt-oss:120b-cloud") -> Callable[[str], str]:
    """Untested helper. Pass the SAME client and MODEL your service already uses, e.g.
    ollama_llm(service.client, service.MODEL). With no client it falls back to the default
    local Ollama server (127.0.0.1:11434), which is not what your service uses."""
    if client is None:
        import ollama  # imported here so the module and tests work without it
        client = ollama

    def call(prompt: str) -> str:
        resp = client.chat(model=model, messages=[{"role": "user", "content": prompt}],
                           options={"temperature": 0})
        return resp["message"]["content"]

    return call
