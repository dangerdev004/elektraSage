"""
full_wave_rectifier_spice.py  -  SPICE / ngspice netlist for: Full-Wave Rectifier + Filter  (Tier 2, item 22)

Run:  python full_wave_rectifier_spice.py                (asks for the values, Enter = default)
      python full_wave_rectifier_spice.py <values...>    (values in the order of the function arguments)
Save: python full_wave_rectifier_spice.py <values...> > full_wave_rectifier.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_n, _pick, _pos, _sine, _title, run_cli)


def full_wave_rectifier(vac_peak: float = 12.0, freq_hz: float = 50.0, rload_ohms: float = 100.0,
                        ripple_v: float = 1.0, diode_drop_v: float = 1.0, source_ohms: float = 1.0,
                        analysis: str = "tran") -> str:
    """
    Full-wave bridge rectifier with a reservoir capacitor.
        Vpeak (DC) = vac_peak - 2 Vd                     (two diodes conduct at a time)
        ripple (peak-to-peak) ~ Vpeak / (2 f R C)        (the capacitor discharges for about half of 1/(2f))
    so, for a wanted ripple,  C = (vac_peak - 2 Vd) / (2 f RL ripple_v).
    This is slightly pessimistic: the real ripple comes out a little below the wanted one because the
    capacitor only discharges until the next diode pair conducts. The real diode drop at the
    charging peaks is 1 V or a little more (diode plus winding resistance), hence the default of 1 V. source_ohms is the transformer winding
    resistance (it limits the charging peaks). The diode is a 1N4001-like model.
    Output: out (DC with ripple); ac1 and ac2 are the AC terminals of the bridge.
    """
    _pos(vac_peak=vac_peak, freq_hz=freq_hz, rload_ohms=rload_ohms, ripple_v=ripple_v, source_ohms=source_ohms)
    if diode_drop_v < 0 or vac_peak <= 2 * diode_drop_v + ripple_v:
        raise ValueError("vac_peak is too small: it must exceed 2 x diode drop + ripple")
    vpk = vac_peak - 2 * diode_drop_v
    c = vpk / (2 * freq_hz * rload_ohms * ripple_v)
    ipk_est = vpk / rload_ohms
    t = 1.0 / freq_hz
    sim = _pick(analysis, {"tran": f".tran {_n(t / 400)} {_n(12 * t)}"}, "full_wave_rectifier")
    return "\n".join([
        _title(f"Full-wave bridge rectifier + filter: {_n(vac_peak)} V peak at {_n(freq_hz)} Hz, RL = {_n(rload_ohms)}, "
               f"C = {_n(c)} F for {_n(ripple_v)} V ripple (DC about {vpk - ripple_v / 2:.3g} V, "
               f"load current {vpk / rload_ohms:.3g} A)"),
        ".model d1n4001 d(is=14.11n n=1.984 rs=33.89m bv=50 ibv=10u)",
        f"Vs vs ac2 {_sine(vac_peak, freq_hz)}",
        f"Rs vs ac1 {_n(source_ohms)}",
        "D1 ac1 out d1n4001",
        "D2 ac2 out d1n4001",
        "D3 0 ac1 d1n4001",
        "D4 0 ac2 d1n4001",
        f"C1 out 0 {_n(c)}",
        f"RL out 0 {_n(rload_ohms)}",
        "Rfloat ac2 0 1e9",
        sim,
        ".end",
    ]) + "\n"


def main():
    run_cli(full_wave_rectifier)


if __name__ == "__main__":
    main()
