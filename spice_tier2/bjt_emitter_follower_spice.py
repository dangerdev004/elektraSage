"""
bjt_emitter_follower_spice.py  -  SPICE / ngspice netlist for: BJT Emitter Follower  (Tier 2, item 33)

Run:  python bjt_emitter_follower_spice.py                (asks for the values, Enter = default)
      python bjt_emitter_follower_spice.py <values...>    (values in the order of the function arguments)
Save: python bjt_emitter_follower_spice.py <values...> > bjt_emitter_follower.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_VBE_DESIGN, _VT, _n, _npn_model, _pick, _pos, _sine, _title, _tran, run_cli)


def bjt_emitter_follower(vcc: float = 12.0, ic_a: float = 2e-3, re_ohms: float = 3000.0, beta: float = 100.0,
                         divider_current_a: float = None, vin_peak: float = 2.0, freq_hz: float = 40.0,
                         cin_f: float = 3e-6, analysis: str = "tran") -> str:
    """
    NPN emitter follower (common collector): collector on Vcc, output at the emitter across Re.
    Gain is close to +1 (Re / (Re + Vt/Ic)); Re and Ic only set the bias and the output impedance.
        VE = Ic Re,  VB = VE + 0.7,  VCE = Vcc - VE
        ID = divider_current_a (default 10 Ic / beta),  R2 = VB / ID,  R1 = (Vcc - VB) / (ID + IB)
    Cin couples the source to the base; the output (node out = emitter) is DC-coupled.
    """
    _pos(vcc=vcc, ic_a=ic_a, re_ohms=re_ohms, beta=beta, vin_peak=vin_peak, freq_hz=freq_hz, cin_f=cin_f)
    ve = ic_a * re_ohms
    vb = ve + _VBE_DESIGN
    if vb >= vcc or vcc - ve <= 0.5:
        raise ValueError("Ic Re is too large for this Vcc (VB would reach Vcc / VCE would be < 0.5 V)")
    ib = ic_a / beta
    idv = 10 * ib if divider_current_a is None else divider_current_a
    if idv <= ib:
        raise ValueError("divider_current_a must be greater than Ic / beta")
    r2, r1 = vb / idv, (vcc - vb) / (idv + ib)
    if vin_peak > min(ve, vcc - ve - 0.3):
        warnings.warn("bjt_emitter_follower: input peak is larger than the headroom around the bias point: "
                      "the output will clip.", stacklevel=2)
    r_base = r1 * r2 / (r1 + r2)
    if 1 / (2 * math.pi * freq_hz * cin_f) > r_base / 10:
        warnings.warn("bjt_emitter_follower: Cin is small for this frequency: the input will be attenuated.",
                      stacklevel=2)
    gain = re_ohms / (re_ohms + _VT / ic_a)
    sim = _pick(analysis, {"tran": _tran(1.0 / freq_hz, 5, 200), "ac": ".ac dec 20 1 1e6", "op": ".op"},
                "bjt_emitter_follower")
    return "\n".join([
        _title(f"BJT emitter follower, Vcc = {_n(vcc)} V, Ic = {_n(ic_a)} A, gain about {gain:.4f} "
               f"(R1 = {_n(r1)}, R2 = {_n(r2)}, Re = {_n(re_ohms)})"),
        _npn_model(ic_a, beta),
        f"Vcc vcc 0 {_n(vcc)}",
        f"Vin in 0 {_sine(vin_peak, freq_hz)} AC {_n(vin_peak)}",
        f"Cin in b {_n(cin_f)}",
        f"R1 vcc b {_n(r1)}",
        f"R2 b 0 {_n(r2)}",
        "Q1 vcc b out qn",
        f"Re out 0 {_n(re_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(bjt_emitter_follower)


if __name__ == "__main__":
    main()
