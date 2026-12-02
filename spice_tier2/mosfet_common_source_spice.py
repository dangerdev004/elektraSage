"""
mosfet_common_source_spice.py  -  SPICE / ngspice netlist for: MOSFET Common-Source Amplifier  (Tier 2, item 34)

Run:  python mosfet_common_source_spice.py                (asks for the values, Enter = default)
      python mosfet_common_source_spice.py <values...>    (values in the order of the function arguments)
Save: python mosfet_common_source_spice.py <values...> > mosfet_common_source.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_MOS_BETA, _MOS_VT, _n, _pick, _pos, _sine, _title, _tran, run_cli)


def mosfet_common_source(vdd: float = 15.0, vss: float = 15.0, id_a: float = 1e-3, gain: float = 5.0,
                         load_ohms: float = 50000.0, vin_peak: float = 0.05, freq_hz: float = 40.0,
                         cs_f: float = 100e-6, cout_f: float = 1e-6, analysis: str = "tran") -> str:
    """
    N-MOSFET common-source amplifier, dual supply (+Vdd, -Vss), gate tied to the source signal
    (DC level 0 V), source resistor Rs to -Vss bypassed by Cs.
    Square law (level-1, Vt = 1.5 V, beta = 0.02 A/V^2, lambda = 0):
        Vov = sqrt(2 Id / beta),  gm = beta Vov,  VGS = Vt + Vov,  VS = -VGS
        Rs = (Vss - VGS) / Id
        |A| = gm (Rd || RL)   =>   Rd = 1 / (gm / |A| - 1 / RL)
    The output is inverted. Saturation needs VDS = Vdd - Id Rd + VGS >= Vov.
    Output: out (after Cout); nodes d and s are the drain and source.
    """
    gain = abs(gain)
    _pos(vdd=vdd, vss=vss, id_a=id_a, gain=gain, load_ohms=load_ohms, vin_peak=vin_peak, freq_hz=freq_hz,
         cs_f=cs_f, cout_f=cout_f)
    vov = math.sqrt(2 * id_a / _MOS_BETA)
    gm = _MOS_BETA * vov
    vgs = _MOS_VT + vov
    if vgs >= vss:
        raise ValueError(f"Vgs = {vgs:.3g} V is not below Vss: lower Id or raise Vss")
    rs = (vss - vgs) / id_a
    rl_needed = gain / gm
    if rl_needed >= load_ohms:
        raise ValueError(f"gain {gain:g} is not reachable: at Id = {id_a:g} A the limit is gm RL = {gm * load_ohms:.4g}")
    rd = 1.0 / (1.0 / rl_needed - 1.0 / load_ohms)
    vds = vdd - id_a * rd + vgs
    if vds < vov:
        raise ValueError(f"VDS would be {vds:.3g} V, below Vov = {vov:.3g} V: the MOSFET leaves saturation")
    if vin_peak * gain > min(vds - vov, id_a * rd):
        warnings.warn("mosfet_common_source: expected output peak is larger than the headroom: the output "
                      "will clip or leave saturation.", stacklevel=2)
    sim = _pick(analysis, {"tran": _tran(1.0 / freq_hz, 5, 200), "ac": ".ac dec 20 1 1e6", "op": ".op"},
                "mosfet_common_source")
    return "\n".join([
        _title(f"N-MOSFET common-source amplifier, gain about -{gain:g}, Id = {_n(id_a)} A "
               f"(Rd = {_n(rd)}, Rs = {_n(rs)}, gm = {_n(gm)} S)"),
        f".model nm nmos(level=1 vto={_n(_MOS_VT)} kp={_n(_MOS_BETA)} lambda=0)",
        f"Vdd vdd 0 {_n(vdd)}",
        f"Vss vss 0 -{_n(vss)}",
        f"Vin g 0 {_sine(vin_peak, freq_hz)} AC {_n(vin_peak)}",
        f"Rd vdd d {_n(rd)}",
        "M1 d g s s nm w=1 l=1",
        f"Rs s vss {_n(rs)}",
        f"Cs s vss {_n(cs_f)}",
        f"Cout d out {_n(cout_f)}",
        f"RL out 0 {_n(load_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(mosfet_common_source)


if __name__ == "__main__":
    main()
