"""
sallen_key_highpass_spice.py  -  SPICE / ngspice netlist for: Sallen-Key High-Pass  (Tier 2, item 28)

Run:  python sallen_key_highpass_spice.py                (asks for the values, Enter = default)
      python sallen_key_highpass_spice.py <values...>    (values in the order of the function arguments)
Save: python sallen_key_highpass_spice.py <values...> > sallen_key_highpass.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_n, _opamp_subckt, _pick, _sine, _sk_design, _title, _tran, run_cli)


def sallen_key_highpass(f0_hz: float = 100.0, c_f: float = 5.3e-8, response="butterworth",
                        rg_ohms: float = 10000.0, vin_peak: float = 1.0, analysis: str = "ac") -> str:
    """
    Second-order Sallen-Key (VCVS) high-pass, equal components (the low-pass with every R and C swapped):
        f0 = 1 / (2 pi R C)   =>   R = 1 / (2 pi f0 C)
        Q = 1 / (3 - K),  K = 1 + Rf/Rg   =>   Rf = (K - 1) Rg
    The gain far above f0 settles at K. response = "butterworth", "bessel" or a number for Q.
    """
    r, q, k, rf = _sk_design(f0_hz, c_f, response, rg_ohms, "sallen_key_highpass")
    sim = _pick(analysis, {"ac": f".ac dec 40 {_n(f0_hz / 100)} {_n(f0_hz * 100)}",
                           "tran": _tran(1.0 / f0_hz, 5)}, "sallen_key_highpass")
    return "\n".join([
        _title(f"Sallen-Key high-pass, f0 = {_n(f0_hz)} Hz, Q = {q:.4g}, K = {k:.4g} "
               f"(R = {_n(r)}, C = {_n(c_f)}, Rg = {_n(rg_ohms)}, Rf = {_n(rf)})"),
        _opamp_subckt(),
        f"Vin in 0 {_sine(vin_peak, f0_hz)}",
        f"C1 in a {_n(c_f)}",
        f"C2 a b {_n(c_f)}",
        f"R1 a out {_n(r)}",
        f"R2 b 0 {_n(r)}",
        "XU1 b inn out opamp",
        f"Rf out inn {_n(rf)}",
        f"Rg inn 0 {_n(rg_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(sallen_key_highpass)


if __name__ == "__main__":
    main()
