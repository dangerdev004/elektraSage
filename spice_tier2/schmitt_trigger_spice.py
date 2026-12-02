"""
schmitt_trigger_spice.py  -  SPICE / ngspice netlist for: Schmitt Trigger (Op-Amp)  (Tier 2, item 20)

Run:  python schmitt_trigger_spice.py                (asks for the values, Enter = default)
      python schmitt_trigger_spice.py <values...>    (values in the order of the function arguments)
Save: python schmitt_trigger_spice.py <values...> > schmitt_trigger.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_n, _opamp_subckt, _pick, _pos, _title, _triangle_between, OPAMP_RAIL_V, run_cli)


def schmitt_trigger(utp_v: float = 6.0, ltp_v: float = 4.0, rf_ohms: float = 100000.0,
                    vcc: float = 10.0, sweep_hz: float = 40.0, sweep_top_v: float = 10.0,
                    noise_peak_v: float = 0.4, noise_hz: float = 1000.0,
                    analysis: str = "tran") -> str:
    """
    Inverting Schmitt trigger. The input drives the (-) input; the (+) input sits on a node fed
    by Rf from the output, R2 from Vcc and R3 to ground. With the output at +/-Vsat (15 V):
        UTP = ( Vsat/Rf + Vcc/R2) / (1/Rf + 1/R2 + 1/R3)     (output high)
        LTP = (-Vsat/Rf + Vcc/R2) / (1/Rf + 1/R2 + 1/R3)     (output low)
    Solved for R2 and R3 (Rf is your choice):
        R2 = Vcc (UTP - LTP) Rf / ((UTP + LTP) Vsat)
        1/R3 = (2 Vsat / Rf) / (UTP - LTP) - 1/Rf - 1/R2
    The input is a slow triangle between 0 V and sweep_top_v with a small noise signal added, to
    show that the noise does not toggle the output as long as it is smaller than the band
    UTP - LTP.
    """
    vsat = OPAMP_RAIL_V
    if not 0 < ltp_v < utp_v:
        raise ValueError("need 0 < ltp_v < utp_v")
    _pos(rf_ohms=rf_ohms, vcc=vcc, sweep_hz=sweep_hz, sweep_top_v=sweep_top_v, noise_hz=noise_hz)
    if noise_peak_v < 0:
        raise ValueError("noise_peak_v must be >= 0")
    r2 = vcc * (utp_v - ltp_v) * rf_ohms / ((utp_v + ltp_v) * vsat)
    inv_r3 = (2 * vsat / rf_ohms) / (utp_v - ltp_v) - 1 / rf_ohms - 1 / r2
    if inv_r3 <= 0:
        raise ValueError("no positive R3 gives these thresholds with this Rf and Vcc: "
                         "try another Rf or a narrower / shifted band")
    r3 = 1 / inv_r3
    if utp_v >= sweep_top_v or noise_peak_v * 2 >= utp_v - ltp_v:
        warnings.warn("schmitt_trigger: the sweep must pass both trip points, and noise below the band "
                      "(2 x noise_peak_v < UTP - LTP) is needed for the noise to be ignored.", stacklevel=2)
    t = 1.0 / sweep_hz
    sim = _pick(analysis, {"tran": f".tran {_n(min(t / 1000, 1.0 / noise_hz / 100))} {_n(2 * t)}"},
                "schmitt_trigger")
    lines = [
        _title(f"Inverting Schmitt trigger, UTP = {_n(utp_v)} V, LTP = {_n(ltp_v)} V "
               f"(Rf = {_n(rf_ohms)}, R2 = {_n(r2)}, R3 = {_n(r3)}, Vcc = {_n(vcc)} V)"),
        _opamp_subckt(clamp=True),
        f"Vcc vcc 0 {_n(vcc)}",
        f"Vsw sw 0 {_triangle_between(0.0, sweep_top_v, sweep_hz)}",
    ]
    if noise_peak_v > 0:
        lines.append(f"Vnz in sw SIN(0 {_n(noise_peak_v)} {_n(noise_hz)})")
    else:
        lines.append("Rin in sw 1m")
    lines += [
        f"Rf out p {_n(rf_ohms)}",
        f"R2 vcc p {_n(r2)}",
        f"R3 p 0 {_n(r3)}",
        "XU1 p in out opamp",
        sim,
        ".end",
    ]
    return "\n".join(lines) + "\n"


def main():
    run_cli(schmitt_trigger)


if __name__ == "__main__":
    main()
