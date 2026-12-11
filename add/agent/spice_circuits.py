"""
SPICE tools for the agent's "spice" mode.

Loads the circuit functions in spice_tier1/, spice_tier2/ and spice_tier3/ (repo root) and exposes them as SPICE_TOOLS,
the same way agent/circuits exposes CIRCUIT_TOOLS for CircuitJS1. The tier files are NOT modified or copied.

What this module adds on top of the tier functions:
  * KEY_PARAMS: the values the agent must get from the user. Every other parameter keeps its default, so a request such
    as "make an RC low-pass filter" makes the agent ask for the cutoff frequency, not for every resistor.
  * a real signature per tool (required parameters first, no default), so the model's tool schema shows what is
    required, the same mechanism the CircuitJS1 tools use.
  * a check on `analysis`: it must be a named analysis ("ac", "tran", ...). SPICE text (a string starting with ".")
    is refused, because the function would paste it into the netlist.

The tier folders are found at <repo root>/spice_tierN, or under SPICE_TIERS_DIR if that environment variable is set.
If none is found, SPICE_TOOLS is empty and the service leaves the spice target switched off.
"""
from __future__ import annotations

import importlib.util
import inspect
import logging
import os
import sys
import typing
from pathlib import Path

log = logging.getLogger(__name__)

_ROOT = Path(os.environ.get("SPICE_TIERS_DIR") or Path(__file__).resolve().parents[2])
_TIERS = ("spice_tier1", "spice_tier2", "spice_tier3")

# Function name -> parameters the user must supply. Edit this table to change what the agent asks for.
KEY_PARAMS: dict[str, tuple[str, ...]] = {
    # tier 1
    "cmos_inverter": ("vdd",),
    "differentiator": ("unity_gain_hz",),
    "integrator": ("unity_gain_hz",),
    "inverting_amplifier": ("gain",),
    "noninverting_amplifier": ("gain",),
    "piso_shift_register": ("bits", "word"),
    "rc_highpass": ("cutoff_hz",),
    "rc_lowpass": ("cutoff_hz",),
    "rl_highpass": ("cutoff_hz",),
    "rl_lowpass": ("cutoff_hz",),
    "ripple_counter_4bit": ("clk_hz",),
    "ripple_counter_8bit": ("clk_hz",),
    "sipo_shift_register": ("bits", "data"),
    "summing_amplifier": ("gain1", "gain2"),
    "timer555_astable": ("freq_hz",),
    "timer555_monostable": ("pulse_width_s",),
    "voltage_follower": (),
    # tier 2
    "allpass_filter": ("f0_hz",),
    "binary_weighted_dac": ("bits",),
    "bjt_common_emitter": ("vcc", "ic_a"),
    "bjt_emitter_follower": ("vcc", "ic_a"),
    "butterworth_highpass_2nd": ("fc_hz",),
    "butterworth_lowpass_2nd": ("fc_hz",),
    "class_b_pushpull": ("vcc", "rl_ohms"),
    "differential_amplifier": ("gain",),
    "full_wave_rectifier": ("vac_peak", "rload_ohms"),
    "johnson_counter": ("clk_hz",),
    "linear_voltage_regulator": ("vin_v", "vout_v"),
    "mosfet_common_source": ("gain",),
    "mosfet_current_mirror": ("iref_a",),
    "phase_shift_oscillator": ("f_hz",),
    "r2r_ladder_dac": ("bits",),
    "sallen_key_highpass": ("f0_hz",),
    "sallen_key_lowpass": ("f0_hz",),
    "sawtooth_wave_oscillator": ("f_hz",),
    "schmitt_trigger": ("utp_v", "ltp_v"),
    "triangle_wave_oscillator": ("f_hz",),
    "up_down_counter": ("bits",),
    "wien_bridge_oscillator": ("f_hz",),
    # tier 3
    "boost_converter": ("vin_v", "vout_v", "iout_a"),
    "buck_boost_converter": ("vin_v", "vout_v", "iout_a"),
    "buck_converter": ("vin_v", "vout_v", "iout_a"),
    "cuk_converter": ("vin_v", "vout_v", "iout_a"),
    "flash_adc": ("bits",),
    "twin_t_notch": ("f0_hz",),
}

# Suffix -> unit words for the generated parameter descriptions.
_UNITS = (("_hz", "in hertz"), ("_ohms", "in ohms"), ("_f", "in farads"), ("_v", "in volts"), ("_a", "in amps"),
          ("_s", "in seconds"))


def _describe_param(name: str) -> str:
    for key, words in _UNITS:
        if name.endswith(key):
            return f"{name[:-len(key)].replace('_', ' ')} {words}"
    if name.endswith("_peak"):
        return f"{name[:-5].replace('_', ' ')} peak amplitude in volts"
    return name.replace("_", " ")


def _check_analysis(analysis) -> None:
    if isinstance(analysis, str) and (analysis.strip().startswith(".") or "\n" in analysis):
        raise ValueError("analysis must be the name of an analysis (for example 'ac', 'tran', 'dc' or 'op'), not SPICE text")


def _load_tier(tier: str) -> list:
    """Import every *_spice.py in one tier folder and return its public circuit functions.
    Each tier has its own spice_common.py, so the name is cleared before each tier is imported."""
    folder = _ROOT / tier
    if not folder.is_dir():
        log.warning("SPICE tier folder not found: %s", folder)
        return []
    found = []
    sys.path.insert(0, str(folder))
    sys.modules.pop("spice_common", None)
    try:
        for path in sorted(folder.glob("*_spice.py")):
            spec = importlib.util.spec_from_file_location(f"{tier}_{path.stem}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            for name, obj in vars(mod).items():
                if inspect.isfunction(obj) and obj.__module__ == mod.__name__ and not name.startswith("_") and name != "main":
                    found.append(obj)
    finally:
        sys.path.remove(str(folder))
        sys.modules.pop("spice_common", None)
    return found


def _make_tool(fn, required: tuple[str, ...]):
    sig = inspect.signature(fn)
    try:
        hints = typing.get_type_hints(fn)
    except Exception:  # an annotation that cannot be resolved: fall back to the raw one
        hints = {}
    unknown = [r for r in required if r not in sig.parameters]
    if unknown:
        raise ValueError(f"KEY_PARAMS for {fn.__name__} names parameters it does not have: {unknown}")
    ordered = [sig.parameters[r] for r in required] + [p for p in sig.parameters.values() if p.name not in required]
    ns: dict = {"_fn": fn, "_check_analysis": _check_analysis}
    params, call = [], []
    for p in ordered:
        ann = hints.get(p.name, None if p.annotation is inspect.Parameter.empty else p.annotation)
        ns[f"_t_{p.name}"] = typing.Any if ann is None else ann
        if p.name in required:
            params.append(f"{p.name}: _t_{p.name}")
        else:
            ns[f"_d_{p.name}"] = p.default
            params.append(f"{p.name}: _t_{p.name} = _d_{p.name}")
        call.append(f"{p.name}={p.name}")
    check = "    _check_analysis(analysis)\n" if "analysis" in sig.parameters else ""
    src = f"def {fn.__name__}({', '.join(params)}) -> str:\n{check}    return _fn({', '.join(call)})\n"
    exec(compile(src, f"<spice tool {fn.__name__}>", "exec", dont_inherit=True), ns)  # dont_inherit: keep real (not string) annotations
    tool = ns[fn.__name__]

    first = " ".join((inspect.getdoc(fn) or fn.__name__).split("\n\n")[0].split())
    need = (f"REQUIRED from the user: {', '.join(required)}. Every other parameter has a default and must be left out "
            f"unless the user gives a value.") if required else "No value is required: every parameter has a default."
    lines = []
    for p in ordered:
        tag = "REQUIRED" if p.name in required else f"optional, default {p.default!r}"
        lines.append(f"    {p.name}: {_describe_param(p.name)} ({tag}).")
    tool.__doc__ = f"{first}\n\n{need}\n\nArgs:\n" + "\n".join(lines) + "\n\nReturns:\n    The SPICE (ngspice) netlist text.\n"
    tool.__module__ = __name__
    tool.__wrapped_spice__ = fn
    return tool


def _build() -> list:
    fns = [f for tier in _TIERS for f in _load_tier(tier)]
    names = [f.__name__ for f in fns]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise ValueError(f"the same circuit function name appears in more than one tier: {sorted(dup)}")
    missing = [n for n in names if n not in KEY_PARAMS]
    if missing:
        raise ValueError(f"no KEY_PARAMS entry for: {missing} (add them to spice_circuits.KEY_PARAMS)")
    return [_make_tool(f, KEY_PARAMS[f.__name__]) for f in fns]


SPICE_TOOLS = _build()
