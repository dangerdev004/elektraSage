"""
differential_amplifier_spice.py  -  SPICE / ngspice netlist for: Differential Amplifier  (Tier 2, item 19)

Run:  python differential_amplifier_spice.py                (asks for the values, Enter = default)
      python differential_amplifier_spice.py <values...>    (values in the order of the function arguments)
Save: python differential_amplifier_spice.py <values...> > differential_amplifier.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_n, _opamp_subckt, _pick, _pos, _sine, _square, _title, _warn_clip, run_cli)


def differential_amplifier(gain: float = 2.0, r1_ohms: float = 10000.0,
                           v1_peak: float = 1.0, f1_hz: float = 60.0,
                           v2_peak: float = 0.5, f2_hz: float = 120.0,
                           analysis: str = "tran") -> str:
    """
    Difference amplifier with matched resistors:  Vout = gain * (V2 - V1).
        Rf = gain * R1,   R3 = R1,   R4 = Rf
    V1 (a sine) goes to the inverting input through R1, V2 (a square wave) to the
    non-inverting input through R3 with R4 to ground. Anything common to both inputs cancels.
    """
    _pos(gain=gain, r1_ohms=r1_ohms, v1_peak=v1_peak, f1_hz=f1_hz, v2_peak=v2_peak, f2_hz=f2_hz)
    rf = gain * r1_ohms
    _warn_clip(gain * (v1_peak + v2_peak), "differential_amplifier")
    slow, fast = min(f1_hz, f2_hz), max(f1_hz, f2_hz)
    sim = _pick(analysis, {"tran": f".tran {_n(1.0 / fast / 200)} {_n(2.0 / slow)}",
                           "ac": ".ac dec 20 10 10meg"}, "differential_amplifier")
    return "\n".join([
        _title(f"Differential amplifier, Vout = {_n(gain)} x (V2 - V1) "
               f"(R1 = R3 = {_n(r1_ohms)}, Rf = R4 = {_n(rf)})"),
        _opamp_subckt(),
        f"V1 in1 0 {_sine(v1_peak, f1_hz)}",
        f"V2 in2 0 {_square(v2_peak, f2_hz)}",
        f"R1 in1 n1 {_n(r1_ohms)}",
        f"Rf n1 out {_n(rf)}",
        f"R3 in2 n2 {_n(r1_ohms)}",
        f"R4 n2 0 {_n(rf)}",
        "XU1 n2 n1 out opamp",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(differential_amplifier)


if __name__ == "__main__":
    main()
