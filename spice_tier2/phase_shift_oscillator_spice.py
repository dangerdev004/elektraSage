"""
phase_shift_oscillator_spice.py  -  SPICE / ngspice netlist for: Phase-Shift Oscillator  (Tier 2, item 23)

Run:  python phase_shift_oscillator_spice.py                (asks for the values, Enter = default)
      python phase_shift_oscillator_spice.py <values...>    (values in the order of the function arguments)
Save: python phase_shift_oscillator_spice.py <values...> > phase_shift_oscillator.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_n, _opamp_subckt, _pick, _pos, _title, run_cli)


def phase_shift_oscillator(f_hz: float = 130.0, c_f: float = 5e-7, gain_margin: float = 1.1,
                           analysis: str = "tran") -> str:
    """
    Op-amp phase-shift oscillator: an inverting amplifier whose feedback is a three-stage RC network
    (series C, shunt R, series C, shunt R, series C, then R into the op-amp's inverting input).
    The network gives 180 degrees at
        f = 1 / (2 pi R C sqrt(6))   =>   R = 1 / (2 pi f C sqrt(6))
    and attenuates by 29 there, so the loop oscillates when
        Rf >= 29 R            (gain_margin = Rf / (29 R) >= 1).
    A margin of exactly 1 would never start from 0 V; use 1.05 to 1.3. The op-amp's +/-15 V limits
    stop the growth, so the wave is flattened and the real frequency is a little below the design
    value (about 35 % of the margin excess: a margin of 1.1 gives roughly 3.5 % lower).
    A small initial voltage on the first node starts the oscillation (uic is used). The op-amp model has
    a 1 MHz output pole here (see _opamp_subckt) so long runs of the hard-clipped wave stay stable.
    """
    _pos(f_hz=f_hz, c_f=c_f)
    if gain_margin < 1.0:
        raise ValueError("gain_margin must be at least 1 (loop gain of 29 or more)")
    r = 1.0 / (2 * math.pi * f_hz * c_f * math.sqrt(6.0))
    rf = 29.0 * r * gain_margin
    excess = gain_margin - 1.0
    f_exp = f_hz * (1.0 - 0.35 * excess + 0.12 * excess ** 2)
    if gain_margin < 1.03:
        warnings.warn("phase_shift_oscillator: gain margin below 1.03 starts very slowly and may fade away; "
                      "use 1.05 to 1.3.", stacklevel=2)
    t = 1.0 / f_exp
    periods = min(150.0, max(30.0, 10.0 + 3.0 / max(excess, 0.02)))     # long enough for the wave to build up
    sim = _pick(analysis, {"tran": f".tran {_n(t / 200)} {_n(periods * t)} uic"}, "phase_shift_oscillator")
    return "\n".join([
        _title(f"Phase-shift oscillator, f about {f_exp:.4g} Hz (design {_n(f_hz)} Hz, R = {_n(r)}, "
               f"C = {_n(c_f)}, Rf = {_n(rf)}, gain margin {gain_margin:g})"),
        _opamp_subckt(pole_hz=1e6),
        "XU1 0 inn out opamp",
        f"Rf out inn {_n(rf)}",
        f"C1 out n1 {_n(c_f)}",
        f"R1 n1 0 {_n(r)}",
        f"C2 n1 n2 {_n(c_f)}",
        f"R2 n2 0 {_n(r)}",
        f"C3 n2 n3 {_n(c_f)}",
        f"R3 n3 inn {_n(r)}",
        ".ic V(n1)=0.1",
                sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(phase_shift_oscillator)


if __name__ == "__main__":
    main()
