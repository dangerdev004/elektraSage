"""
boost_converter_spice.py  -  SPICE / ngspice netlist for: Boost Converter (Step-Up)  (Tier 3, item 42)

Run:  python boost_converter_spice.py                (asks for the values, Enter = default)
      python boost_converter_spice.py <values...>    (values in the order of the function arguments)
Save: python boost_converter_spice.py <values...> > boost_converter.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_SWITCH_MODELS, _conv_inputs, _conv_sim, _n, _pwm, _title, run_cli)


def boost_converter(vin_v: float = 5.0, vout_v: float = 12.0, iout_a: float = 0.5, fsw_hz: float = 100e3,
                    ripple_current_ratio: float = 0.3, ripple_v_ratio: float = 0.01,
                    diode_drop_v: float = 0.4, cycles: int = 150, analysis: str = "tran") -> str:
    """
    Step-up (boost) converter, continuous conduction, fixed duty cycle (open loop).
        D   = 1 - Vin / (Vout + Vd)
        Iin = Iout / (1 - D)                           (average inductor current)
        dIL = ripple_current_ratio * Iin
        L   = Vin D / (fsw dIL)
        C   = Iout D / (fsw dV),   dV = ripple_v_ratio * Vout
    Load RL = Vout / Iout. Output: out. Nodes: sw (switch / diode node), g (gate drive).
    Starts from the ideal steady state; real losses make the output a little lower than the design value.
    """
    _conv_inputs("boost_converter", vin_v, vout_v, iout_a, fsw_hz, ripple_current_ratio, ripple_v_ratio, diode_drop_v)
    if vout_v <= vin_v:
        raise ValueError("a boost converter needs vout_v > vin_v (use buck_converter to step down)")
    d = 1.0 - vin_v / (vout_v + diode_drop_v)
    if d > 0.85:
        warnings.warn(f"boost_converter: duty cycle {d:.2f} is very high: losses make the real gain fall well "
                      f"short of the ideal one. Keep Vout / Vin below about 5.", stacklevel=2)
    iin = iout_a / (1.0 - d)
    dil = ripple_current_ratio * iin
    l_h = vin_v * d / (fsw_hz * dil)
    c_f = iout_a * d / (fsw_hz * ripple_v_ratio * vout_v)
    rl = vout_v / iout_a
    return "\n".join([
        _title(f"Boost converter {_n(vin_v)} V -> {_n(vout_v)} V at {_n(iout_a)} A, fsw = {_n(fsw_hz)} Hz, "
               f"D = {d:.4f} (L = {_n(l_h)}, C = {_n(c_f)}, RL = {_n(rl)})"),
        _SWITCH_MODELS,
        f"Vin vin 0 {_n(vin_v)}",
        f"Vg g 0 {_pwm(5.0, d, fsw_hz)}",
        f"L1 vin sw {_n(l_h)} IC={_n(iin)}",
        "S1 sw 0 g 0 swpwr",
        "D1 sw out dsch",
        f"C1 out 0 {_n(c_f)} IC={_n(vout_v)}",
        f"RL out 0 {_n(rl)}",
        _conv_sim(analysis, fsw_hz, cycles, "boost_converter"),
        ".end",
    ]) + "\n"


def main():
    run_cli(boost_converter)


if __name__ == "__main__":
    main()
