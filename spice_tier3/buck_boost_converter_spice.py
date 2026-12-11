"""
buck_boost_converter_spice.py  -  SPICE / ngspice netlist for: Buck-Boost Converter (Inverting)  (Tier 3, item 43)

Run:  python buck_boost_converter_spice.py                (asks for the values, Enter = default)
      python buck_boost_converter_spice.py <values...>    (values in the order of the function arguments)
Save: python buck_boost_converter_spice.py <values...> > buck_boost_converter.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_SWITCH_MODELS, _conv_inputs, _conv_sim, _n, _pwm, _title, run_cli)


def buck_boost_converter(vin_v: float = 12.0, vout_v: float = 12.0, iout_a: float = 0.5, fsw_hz: float = 100e3,
                         ripple_current_ratio: float = 0.3, ripple_v_ratio: float = 0.01,
                         diode_drop_v: float = 0.4, cycles: int = 150, analysis: str = "tran") -> str:
    """
    Inverting buck-boost converter, continuous conduction, fixed duty cycle (open loop). The output is
    NEGATIVE; vout_v is its magnitude, and it can be smaller or larger than Vin.
        D   = (|Vout| + Vd) / (Vin + |Vout| + Vd)
        IL  = Iout / (1 - D)                           (average inductor current)
        dIL = ripple_current_ratio * IL
        L   = Vin D / (fsw dIL)
        C   = Iout D / (fsw dV),   dV = ripple_v_ratio * |Vout|
    Load RL = |Vout| / Iout. Output: out (negative). Nodes: sw, g.
    Starts from the ideal steady state; real losses make |Vout| a little lower than the design value.
    """
    _conv_inputs("buck_boost_converter", vin_v, vout_v, iout_a, fsw_hz, ripple_current_ratio, ripple_v_ratio, diode_drop_v)
    d = (vout_v + diode_drop_v) / (vin_v + vout_v + diode_drop_v)
    if d > 0.8:
        warnings.warn(f"buck_boost_converter: duty cycle {d:.2f} is very high: expect noticeably lower output.",
                      stacklevel=2)
    il = iout_a / (1.0 - d)
    dil = ripple_current_ratio * il
    l_h = vin_v * d / (fsw_hz * dil)
    c_f = iout_a * d / (fsw_hz * ripple_v_ratio * vout_v)
    rl = vout_v / iout_a
    return "\n".join([
        _title(f"Inverting buck-boost converter {_n(vin_v)} V -> -{_n(vout_v)} V at {_n(iout_a)} A, "
               f"fsw = {_n(fsw_hz)} Hz, D = {d:.4f} (L = {_n(l_h)}, C = {_n(c_f)}, RL = {_n(rl)})"),
        _SWITCH_MODELS,
        f"Vin vin 0 {_n(vin_v)}",
        f"Vg g 0 {_pwm(5.0, d, fsw_hz)}",
        "S1 vin sw g 0 swpwr",
        f"L1 sw 0 {_n(l_h)} IC={_n(il)}",
        "D1 out sw dsch",
        f"C1 out 0 {_n(c_f)} IC=-{_n(vout_v)}",
        f"RL out 0 {_n(rl)}",
        _conv_sim(analysis, fsw_hz, cycles, "buck_boost_converter"),
        ".end",
    ]) + "\n"


def main():
    run_cli(buck_boost_converter)


if __name__ == "__main__":
    main()
