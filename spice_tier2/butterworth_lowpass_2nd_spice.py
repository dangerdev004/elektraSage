"""
butterworth_lowpass_2nd_spice.py  -  SPICE / ngspice netlist for: Butterworth Low-Pass (2nd order)  (Tier 2, item 29)

Run:  python butterworth_lowpass_2nd_spice.py                (asks for the values, Enter = default)
      python butterworth_lowpass_2nd_spice.py <values...>    (values in the order of the function arguments)
Save: python butterworth_lowpass_2nd_spice.py <values...> > butterworth_lowpass_2nd.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_n, _opamp_subckt, _pick, _pos, _q_of, _sine, _title, _tran, run_cli)


def butterworth_lowpass_2nd(fc_hz: float = 1000.0, c2_f: float = 10e-9, gain: float = 1.0,
                            response="butterworth", vin_peak: float = 1.0, analysis: str = "ac") -> str:
    """
    Second-order multiple-feedback (Rauch) low-pass filter, inverting, gain -K.
        input R1 -> node a;  a: C1 to ground, R3 to the output, R2 to the op-amp's inverting input;
        C2 from the output to the inverting input.
        H(s) = -K w0^2 / (s^2 + s w0/Q + w0^2),   w0 = 2 pi fc
    Design with C2 chosen, K = R3 / R1 and the smallest C1 that gives real resistors:
        C1 = 4 Q^2 (K + 1) C2
        R3 = 2 Q (K + 1) / (w0 C1),   R2 = 2 Q / (w0 C1),   R1 = R3 / K
    response = "butterworth" (Q = 0.7071, the -3 dB point is exactly fc), "bessel" (Q = 0.5774), "chebyshev_1db"
    (Q = 0.9565 for the usual 1 dB ripple pole; the corner is then the natural frequency, not the -3 dB
    point) or any Q > 0.5. The op-amp inverts: the pass-band phase starts at 180 degrees.
    """
    _pos(fc_hz=fc_hz, c2_f=c2_f, gain=gain, vin_peak=vin_peak)
    q = _q_of(response)
    w0 = 2 * math.pi * fc_hz
    k = gain
    c1 = 4 * q * q * (k + 1) * c2_f
    r3 = 2 * q * (k + 1) / (w0 * c1)
    r2 = 2 * q / (w0 * c1)
    r1 = r3 / k
    if min(r1, r2, r3) < 100 or max(r1, r2, r3) > 1e6:
        warnings.warn(f"butterworth_lowpass_2nd: resistors {_n(r1)}, {_n(r2)}, {_n(r3)} ohm are outside the "
                      f"practical 100 ohm - 1 Mohm range: change C2.", stacklevel=2)
    sim = _pick(analysis, {"ac": f".ac dec 40 {_n(fc_hz / 100)} {_n(fc_hz * 100)}",
                           "tran": _tran(1.0 / fc_hz, 6, 200)}, "butterworth_lowpass_2nd")
    return "\n".join([
        _title(f"2nd-order MFB low-pass, fc = {_n(fc_hz)} Hz, Q = {q:.4f}, gain -{_n(k)} "
               f"(R1 = {_n(r1)}, R2 = {_n(r2)}, R3 = {_n(r3)}, C1 = {_n(c1)}, C2 = {_n(c2_f)})"),
        _opamp_subckt(),
        f"Vin in 0 {_sine(vin_peak, fc_hz)} AC {_n(vin_peak)}",
        f"R1 in a {_n(r1)}",
        f"C1 a 0 {_n(c1)}",
        f"R3 a out {_n(r3)}",
        f"R2 a b {_n(r2)}",
        f"C2 b out {_n(c2_f)}",
        "XU1 0 b out opamp",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(butterworth_lowpass_2nd)


if __name__ == "__main__":
    main()
