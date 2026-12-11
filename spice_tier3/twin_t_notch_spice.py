"""
twin_t_notch_spice.py  -  SPICE / ngspice netlist for: Twin-T Notch Filter  (Tier 3, item 40)

Run:  python twin_t_notch_spice.py                (asks for the values, Enter = default)
      python twin_t_notch_spice.py <values...>    (values in the order of the function arguments)
Save: python twin_t_notch_spice.py <values...> > twin_t_notch.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_n, _opamp_subckt, _pick, _pos, _sine, _title, _tran, run_cli)


def twin_t_notch(f0_hz: float = 1000.0, r_ohms: float = 10000.0, feedback_k: float = 0.0,
                 vin_peak: float = 1.0, analysis: str = "ac") -> str:
    """
    Twin-T notch filter. Two T networks in parallel: R - R with 2C to ground, and C - C with R/2 to ground.
        f0 = 1 / (2 pi R C)   =>   C = 1 / (2 pi f0 R)
    The passive filter has a very deep notch at f0 but a poor quality factor, Q = 1/4 (a wide, shallow
    notch). feedback_k (0 <= k < 1) adds the usual op-amp buffer that feeds a fraction k of the output back
    to the junction of the two grounded legs; then
        Q = 1 / (4 (1 - k))      (k = 0.9 gives Q = 2.5, k = 0.95 gives Q = 5)
    so the notch gets narrower. The wiper (resistance about R/1000) is built from two resistors.
    Output: out (the T networks' output, left unloaded); pass-band gain is 1.
    """
    _pos(f0_hz=f0_hz, r_ohms=r_ohms, vin_peak=vin_peak)
    if not 0.0 <= feedback_k < 1.0:
        raise ValueError("feedback_k must be at least 0 and below 1")
    c = 1.0 / (2 * math.pi * f0_hz * r_ohms)
    q = 1.0 / (4.0 * (1.0 - feedback_k))
    if feedback_k > 0.98:
        warnings.warn("twin_t_notch: feedback_k above 0.98 needs part matching of better than 0.1 %: the real "
                      "notch will be shallower than the ideal one.", stacklevel=2)
    lines = [
        _title(f"Twin-T notch filter, f0 = {_n(f0_hz)} Hz, Q = {q:.3g} (R = {_n(r_ohms)}, C = {_n(c)}, "
               f"feedback k = {_n(feedback_k)})"),
        f"Vin in 0 {_sine(vin_peak, f0_hz)}",
        f"Ra in x {_n(r_ohms)}",
        f"Rb x out {_n(r_ohms)}",
        f"C3 x 0 {_n(2 * c)}" if feedback_k == 0 else f"C3 x g {_n(2 * c)}",
        f"Ca in y {_n(c)}",
        f"Cb y out {_n(c)}",
        f"R3 y 0 {_n(r_ohms / 2)}" if feedback_k == 0 else f"R3 y g {_n(r_ohms / 2)}",
    ]
    if feedback_k > 0:
        rp = r_ohms / 1000.0
        lines += [
            _opamp_subckt(),
            "XU1 out buf buf opamp",
            f"Rw1 buf g {_n((1 - feedback_k) * rp)}",
            f"Rw2 g 0 {_n(feedback_k * rp)}",
        ]
    sim = _pick(analysis, {"ac": f".ac dec 100 {_n(f0_hz / 100)} {_n(f0_hz * 100)}",
                           "tran": _tran(1.0 / f0_hz, 6, 200)}, "twin_t_notch")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(twin_t_notch)


if __name__ == "__main__":
    main()
