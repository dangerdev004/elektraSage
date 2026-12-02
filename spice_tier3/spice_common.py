"""
Shared helpers for the Tier 3 SPICE netlist scripts (issue #18).

Every circuit script in this folder imports from here. It holds:
  * the number / title / analysis helpers,
  * the behavioural OPAMP model (gain 1e5, smooth +/-15 V limit) written into the netlist text,
  * the PWM drive and the switch / Schottky diode models shared by the four converters,
  * run_cli(): the "type values or press Enter for the default" front end used by each script's main().
Keep this file in the same folder as the circuit scripts.
"""
import ast


import inspect


import math


import sys


import warnings


OPAMP_RAIL_V = 15.0


OPAMP_GAIN = 1e5


def _n(x: float) -> str:
    """Number text for a netlist."""
    return f"{x:.10g}"


def _pos(**kw):
    for name, value in kw.items():
        if value is None or value <= 0:
            raise ValueError(f"{name} must be > 0")


def _title(text: str) -> str:
    return "* " + text


def _pick(analysis: str, options: dict, circuit: str) -> str:
    """Return the simulation command: a built-in one by name, or the caller's own."""
    if analysis.strip().startswith("."):
        return analysis.strip()
    if analysis not in options:
        raise ValueError(f"{circuit}: analysis must be one of {sorted(options)} or a text starting with '.'")
    return options[analysis]


def _tran(period_s: float, cycles: float = 4, points: int = 200, uic: bool = False) -> str:
    return f".tran {_n(period_s / points)} {_n(period_s * cycles)}" + (" uic" if uic else "")


def _opamp_subckt() -> str:
    """OPAMP subcircuit: out = vmax * x / sqrt(1 + x^2), x = gain * (inp - inn) / vmax (smooth +/-15 V limit)."""
    x = "({gain}*(V(inp)-V(inn))/{vmax})"
    return (
        ".subckt opamp inp inn out params: gain=%s vmax=%s\n"
        "Bout out 0 V={vmax}*%s/sqrt(1+%s**2)\n"
        "Rd inp inn 1e12\n"
        ".ends opamp" % (_n(OPAMP_GAIN), _n(OPAMP_RAIL_V), x, x)
    )


def _sine(vpk: float, f: float) -> str:
    return f"DC 0 AC {_n(vpk)} SIN(0 {_n(vpk)} {_n(f)})"


def _pwm(vhi: float, duty: float, f: float) -> str:
    """Gate-drive pulse: 0 -> vhi, high for `duty` of the period, 0.5 % edges. The first period starts high."""
    t = 1.0 / f
    tr = t / 200
    return f"PULSE(0 {_n(vhi)} 0 {_n(tr)} {_n(tr)} {_n(duty * t - tr)} {_n(t)})"


_SWITCH_MODELS = (".model swpwr sw(vt=2.5 vh=0.1 ron=0.02 roff=1e8)\n"
                  ".model dsch d(is=1e-6 n=1.05 rs=0.02 bv=60 ibv=1e-4)")


def _conv_inputs(name, vin_v, vout_v, iout_a, fsw_hz, ripple_current_ratio, ripple_v_ratio, diode_drop_v):
    _pos(vin_v=vin_v, vout_v=vout_v, iout_a=iout_a, fsw_hz=fsw_hz, ripple_current_ratio=ripple_current_ratio,
         ripple_v_ratio=ripple_v_ratio)
    if diode_drop_v < 0:
        raise ValueError("diode_drop_v must be >= 0")
    if ripple_current_ratio >= 2.0:
        raise ValueError("ripple_current_ratio must be below 2 (above that the inductor current touches zero: "
                         "discontinuous mode, and the CCM formulas stop applying)")
    if fsw_hz > 2e6:
        warnings.warn(f"{name}: {fsw_hz:g} Hz is a very high switching frequency for the 20 mohm switch / "
                      f"generic diode model.", stacklevel=3)


def _conv_sim(analysis, fsw_hz, cycles, circuit):
    t = 1.0 / fsw_hz
    return _pick(analysis, {"tran": f".tran {_n(t / 200)} {_n(cycles * t)} uic"}, circuit)


def _parse(text: str):
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text


def run_cli(fn):
    """
    Front end for one circuit function.
      python <script>.py                 asks for every value (Enter = default)
      python <script>.py 5 2200          values in the order of the function's parameters
    Prints the netlist; redirect it to a file:  python <script>.py 5 2200 > amp.cir
    """
    params = list(inspect.signature(fn).parameters.values())
    if len(sys.argv) > 1:
        args = [_parse(a) for a in sys.argv[1:]]
    else:
        print(f"{fn.__name__}: enter the values (press Enter to keep the default)")
        args = []
        for p in params:
            text = input(f"  {p.name} [{p.default}]: ").strip()
            if text == "":
                args.append(p.default)
            else:
                args.append(_parse(text))
    print()
    print(fn(*args))
