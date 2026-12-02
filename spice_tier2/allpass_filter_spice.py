"""
allpass_filter_spice.py  -  SPICE / ngspice netlist for: All-Pass Filter  (Tier 2, item 31)

Run:  python allpass_filter_spice.py                (asks for the values, Enter = default)
      python allpass_filter_spice.py <values...>    (values in the order of the function arguments)
Save: python allpass_filter_spice.py <values...> > allpass_filter.cir
Needs spice_common.py in the same folder.
"""
import math
from spice_common import (_n, _opamp_subckt, _pick, _pos, _sine, _title, _tran, run_cli)


def allpass_filter(f0_hz: float = 159.0, c_f: float = 1e-6, rg_ohms: float = 1000.0,
                   vin_peak: float = 1.0, analysis: str = "ac") -> str:
    """
    First-order all-pass filter: equal input and feedback resistors Rg, and the non-inverting
    input fed through an R-C low-pass.
        Vout/Vin = (1 - jwRC) / (1 + jwRC)  : gain exactly 1, phase = -2 atan(w R C)
        f0 = 1 / (2 pi R C) (phase -90 degrees)   =>   R = 1 / (2 pi f0 C)
    """
    _pos(f0_hz=f0_hz, c_f=c_f, rg_ohms=rg_ohms, vin_peak=vin_peak)
    r = 1.0 / (2 * math.pi * f0_hz * c_f)
    sim = _pick(analysis, {"ac": f".ac dec 40 {_n(f0_hz / 100)} {_n(f0_hz * 100)}",
                           "tran": _tran(1.0 / f0_hz, 5)}, "allpass_filter")
    return "\n".join([
        _title(f"First-order all-pass filter, -90 degrees at {_n(f0_hz)} Hz (R = {_n(r)}, C = {_n(c_f)}, "
               f"Rg = {_n(rg_ohms)})"),
        _opamp_subckt(),
        f"Vin in 0 {_sine(vin_peak, f0_hz)}",
        f"Rg1 in inn {_n(rg_ohms)}",
        f"Rg2 inn out {_n(rg_ohms)}",
        f"R1 in inp {_n(r)}",
        f"C1 inp 0 {_n(c_f)}",
        "XU1 inp inn out opamp",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(allpass_filter)


if __name__ == "__main__":
    main()
