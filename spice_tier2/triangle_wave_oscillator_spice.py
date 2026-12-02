"""
triangle_wave_oscillator_spice.py  -  SPICE / ngspice netlist for: Triangle Wave Generator  (Tier 2, item 25)

Run:  python triangle_wave_oscillator_spice.py                (asks for the values, Enter = default)
      python triangle_wave_oscillator_spice.py <values...>    (values in the order of the function arguments)
Save: python triangle_wave_oscillator_spice.py <values...> > triangle_wave_oscillator.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_n, _opamp_subckt, _pick, _pos, _title, OPAMP_RAIL_V, run_cli)


def triangle_wave_oscillator(f_hz: float = 156.25, vpk_v: float = 6.0, c_f: float = 4e-7,
                             rfb_ohms: float = 10000.0, analysis: str = "tran") -> str:
    """
    Triangle / square-wave oscillator: a Schmitt-trigger comparator (+/-15 V) driving an inverting
    integrator whose output feeds back to the comparator.
        comparator (+) input = divider of the comparator output (through Rfb) and the triangle (R1)
        triangle peak  Vpk = 15 V * R1 / Rfb          =>   R1 = Rfb Vpk / 15
        slope = 15 V / (Rint C), one period = 4 Vpk / slope
        f = 15 / (4 Vpk Rint C)                       =>   Rint = 15 / (4 Vpk f C)
    Outputs: tri (triangle, +/-Vpk) and sq (square wave, +/-15 V). The capacitor starts charged to
    -0.9 Vpk with the comparator high, so the oscillation starts at once (uic is used).
    """
    _pos(f_hz=f_hz, vpk_v=vpk_v, c_f=c_f, rfb_ohms=rfb_ohms)
    if vpk_v >= OPAMP_RAIL_V:
        raise ValueError("vpk_v must be below 15 V (the comparator level)")
    r1 = rfb_ohms * vpk_v / OPAMP_RAIL_V
    r_int = OPAMP_RAIL_V / (4.0 * vpk_v * f_hz * c_f)
    v0 = -0.9 * vpk_v
    t = 1.0 / f_hz
    sim = _pick(analysis, {"tran": f".tran {_n(t / 500)} {_n(5 * t)} uic"}, "triangle_wave_oscillator")
    return "\n".join([
        _title(f"Triangle / square oscillator, f = {_n(f_hz)} Hz, peak +/-{_n(vpk_v)} V "
               f"(Rint = {_n(r_int)}, C = {_n(c_f)}, R1 = {_n(r1)}, Rfb = {_n(rfb_ohms)})"),
        _opamp_subckt(clamp=True),
        "XU2 pc 0 sq opamp",
        f"R1 tri pc {_n(r1)}",
        f"Rfb sq pc {_n(rfb_ohms)}",
        "XU1 0 ni tri opamp",
        f"Rint sq ni {_n(r_int)}",
        f"C1 ni tri {_n(c_f)} IC={_n(-v0)}",
        f".ic V(tri)={_n(v0)} V(sq)={_n(OPAMP_RAIL_V)} V(ni)=0",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(triangle_wave_oscillator)


if __name__ == "__main__":
    main()
