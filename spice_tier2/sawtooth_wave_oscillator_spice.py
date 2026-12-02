"""
sawtooth_wave_oscillator_spice.py  -  SPICE / ngspice netlist for: Sawtooth Wave Generator  (Tier 2, item 26)

Run:  python sawtooth_wave_oscillator_spice.py                (asks for the values, Enter = default)
      python sawtooth_wave_oscillator_spice.py <values...>    (values in the order of the function arguments)
Save: python sawtooth_wave_oscillator_spice.py <values...> > sawtooth_wave_oscillator.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_DSAW_IS, _DSAW_N, _n, _opamp_subckt, _pick, _pos, _saw_current, _saw_resistance, _title, OPAMP_RAIL_V, run_cli)


def sawtooth_wave_oscillator(f_hz: float = None, rise_fraction: float = None, vpk_v: float = 6.0,
                             c_f: float = 2e-7, r_rise_ohms: float = None, r_fall_ohms: float = None,
                             rfb_ohms: float = 100000.0, analysis: str = "tran") -> str:
    """
    Sawtooth / pulse oscillator: the triangle oscillator with the integrator's input resistor split
    into two diode paths, one for each sign of the comparator output:
        comparator high (+15 V) -> diode + R_fall -> output FALLS
        comparator low  (-15 V) -> diode + R_rise -> output RISES
    The peak is set by the comparator, Vpk = 15 V R1 / Rfb. Each ramp's current comes from
    15 V = I R + Vd(I) (diode n = 2, Is = 1.7e-7 A, as in Falstad), and
        t_rise = 2 Vpk C / I_rise,  t_fall = 2 Vpk C / I_fall,  f = 1 / (t_rise + t_fall).
    Give EITHER f_hz and rise_fraction (both resistors are solved; rise_fraction defaults to 0.96,
    a slow rise and fast fall; 0.5 is a triangle) OR both resistors (frequency and rise fraction
    are then fixed by them). With nothing given: R_rise = 40 kohm, R_fall = 1.5 kohm, as in the export.
    Outputs: saw (+/-Vpk) and sq (comparator, +/-15 V).
    """
    by_f = f_hz is not None or rise_fraction is not None
    by_r = r_rise_ohms is not None or r_fall_ohms is not None
    if by_f and by_r:
        raise ValueError("give either the frequency (and rise fraction) OR the two resistors, not both")
    if by_r and (r_rise_ohms is None or r_fall_ohms is None):
        raise ValueError("give both resistors, r_rise_ohms and r_fall_ohms")
    if by_f and f_hz is None:
        raise ValueError("a rise fraction needs a frequency too")
    _pos(vpk_v=vpk_v, c_f=c_f, rfb_ohms=rfb_ohms)
    if vpk_v >= OPAMP_RAIL_V:
        raise ValueError("vpk_v must be below 15 V")
    r1 = rfb_ohms * vpk_v / OPAMP_RAIL_V
    if by_f:
        _pos(f_hz=f_hz)
        d = 0.96 if rise_fraction is None else rise_fraction
        if not 0.0 < d < 1.0:
            raise ValueError("rise_fraction must be between 0 and 1")
        t_rise, t_fall = d / f_hz, (1.0 - d) / f_hz
        r_rise = _saw_resistance(2.0 * vpk_v * c_f / t_rise)
        r_fall = _saw_resistance(2.0 * vpk_v * c_f / t_fall)
        if r_rise <= 0 or r_fall <= 0:
            raise ValueError("this frequency / rise fraction needs a negative resistor: lower f, C or Vpk")
    else:
        r_rise = 40000.0 if r_rise_ohms is None else r_rise_ohms
        r_fall = 1500.0 if r_fall_ohms is None else r_fall_ohms
        _pos(r_rise_ohms=r_rise, r_fall_ohms=r_fall)
        t_rise = 2.0 * vpk_v * c_f / _saw_current(r_rise)
        t_fall = 2.0 * vpk_v * c_f / _saw_current(r_fall)
    period = t_rise + t_fall
    t_fast = min(t_rise, t_fall)
    v0 = -0.9 * vpk_v
    sim = _pick(analysis, {"tran": f".tran {_n(min(period / 1000, t_fast / 200))} {_n(6 * period)} uic"},
                "sawtooth_wave_oscillator")
    return "\n".join([
        _title(f"Sawtooth oscillator, f = {_n(1 / period)} Hz, rise fraction {t_rise / period:.3f}, "
               f"peak +/-{_n(vpk_v)} V (R_rise = {_n(r_rise)}, R_fall = {_n(r_fall)}, C = {_n(c_f)})"),
        _opamp_subckt(clamp=True),
        f".model dsaw d(is={_n(_DSAW_IS)} n={_n(_DSAW_N)})",
        "XU2 pc 0 sq opamp",
        f"R1 saw pc {_n(r1)}",
        f"Rfb sq pc {_n(rfb_ohms)}",
        "XU1 0 ni saw opamp",
        "Dfall sq a1 dsaw",
        f"Rfall a1 ni {_n(r_fall)}",
        f"Rrise ni b1 {_n(r_rise)}",
        "Drise b1 sq dsaw",
        f"C1 ni saw {_n(c_f)} IC={_n(-v0)}",
        f".ic V(a1)={_n(_saw_current(r_fall) * r_fall)} V(b1)=0 V(saw)={_n(v0)} V(sq)={_n(OPAMP_RAIL_V)} V(ni)=0",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(sawtooth_wave_oscillator)


if __name__ == "__main__":
    main()
