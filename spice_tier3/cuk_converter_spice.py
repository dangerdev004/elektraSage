"""
cuk_converter_spice.py  -  SPICE / ngspice netlist for: Cuk Converter  (Tier 3, item 44)

Run:  python cuk_converter_spice.py                (asks for the values, Enter = default)
      python cuk_converter_spice.py <values...>    (values in the order of the function arguments)
Save: python cuk_converter_spice.py <values...> > cuk_converter.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_SWITCH_MODELS, _conv_inputs, _conv_sim, _n, _pwm, _title, run_cli)


def cuk_converter(vin_v: float = 12.0, vout_v: float = 12.0, iout_a: float = 0.5, fsw_hz: float = 100e3,
                  ripple_current_ratio: float = 0.3, ripple_v_ratio: float = 0.01,
                  diode_drop_v: float = 0.4, cycles: int = 150, analysis: str = "tran") -> str:
    """
    Cuk converter (inverting, with inductors at both input and output so both currents are smooth),
    continuous conduction, fixed duty cycle (open loop). vout_v is the magnitude of the negative output.
        D    = (|Vout| + Vd) / (Vin + |Vout| + Vd)
        I1   = Iout |Vout| / Vin,   I2 = Iout            (average inductor currents)
        L1   = Vin D / (fsw r I1),  L2 = Vin D / (fsw r I2)     (r = ripple_current_ratio)
        C1   = Iout D / (fsw dV1),  dV1 = 5 % of (Vin + |Vout|)  (energy-transfer capacitor)
        C2   = r I2 / (8 fsw dV),   dV = ripple_v_ratio * |Vout|
    Load RL = |Vout| / Iout. Output: out (negative). Nodes: a (switch node), b (diode node), g.
    Starts from the ideal steady state; real losses make |Vout| a little lower than the design value.
    """
    _conv_inputs("cuk_converter", vin_v, vout_v, iout_a, fsw_hz, ripple_current_ratio, ripple_v_ratio, diode_drop_v)
    d = (vout_v + diode_drop_v) / (vin_v + vout_v + diode_drop_v)
    i1 = iout_a * vout_v / vin_v
    l1 = vin_v * d / (fsw_hz * ripple_current_ratio * i1)
    l2 = vin_v * d / (fsw_hz * ripple_current_ratio * iout_a)
    vc1 = vin_v + vout_v
    c1 = iout_a * d / (fsw_hz * 0.05 * vc1)
    c2 = ripple_current_ratio * iout_a / (8.0 * fsw_hz * ripple_v_ratio * vout_v)
    rl = vout_v / iout_a
    return "\n".join([
        _title(f"Cuk converter {_n(vin_v)} V -> -{_n(vout_v)} V at {_n(iout_a)} A, fsw = {_n(fsw_hz)} Hz, "
               f"D = {d:.4f} (L1 = {_n(l1)}, L2 = {_n(l2)}, C1 = {_n(c1)}, C2 = {_n(c2)}, RL = {_n(rl)})"),
        _SWITCH_MODELS,
        f"Vin vin 0 {_n(vin_v)}",
        f"Vg g 0 {_pwm(5.0, d, fsw_hz)}",
        f"L1 vin a {_n(l1)} IC={_n(i1)}",
        "S1 a 0 g 0 swpwr",
        f"C1 a b {_n(c1)} IC={_n(vc1)}",
        "D1 b 0 dsch",
        f"L2 b out {_n(l2)} IC=-{_n(iout_a)}",
        f"C2 out 0 {_n(c2)} IC=-{_n(vout_v)}",
        f"RL out 0 {_n(rl)}",
        _conv_sim(analysis, fsw_hz, cycles, "cuk_converter"),
        ".end",
    ]) + "\n"


def main():
    run_cli(cuk_converter)


if __name__ == "__main__":
    main()
