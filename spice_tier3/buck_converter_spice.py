"""
buck_converter_spice.py  -  SPICE / ngspice netlist for: Buck Converter (Step-Down)  (Tier 3, item 41)

Run:  python buck_converter_spice.py                (asks for the values, Enter = default)
      python buck_converter_spice.py <values...>    (values in the order of the function arguments)
Save: python buck_converter_spice.py <values...> > buck_converter.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_SWITCH_MODELS, _conv_inputs, _conv_sim, _n, _pwm, _title, run_cli)


def buck_converter(vin_v: float = 12.0, vout_v: float = 5.0, iout_a: float = 1.0, fsw_hz: float = 100e3,
                   ripple_current_ratio: float = 0.3, ripple_v_ratio: float = 0.01,
                   diode_drop_v: float = 0.4, cycles: int = 150, analysis: str = "tran") -> str:
    """
    Step-down (buck) converter, continuous conduction, fixed duty cycle (open loop).
        D  = (Vout + Vd) / (Vin + Vd)                  (Vd = diode drop; D = Vout / Vin when Vd = 0)
        dIL = ripple_current_ratio * Iout              (peak-to-peak inductor ripple)
        L  = (Vin - Vout) D / (fsw dIL)
        C  = dIL / (8 fsw dV),   dV = ripple_v_ratio * Vout
    Load RL = Vout / Iout. The switch is on for D of each period; the diode freewheels the inductor.
    Output: out. Nodes: sw (switch node), g (gate drive). Starts from the ideal steady state.
    Real losses (switch 20 mohm, diode) make the output a little lower than the design value.
    """
    _conv_inputs("buck_converter", vin_v, vout_v, iout_a, fsw_hz, ripple_current_ratio, ripple_v_ratio, diode_drop_v)
    if vout_v >= vin_v:
        raise ValueError("a buck converter needs vout_v < vin_v (use boost_converter to step up)")
    d = (vout_v + diode_drop_v) / (vin_v + diode_drop_v)
    dil = ripple_current_ratio * iout_a
    l_h = (vin_v - vout_v) * d / (fsw_hz * dil)
    c_f = dil / (8.0 * fsw_hz * ripple_v_ratio * vout_v)
    rl = vout_v / iout_a
    return "\n".join([
        _title(f"Buck converter {_n(vin_v)} V -> {_n(vout_v)} V at {_n(iout_a)} A, fsw = {_n(fsw_hz)} Hz, "
               f"D = {d:.4f} (L = {_n(l_h)}, C = {_n(c_f)}, RL = {_n(rl)})"),
        _SWITCH_MODELS,
        f"Vin vin 0 {_n(vin_v)}",
        f"Vg g 0 {_pwm(5.0, d, fsw_hz)}",
        "S1 vin sw g 0 swpwr",
        "D1 0 sw dsch",
        f"L1 sw out {_n(l_h)} IC={_n(iout_a)}",
        f"C1 out 0 {_n(c_f)} IC={_n(vout_v)}",
        f"RL out 0 {_n(rl)}",
        _conv_sim(analysis, fsw_hz, cycles, "buck_converter"),
        ".end",
    ]) + "\n"


def main():
    run_cli(buck_converter)


if __name__ == "__main__":
    main()
