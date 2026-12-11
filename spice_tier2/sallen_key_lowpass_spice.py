"""
sallen_key_lowpass_spice.py  -  SPICE / ngspice netlist for: Sallen-Key Low-Pass  (Tier 2, item 27)

Run:  python sallen_key_lowpass_spice.py                (asks for the values, Enter = default)
      python sallen_key_lowpass_spice.py <values...>    (values in the order of the function arguments)
Save: python sallen_key_lowpass_spice.py <values...> > sallen_key_lowpass.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_n, _opamp_subckt, _pick, _sine, _sk_design, _title, _tran, run_cli)


def sallen_key_lowpass(f0_hz: float = 100.0, c_f: float = 1.59e-7, response="butterworth",
                       rg_ohms: float = 10000.0, vin_peak: float = 1.0, analysis: str = "ac") -> str:
    """
    Second-order Sallen-Key (VCVS) low-pass, equal components R1 = R2 = R, C1 = C2 = C:
        f0 = 1 / (2 pi R C)   =>   R = 1 / (2 pi f0 C)
        Q = 1 / (3 - K),  K = 1 + Rf/Rg   =>   Rf = (K - 1) Rg,   K = 3 - 1/Q
    response = "butterworth" (Q 0.707, flat), "bessel" (Q 0.577) or a number for Q.
    """
    r, q, k, rf = _sk_design(f0_hz, c_f, response, rg_ohms, "sallen_key_lowpass")
    sim = _pick(analysis, {"ac": f".ac dec 40 {_n(f0_hz / 100)} {_n(f0_hz * 100)}",
                           "tran": _tran(1.0 / f0_hz, 5)}, "sallen_key_lowpass")
    return "\n".join([
        _title(f"Sallen-Key low-pass, f0 = {_n(f0_hz)} Hz, Q = {q:.4g}, K = {k:.4g} "
               f"(R = {_n(r)}, C = {_n(c_f)}, Rg = {_n(rg_ohms)}, Rf = {_n(rf)})"),
        _opamp_subckt(),
        f"Vin in 0 {_sine(vin_peak, f0_hz)}",
        f"R1 in a {_n(r)}",
        f"R2 a b {_n(r)}",
        f"C1 a out {_n(c_f)}",
        f"C2 b 0 {_n(c_f)}",
        "XU1 b inn out opamp",
        f"Rf out inn {_n(rf)}",
        f"Rg inn 0 {_n(rg_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(sallen_key_lowpass)


if __name__ == "__main__":
    main()
