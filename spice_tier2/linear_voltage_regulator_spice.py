"""
linear_voltage_regulator_spice.py  -  SPICE / ngspice netlist for: Linear Voltage Regulator  (Tier 2, item 21)

Run:  python linear_voltage_regulator_spice.py                (asks for the values, Enter = default)
      python linear_voltage_regulator_spice.py <values...>    (values in the order of the function arguments)
Save: python linear_voltage_regulator_spice.py <values...> > linear_voltage_regulator.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_n, _opamp_subckt, _pick, _pos, _title, run_cli)


def linear_voltage_regulator(vin_v: float = 15.0, vout_v: float = 9.0, vz_v: float = 5.1, iz_a: float = 5e-3,
                             rload_ohms: float = 100.0, r2_ohms: float = 10000.0, vin_ripple_v: float = 1.0,
                             ripple_hz: float = 100.0, cout_f: float = 10e-6, analysis: str = "tran") -> str:
    """
    Series linear regulator: a zener diode (fed from Vin through Rz) gives the reference Vz; an op-amp
    compares it with the output divider R1/R2 and drives an NPN pass transistor (emitter follower):
        Vout = Vz (1 + R1 / R2)      =>   R1 = R2 (Vout / Vz - 1)
        Rz = (Vin - Vz) / Iz
    Vin carries a sine ripple of vin_ripple_v (peak) at ripple_hz so the line rejection can be seen.
    Needs Vin >= Vout + about 1.5 V (pass transistor 0.7 V plus the op-amp's output limit) and Vout > Vz.
    Pass-transistor dissipation (Vin - Vout) * Iload is quoted in the title: a linear regulator turns the
    voltage difference into heat. Output: out. Nodes: ref (zener), fb (divider), g (pass base).
    """
    _pos(vin_v=vin_v, vout_v=vout_v, vz_v=vz_v, iz_a=iz_a, rload_ohms=rload_ohms, r2_ohms=r2_ohms,
         ripple_hz=ripple_hz, cout_f=cout_f)
    if vin_ripple_v < 0:
        raise ValueError("vin_ripple_v must be >= 0")
    if vout_v <= vz_v:
        raise ValueError("vout_v must be larger than the zener voltage (the op-amp can only scale the reference up)")
    if vin_v - vin_ripple_v < vout_v + 1.5:
        raise ValueError(f"vin_v (minus its ripple) must be at least vout_v + 1.5 V = {vout_v + 1.5:g} V "
                         f"(dropout of the pass transistor and op-amp)")
    if vin_v - vin_ripple_v <= vz_v + 1.0:
        raise ValueError("vin_v is too close to the zener voltage to bias the zener")
    r1 = r2_ohms * (vout_v / vz_v - 1.0)
    rz = (vin_v - vz_v) / iz_a
    iload = vout_v / rload_ohms
    p_pass = (vin_v - vout_v) * iload
    if iload > 0.5:
        warnings.warn(f"linear_voltage_regulator: load current {iload:.3g} A is large for the generic pass transistor.",
                      stacklevel=2)
    t = 1.0 / ripple_hz
    sim = _pick(analysis, {"tran": f".tran {_n(t / 200)} {_n(8 * t)}", "op": ".op"}, "linear_voltage_regulator")
    return "\n".join([
        _title(f"Linear regulator {_n(vout_v)} V from {_n(vin_v)} V (zener {_n(vz_v)} V, R1 = {_n(r1)}, "
               f"R2 = {_n(r2_ohms)}, Rz = {_n(rz)}); pass dissipation {p_pass:.3g} W"),
        _opamp_subckt(),
        f".model dz d(is=1e-14 bv={_n(vz_v)} ibv={_n(iz_a)})",
        ".model qpass npn(is=1e-14 bf=50)",
        f"Vin vin 0 DC {_n(vin_v)} SIN({_n(vin_v)} {_n(vin_ripple_v)} {_n(ripple_hz)})",
        f"Rz vin ref {_n(rz)}",
        "Dz 0 ref dz",
        "XU1 ref fb g opamp",
        "Q1 vin g out qpass",
        f"R1 out fb {_n(r1)}",
        f"R2 fb 0 {_n(r2_ohms)}",
        f"Cout out 0 {_n(cout_f)}",
        f"RL out 0 {_n(rload_ohms)}",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(linear_voltage_regulator)


if __name__ == "__main__":
    main()
