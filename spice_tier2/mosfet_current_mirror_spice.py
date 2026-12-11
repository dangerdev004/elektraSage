"""
mosfet_current_mirror_spice.py  -  SPICE / ngspice netlist for: MOSFET Current Mirror  (Tier 2, item 35)

Run:  python mosfet_current_mirror_spice.py                (asks for the values, Enter = default)
      python mosfet_current_mirror_spice.py <values...>    (values in the order of the function arguments)
Save: python mosfet_current_mirror_spice.py <values...> > mosfet_current_mirror.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_MOS_BETA, _MOS_VT, _n, _pick, _pos, _title, run_cli)


def mosfet_current_mirror(vdd: float = 10.0, iref_a: float = 1e-3, load_ohms: float = 100.0,
                          vdd_out: float = None, analysis: str = "op") -> str:
    """
    1:1 N-MOSFET current mirror: Q1 diode-connected (gate to drain) and fed from Vdd through Rref;
    Q2 shares the gate and sinks the output current through the load RL from the output supply Vout.
        Vov = sqrt(2 Iref / beta),  Vgs = Vt + Vov,  Rref = (Vdd - Vgs) / Iref
        Iout = Iref  while Q2 stays saturated:  Vout - Iout RL >= Vov
    analysis "op" gives the operating point (i(Vout) is minus the output current), "dc" sweeps the output
    supply from 0 to vdd_out to show the compliance region (Iout flat once Q2 saturates).
    The model has lambda = 0, so Iout equals Iref exactly in saturation; a real mirror drifts.
    """
    vdd_out = vdd if vdd_out is None else vdd_out
    _pos(vdd=vdd, iref_a=iref_a, load_ohms=load_ohms, vdd_out=vdd_out)
    vov = math.sqrt(2 * iref_a / _MOS_BETA)
    vgs = _MOS_VT + vov
    if vgs >= vdd:
        raise ValueError(f"Q1 needs Vgs = {vgs:.3g} V, not below Vdd: lower Iref or raise Vdd")
    rref = (vdd - vgs) / iref_a
    if vdd_out - iref_a * load_ohms < vov:
        warnings.warn(f"mosfet_current_mirror: Q2's drain would sit at {vdd_out - iref_a * load_ohms:.3g} V, "
                      f"below Vov = {vov:.3g} V: Q2 leaves saturation and Iout < Iref. Keep RL below "
                      f"{(vdd_out - vov) / iref_a:.4g} ohm.", stacklevel=2)
    sim = _pick(analysis, {"op": ".op", "dc": f".dc Vout 0 {_n(vdd_out)} {_n(vdd_out / 200)}"}, "mosfet_current_mirror")
    return "\n".join([
        _title(f"N-MOSFET current mirror, Iref = {_n(iref_a)} A (Rref = {_n(rref)}, RL = {_n(load_ohms)})"),
        f".model nm nmos(level=1 vto={_n(_MOS_VT)} kp={_n(_MOS_BETA)} lambda=0)",
        f"Vdd vdd 0 {_n(vdd)}",
        f"Rref vdd d1 {_n(rref)}",
        "M1 d1 d1 0 0 nm w=1 l=1",
        "M2 d2 d1 0 0 nm w=1 l=1",
        f"Vout vo 0 {_n(vdd_out)}",
        f"RL vo d2 {_n(load_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(mosfet_current_mirror)


if __name__ == "__main__":
    main()
