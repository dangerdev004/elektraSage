"""
wien_bridge_oscillator_spice.py  -  SPICE / ngspice netlist for: Wien Bridge Oscillator  (Tier 2, item 24)

Run:  python wien_bridge_oscillator_spice.py                (asks for the values, Enter = default)
      python wien_bridge_oscillator_spice.py <values...>    (values in the order of the function arguments)
Save: python wien_bridge_oscillator_spice.py <values...> > wien_bridge_oscillator.cir
Needs spice_common.py in the same folder.
"""
import math
from spice_common import (_n, _opamp_subckt, _pick, _pos, _title, run_cli)


def wien_bridge_oscillator(f_hz: float = 159.0, c_f: float = 1e-6, gain_margin: float = 1.07,
                           analysis: str = "tran") -> str:
    """
    Wien bridge oscillator. The positive-feedback network is a series R-C from the output to the
    (+) input and a parallel R-C from the (+) input to ground; it has zero phase shift and a
    gain of 1/3 at
        f = 1 / (2 pi R C)   =>   R = 1 / (2 pi f C)
    so the amplifier needs a gain of 3:  1 + Rf/Rg = 3.
    The gain starts above 3 (gain = 3 x gain_margin, so Rf = (3 gain_margin - 1) Rg) so the
    oscillation grows, and two anti-parallel diodes across part of Rf (Rf2) lower the gain as the
    amplitude rises, which settles the amplitude by itself and keeps the wave close to a sine:
        Rg = R,  Rf1 = 1.6 Rg (always in circuit),  Rf2 = Rf - Rf1 (shorted by the diodes at large signal).
    (The Falstad version uses a lamp for this; plain SPICE has no lamp model.)
    The amplitude comes out at a few volts (set by the diode knee), the frequency at 1/(2 pi R C).
    """
    _pos(f_hz=f_hz, c_f=c_f)
    if not 1.0 < gain_margin < 1.5:
        raise ValueError("gain_margin must be between 1.0 and 1.5 (try 1.05 to 1.1)")
    r = 1.0 / (2 * math.pi * f_hz * c_f)
    rg = r
    rf1 = 1.6 * rg
    rf2 = (3.0 * gain_margin - 1.0) * rg - rf1
    t = 1.0 / f_hz
    sim = _pick(analysis, {"tran": f".tran {_n(t / 250)} {_n(60 * t)}"}, "wien_bridge_oscillator")
    return "\n".join([
        _title(f"Wien bridge oscillator, f = {_n(f_hz)} Hz (R = {_n(r)}, C = {_n(c_f)}, Rg = {_n(rg)}, "
               f"Rf1 = {_n(rf1)}, Rf2 = {_n(rf2)})"),
        _opamp_subckt(clamp=True),
        ".model dlim d(is=1e-14 n=1)",
        "XU1 inp inn out opamp",
        f"R1 out a {_n(r)}",
        f"C1 a inp {_n(c_f)}",
        f"R2 inp 0 {_n(r)}",
        f"C2 inp 0 {_n(c_f)}",
        f"Rg inn 0 {_n(rg)}",
        f"Rf1 out b {_n(rf1)}",
        f"Rf2 b inn {_n(rf2)}",
        "D1 b inn dlim",
        "D2 inn b dlim",
        ".ic V(inp)=0.01",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(wien_bridge_oscillator)


if __name__ == "__main__":
    main()
