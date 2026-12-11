"""
butterworth_highpass_2nd_spice.py  -  SPICE / ngspice netlist for: Butterworth High-Pass (2nd order)  (Tier 2, item 30)

Run:  python butterworth_highpass_2nd_spice.py                (asks for the values, Enter = default)
      python butterworth_highpass_2nd_spice.py <values...>    (values in the order of the function arguments)
Save: python butterworth_highpass_2nd_spice.py <values...> > butterworth_highpass_2nd.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_n, _opamp_subckt, _pick, _pos, _q_of, _sine, _title, _tran, run_cli)


def butterworth_highpass_2nd(fc_hz: float = 1000.0, c_f: float = 10e-9, gain: float = 1.0,
                             response="butterworth", vin_peak: float = 1.0, analysis: str = "ac") -> str:
    """
    Second-order multiple-feedback (Rauch) high-pass filter, inverting, gain -K.
        input C -> node a;  a: Rg to ground, Cf = C/K to the output, C to the op-amp's inverting input;
        Rf from the output to the inverting input.
        H(s) = -K s^2 / (s^2 + s w0/Q + w0^2),   w0 = 2 pi fc
    Design with C chosen (the two input capacitors equal), Cf = C / K:
        Rf = Q (2K + 1) / (w0 C),    Rg = K / (w0 C Q (2K + 1))
    response as in butterworth_lowpass_2nd ("butterworth" Q = 0.7071 by default).
    """
    _pos(fc_hz=fc_hz, c_f=c_f, gain=gain, vin_peak=vin_peak)
    q = _q_of(response)
    w0 = 2 * math.pi * fc_hz
    k = gain
    cf = c_f / k
    rf = q * (2 * k + 1) / (w0 * c_f)
    rg = k / (w0 * c_f * q * (2 * k + 1))
    if min(rf, rg) < 100 or max(rf, rg) > 1e6:
        warnings.warn(f"butterworth_highpass_2nd: resistors {_n(rg)} and {_n(rf)} ohm are outside the practical "
                      f"100 ohm - 1 Mohm range: change C.", stacklevel=2)
    sim = _pick(analysis, {"ac": f".ac dec 40 {_n(fc_hz / 100)} {_n(fc_hz * 100)}",
                           "tran": _tran(1.0 / fc_hz, 6, 200)}, "butterworth_highpass_2nd")
    return "\n".join([
        _title(f"2nd-order MFB high-pass, fc = {_n(fc_hz)} Hz, Q = {q:.4f}, gain -{_n(k)} "
               f"(Rg = {_n(rg)}, Rf = {_n(rf)}, C = {_n(c_f)}, Cf = {_n(cf)})"),
        _opamp_subckt(),
        f"Vin in 0 {_sine(vin_peak, fc_hz)} AC {_n(vin_peak)}",
        f"C1 in a {_n(c_f)}",
        f"Rg a 0 {_n(rg)}",
        f"Cf a out {_n(cf)}",
        f"C2 a b {_n(c_f)}",
        f"Rf b out {_n(rf)}",
        "XU1 0 b out opamp",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(butterworth_highpass_2nd)


if __name__ == "__main__":
    main()
