"""
Session-level glue for the feedback loop ("explain my changes").

  record_baseline(...)   called right after a circuit is generated: saves the circuit and its confirmed spec
  explain(...)           called when the user clicks the button: diff the workspace against the baseline, then explain

Everything here is plain Python with no web framework, so it can be tested without FastAPI.
Never raises for ordinary problems (no baseline, wrong format): it returns a message in the same shape as a result.
"""
from __future__ import annotations

import inspect
import logging
from pathlib import Path
from typing import Callable, Optional

from . import circuitjs_diff, spice_diff
from .explainer import (DISCLAIMER, baseline_path, describe_item, explain_changes, load_baseline, ollama_llm,
                        save_baseline)

log = logging.getLogger(__name__)

MAX_NETLIST_CHARS = 200_000


def baselines_dir(output_dir, target: str) -> Path:
    return Path(output_dir) / "baselines" / target


def docstring_for(functions: dict, name: str) -> str:
    """The generator's own docstring. SPICE tools are wrappers; the original function's docstring is the useful one."""
    fn = functions.get(name)
    if fn is None:
        return ""
    fn = getattr(fn, "__wrapped_spice__", fn)
    return inspect.getdoc(fn) or ""


def _count(target: str, text: str) -> Optional[int]:
    try:
        return spice_diff.component_count(text) if target == "spice" else circuitjs_diff.component_count(text)
    except Exception:  # a count is only a tuning hint; never block saving on it
        return None


def record_baseline(output_dir, target: str, session_id: str, circuit: dict) -> bool:
    """Save the newest generated circuit of this session as the baseline. Returns False (and logs) on any failure:
    a baseline problem must never break the chat."""
    try:
        text = circuit["netlist"]
        _workspace_path(output_dir, target, session_id).unlink(missing_ok=True)
        save_baseline(baseline_path(session_id, str(baselines_dir(output_dir, target))),
                      circuit_type=circuit["circuit"], spec=circuit.get("arguments") or {}, circuit=text,
                      component_count=_count(target, text))
        return True
    except Exception as e:
        log.warning("could not save the baseline for %s: %s", session_id, e)
        return False


def _workspace_path(output_dir, target: str, session_id: str) -> Path:
    return Path(baseline_path(session_id, str(baselines_dir(output_dir, target)))).with_suffix(".workspace.txt")


def record_workspace_baseline(output_dir, target: str, session_id: str, netlist: str) -> bool:
    """Save what the workspace dumped to right after the user imported the generated circuit. CircuitJS rewrites a
    circuit when it loads it (extra default fields, flag bits), so comparing against its own dump is the only
    comparison that is not full of differences nobody made. Needs a generated-circuit baseline to exist."""
    try:
        if not isinstance(netlist, str) or not netlist.strip() or len(netlist) > MAX_NETLIST_CHARS:
            return False
        if load_baseline(baseline_path(session_id, str(baselines_dir(output_dir, target)))) is None:
            return False
        path = _workspace_path(output_dir, target, session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(netlist, encoding="utf-8")
        return True
    except Exception as e:
        log.warning("could not save the workspace baseline for %s: %s", session_id, e)
        return False


def _load_workspace_baseline(output_dir, target: str, session_id: str) -> Optional[str]:
    try:
        return _workspace_path(output_dir, target, session_id).read_text(encoding="utf-8")
    except OSError:
        return None


def clear_baseline(output_dir, target: str, session_id: str) -> None:
    Path(baseline_path(session_id, str(baselines_dir(output_dir, target)))).unlink(missing_ok=True)
    _workspace_path(output_dir, target, session_id).unlink(missing_ok=True)


def _msg(text: str, source: str) -> dict:
    return {"text": text, "source": source, "attempts": 0, "n_changes": 0}


def explain(output_dir, target: str, session_id: str, netlist: str, functions: dict, llm: Callable[[str], str],
            refs: Optional[dict] = None, baseline_netlist: Optional[str] = None,
            baseline_refs: Optional[dict] = None) -> dict:
    """Result dict: text, source, attempts, n_changes. `source` says how the text was made (see explain_changes)
    plus 'compare_error' when the two circuits cannot be compared.

    baseline_netlist / baseline_refs / refs (SPICE canvas only): the canvas netlist captured when the circuit was drawn,
    and {canvas element id: part name} for it and for `netlist`. They make part matching exact; without them parts are
    matched by name."""
    base = load_baseline(baseline_path(session_id, str(baselines_dir(output_dir, target))))
    if base is None:
        res = explain_changes(None, [], llm)
        res["n_changes"] = 0
        return res
    if not isinstance(netlist, str) or not netlist.strip():
        return _msg("The workspace is empty, so there is nothing to compare.", "compare_error")
    if len(netlist) > MAX_NETLIST_CHARS or (baseline_netlist and len(baseline_netlist) > MAX_NETLIST_CHARS):
        return _msg("The circuit text is too large to compare.", "compare_error")

    exact = bool(baseline_netlist and refs and baseline_refs)
    snapshot = None if baseline_netlist else _load_workspace_baseline(output_dir, target, session_id)
    base_text = baseline_netlist or snapshot or base["circuit"]
    try:
        if target == "spice":
            items = spice_diff.diff_netlists(base_text, netlist, baseline_refs if exact else None, refs if exact else None)
            by_value = (not exact) and bool(items) and spice_diff.match_mode(base_text, netlist) == "value"
        else:
            items = circuitjs_diff.diff_dumps(base_text, netlist, ignore_flags=not (baseline_netlist or snapshot))
            by_value = False
    except ValueError as e:
        return _msg(f"I couldn't compare the workspace with the generated circuit: {e}", "compare_error")

    size = _count(target, base_text)
    res = explain_changes(base, items, llm, docstring=docstring_for(functions, base["circuit_type"]), baseline_size=size)
    res["n_changes"] = len(items)
    if res["source"] == "huge_diff" and target == "circuitjs" and not (baseline_netlist or snapshot):
        res["text"] += ("\n\nTip: click 'Import Circuit' on the generated circuit first, then make your edit. "
                        "Without that, CircuitJS's own rewriting of the circuit shows up as differences.")
    res["changes"] = [describe_item(i) for i in items]      # what the code found; lets a surprising answer be inspected
    print(f"[explain-changes] {target} session {session_id}: {len(items)} change(s) -> {res['source']}: {res['changes'][:12]}")
    if by_value and res["source"] in ("llm", "fallback", "llm_error"):
        text = res["text"]
        note = spice_diff.VALUE_MODE_NOTE
        res["text"] = (text[: -len(DISCLAIMER)].rstrip() + "\n\n" + note + "\n\n" + DISCLAIMER) if text.endswith(DISCLAIMER) \
            else text + "\n\n" + note
    return res


def default_llm(service) -> Callable[[str], str]:
    """The same Ollama client and model the agent already uses."""
    return ollama_llm(service.client, service.MODEL)
