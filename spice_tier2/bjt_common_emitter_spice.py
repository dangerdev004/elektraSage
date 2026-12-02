"""
bjt_common_emitter_spice.py  -  SPICE / ngspice netlist for: BJT Common-Emitter Amplifier  (Tier 2, item 32)

Run:  python bjt_common_emitter_spice.py                (asks for the values, Enter = default)
      python bjt_common_emitter_spice.py <values...>    (values in the order of the function arguments)
Save: python bjt_common_emitter_spice.py <values...> > bjt_common_emitter.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_VBE_DESIGN, _VT, _n, _npn_model, _pick, _pos, _sine, _title, _tran, run_cli)


def bjt_common_emitter(vcc: float = 12.0, ic_a: float = 1e-3, rc_ohms: float = 4700.0, re_ohms: float = 1000.0,
                       beta: float = 100.0, divider_current_a: float = None, vin_peak: float = 0.5,
                       freq_hz: float = 80.0, cin_f: float = 5e-6, cout_f: float = 5e-6,
                       load_ohms: float = 1e6, analysis: str = "tran") -> str:
    """
    Voltage-divider-biased NPN common-emitter amplifier, emitter resistor NOT bypassed, so the
    gain is set by the resistor ratio:  Av ~ -Rc / Re   (more exactly -Rc / (Re + Vt/Ic)).
    Bias (IE ~ IC, VBE = 0.7 V):
        VE = Ic Re,   VB = VE + 0.7,   VC = Vcc - Ic Rc
        ID = divider_current_a (default 10 Ic / beta),   R2 = VB / ID,   R1 = (Vcc - VB) / (ID + IB)
    (R1 also carries the base current IB = Ic / beta, which the plain textbook R1 = (Vcc - VB) / ID
    forgets; without that term VB, and so Ic, come out about 10 % low.)
    Cin couples the source to the base, Cout couples the collector to the load.
    The transistor model's Is is set so that VBE = 0.7 V at exactly Ic.
    Output: out (after Cout), nodes b, c, e are the transistor terminals.
    """
    _pos(vcc=vcc, ic_a=ic_a, rc_ohms=rc_ohms, re_ohms=re_ohms, beta=beta, vin_peak=vin_peak,
         freq_hz=freq_hz, cin_f=cin_f, cout_f=cout_f, load_ohms=load_ohms)
    ve = ic_a * re_ohms
    vb = ve + _VBE_DESIGN
    vc = vcc - ic_a * rc_ohms
    if vb >= vcc:
        raise ValueError(f"VB ({vb:.3g} V) would reach Vcc: lower Ic or Re")
    if vc - ve < 1.0:
        raise ValueError(f"VCE would be only {vc - ve:.3g} V, the transistor would saturate: lower Ic, Rc or Re")
    ib = ic_a / beta
    idv = 10 * ib if divider_current_a is None else divider_current_a
    if idv <= ib:
        raise ValueError("divider_current_a must be greater than Ic / beta")
    r2 = vb / idv
    r1 = (vcc - vb) / (idv + ib)
    gain = rc_ohms / (re_ohms + _VT / ic_a)
    if vin_peak * gain > min(vc - ve - 0.2, vc):
        warnings.warn(f"bjt_common_emitter: expected output peak {vin_peak * gain:.3g} V is larger than the "
                      f"headroom (about {min(vc - ve - 0.2, vc):.3g} V): the output will clip.", stacklevel=2)
    r_base = r1 * r2 / (r1 + r2)
    if 1 / (2 * math.pi * freq_hz * cin_f) > r_base / 10:
        warnings.warn("bjt_common_emitter: Cin is small for this frequency (its reactance is not small next "
                      "to the base divider): the signal will be attenuated.", stacklevel=2)
    sim = _pick(analysis, {"tran": _tran(1.0 / freq_hz, 5, 200),
                           "ac": ".ac dec 20 1 1e6", "op": ".op"}, "bjt_common_emitter")
    return "\n".join([
        _title(f"BJT common-emitter amplifier, Vcc = {_n(vcc)} V, Ic = {_n(ic_a)} A, gain about -{gain:.3g} "
               f"(R1 = {_n(r1)}, R2 = {_n(r2)}, Rc = {_n(rc_ohms)}, Re = {_n(re_ohms)})"),
        _npn_model(ic_a, beta),
        f"Vcc vcc 0 {_n(vcc)}",
        f"Vin in 0 {_sine(vin_peak, freq_hz)} AC {_n(vin_peak)}",
        f"Cin in b {_n(cin_f)}",
        f"R1 vcc b {_n(r1)}",
        f"R2 b 0 {_n(r2)}",
        f"Rc vcc c {_n(rc_ohms)}",
        f"Re e 0 {_n(re_ohms)}",
        "Q1 c b e qn",
        f"Cout c out {_n(cout_f)}",
        f"RL out 0 {_n(load_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(bjt_common_emitter)


if __name__ == "__main__":
    main()
