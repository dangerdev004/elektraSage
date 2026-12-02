"""
Shared helpers for the Tier 2 SPICE netlist scripts (issue #18).

Every circuit script in this folder imports from here. It holds:
  * the number / title / analysis helpers,
  * the behavioural models written into the netlist text: OPAMP (gain 1e5, smooth +/-15 V limit) and
    DFF (master-slave D flip-flop from switches, no XSPICE needed),
  * the small design helpers shared by several circuits (NPN model, diode maths, DAC bit sources),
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


def _opamp_subckt(clamp: bool = False, pole_hz: float = None) -> str:
    """OPAMP subcircuit: out = vmax * x / sqrt(1 + x^2), x = gain * (inp - inn) / vmax.
    A smooth algebraic limiter: it keeps the full small-signal gain (so AC analysis works), saturates at
    +/-vmax, and never overflows, which a tanh does when ngspice tries huge trial voltages in
    positive-feedback circuits. pole_hz (optional) adds a single RC pole at the output of the model:
    a hard-saturating op-amp with a perfectly sharp edge can make ngspice's time step collapse in a
    long oscillator run; a pole far above the signal frequency (1 MHz) cures that and changes nothing
    else. (The clamp argument is kept for compatibility and has no effect.)"""
    x = "({gain}*(V(inp)-V(inn))/{vmax})"
    drive = "V={vmax}*%s/sqrt(1+%s**2)" % (x, x)
    if pole_hz is None:
        body = "Bout out 0 %s\n" % drive
    else:
        c = 1.0 / (2 * math.pi * pole_hz * 1000.0)
        body = ("Bx x 0 %s\nRp x y 1k\nCp y 0 %s\nBout out 0 V=V(y)\n" % (drive, _n(c)))
    return (
        ".subckt opamp inp inn out params: gain=%s vmax=%s\n"
        "%s"
        "Rd inp inn 1e12\n"
        ".ends opamp" % (_n(OPAMP_GAIN), _n(OPAMP_RAIL_V), body)
    )


def _warn_clip(peak_out: float, circuit: str):
    if peak_out > OPAMP_RAIL_V:
        warnings.warn(
            f"{circuit}: expected output peak {peak_out:g} V is beyond the +/-{OPAMP_RAIL_V:g} V "
            f"op-amp limits, so the output will clip.",
            stacklevel=3,
        )


def _sine(vpk: float, f: float) -> str:
    return f"DC 0 AC {_n(vpk)} SIN(0 {_n(vpk)} {_n(f)})"


def _square(vpk: float, f: float) -> str:
    """Symmetric square wave between -vpk and +vpk, 50 % duty, 0.1 % edges."""
    t = 1.0 / f
    return f"PULSE({_n(-vpk)} {_n(vpk)} 0 {_n(t / 1000)} {_n(t / 1000)} {_n(t / 2 - t / 1000)} {_n(t)})"


def _triangle_between(lo: float, hi: float, f: float) -> str:
    """Triangle wave from lo to hi. The tiny flat top (1 ppm of the period) avoids pw = 0, which some
    ngspice versions replace by 'the whole simulation time'."""
    t = 1.0 / f
    pw = t * 1e-6
    edge = (t - pw) / 2
    return f"PULSE({_n(lo)} {_n(hi)} 0 {_n(edge)} {_n(edge)} {_n(pw)} {_n(t)})"


def _triangle(vpk: float, f: float) -> str:
    return _triangle_between(-vpk, vpk, f)


def _dff_models(vdd: float) -> str:
    """Rising-edge D flip-flop from two switch/capacitor latches. The master follows D while
    the clock is below 0.3 Vdd, the slave follows the master while the clock is above 0.7 Vdd
    (the gap means they are never open together)."""
    return "\n".join([
        ".model swd sw(vt=0.5 vh=0.1 ron=100 roff=1e12)",
        ".subckt dff clk d q qb params: vdd=%s" % _n(vdd),
        "Bcn cn 0 V=1-(V(clk)/{vdd}-0.3)/0.4",
        "Bcs cs 0 V=(V(clk)/{vdd}-0.3)/0.4",
        "Sm d m cn 0 swd",
        "Cm m 0 1p",
        "Bmb mb 0 V={vdd}*(0.5+0.5*tanh(50*(V(m)-{vdd}/2)))",
        "Ss mb s cs 0 swd",
        "Cs s 0 1p",
        "Bq q 0 V={vdd}*(0.5+0.5*tanh(50*(V(s)-{vdd}/2)))",
        "Bqb qb 0 V={vdd}-V(q)",
        ".ends dff",
    ])


def _clock(vdd: float, f: float, first_rise_s: float = 0.0) -> str:
    t = 1.0 / f
    tr = t / 200
    return f"PULSE(0 {_n(vdd)} {_n(first_rise_s)} {_n(tr)} {_n(tr)} {_n(t / 2 - tr)} {_n(t)})"


_SK_Q = {"butterworth": 1 / math.sqrt(2), "bessel": 1 / math.sqrt(3)}


def _sk_design(f0_hz, c_f, response, rg_ohms, name):
    _pos(f0_hz=f0_hz, c_f=c_f, rg_ohms=rg_ohms)
    if isinstance(response, str):
        key = response.strip().lower()
        q = _SK_Q[key] if key in _SK_Q else float(key)
    else:
        q = float(response)
    if q <= 0.5:
        raise ValueError("Q must be above 0.5 for the equal-component Sallen-Key (gain K = 3 - 1/Q >= 1)")
    k = 3.0 - 1.0 / q
    if k >= 3.0:
        raise ValueError("Q is unstable (K would reach 3)")
    r = 1.0 / (2 * math.pi * f0_hz * c_f)
    return r, q, k, (k - 1.0) * rg_ohms


_DSAW_IS = 1.7143528192808883e-7      # Falstad's default diode: Is, n = 2


_DSAW_N = 2.0


_DSAW_VT = 0.025865


def _saw_drop(i_a: float) -> float:
    return _DSAW_N * _DSAW_VT * math.log(i_a / _DSAW_IS + 1.0)


def _saw_current(r_ohm: float) -> float:
    """Current through diode + r_ohm from the +/-15 V comparator output: 15 = I R + Vd(I)."""
    lo, hi = 0.0, OPAMP_RAIL_V / r_ohm
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid * r_ohm + _saw_drop(mid) < OPAMP_RAIL_V:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _saw_resistance(i_a: float) -> float:
    return (OPAMP_RAIL_V - _saw_drop(i_a)) / i_a


_VT = 0.025865


_VBE_DESIGN = 0.7


def _npn_model(ic_a: float, beta: float, name: str = "qn") -> str:
    """NPN model with Is chosen so Vbe is exactly 0.7 V at the design collector current."""
    i_s = ic_a * math.exp(-_VBE_DESIGN / _VT)
    return f".model {name} npn(is={_n(i_s)} bf={_n(beta)} br=1 vaf=1e9)"


_MOS_VT = 1.5


_MOS_BETA = 0.02


def _bit_pulse(j: int, t_step: float, vhi: float) -> str:
    """Source that is bit j (0 = LSB) of a code counter advancing every t_step (code 0 first)."""
    tr = t_step / 100.0
    w = (2 ** j) * t_step
    return f"PULSE(0 {_n(vhi)} {_n(w)} {_n(tr)} {_n(tr)} {_n(w - tr)} {_n(2 * w)})"


def _check_bits(bits: int, lo: int = 2, hi: int = 10) -> int:
    if int(bits) != bits or not lo <= bits <= hi:
        raise ValueError(f"bits must be a whole number from {lo} to {hi}")
    return int(bits)


_Q_PRESETS = {"butterworth": 1.0 / math.sqrt(2.0), "bessel": 1.0 / math.sqrt(3.0), "chebyshev_1db": 0.9565}


def _q_of(response) -> float:
    if isinstance(response, str):
        if response not in _Q_PRESETS:
            raise ValueError(f"response must be one of {sorted(_Q_PRESETS)} or a number (the Q)")
        return _Q_PRESETS[response]
    if response <= 0.5:
        raise ValueError("Q must be > 0.5 for a pair of complex poles")
    return float(response)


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
