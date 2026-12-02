"""
class_b_pushpull_spice.py  -  SPICE / ngspice netlist for: Class-B Push-Pull Amplifier  (Tier 2, item 18)

Run:  python class_b_pushpull_spice.py                (asks for the values, Enter = default)
      python class_b_pushpull_spice.py <values...>    (values in the order of the function arguments)
Save: python class_b_pushpull_spice.py <values...> > class_b_pushpull.cir
Needs spice_common.py in the same folder.
"""
import math
import warnings
from spice_common import (_n, _pick, _pos, _sine, _title, _tran, run_cli)


def class_b_pushpull(vcc: float = 12.0, rl_ohms: float = 100.0, vin_peak: float = 5.0, freq_hz: float = 1000.0,
                     class_ab: bool = False, bias_current_a: float = 2e-3, analysis: str = "tran") -> str:
    """
    Complementary push-pull output stage: an NPN and a PNP emitter follower share the input and the load,
    each conducting on one half of the cycle (supplies +Vcc and -Vcc, load RL).
    With the bases tied together (class B) neither transistor conducts while |Vin| < about 0.65 V, so the
    output has a flat spot around zero: CROSSOVER DISTORTION. With class_ab = True two diodes between the
    bases (fed by a bias_current_a chain from the supplies, input coupled through a capacitor) hold both
    transistors just on and remove most of it.
    Textbook numbers for a sine of peak Vp: load power Vp^2 / (2 RL), supply power 2 Vcc Vp / (pi RL),
    efficiency pi Vp / (4 Vcc) (78.5 % at Vp = Vcc, ideal). They are quoted in the title.
    Output: out (the load node); the input is in.
    """
    _pos(vcc=vcc, rl_ohms=rl_ohms, vin_peak=vin_peak, freq_hz=freq_hz, bias_current_a=bias_current_a)
    if vin_peak > vcc - 1.0:
        warnings.warn("class_b_pushpull: input peak is within about 1 V of the supply: the output will clip.",
                      stacklevel=2)
    ip = vin_peak / rl_ohms
    if ip > 0.5:
        warnings.warn(f"class_b_pushpull: peak load current {ip:.3g} A is large for the generic transistor model.",
                      stacklevel=2)
    p_load = vin_peak ** 2 / (2 * rl_ohms)
    p_sup = 2 * vcc * vin_peak / (math.pi * rl_ohms)
    eff = p_load / p_sup
    kind = "class-AB" if class_ab else "class-B"
    lines = [
        _title(f"{kind} complementary push-pull stage, +/-{_n(vcc)} V, RL = {_n(rl_ohms)}, input {_n(vin_peak)} V peak: "
               f"ideal P_load = {p_load:.3g} W, efficiency {eff * 100:.1f} %"),
        ".model qn npn(is=1e-14 bf=100)",
        ".model qp pnp(is=1e-14 bf=100)",
        f"Vcc vcc 0 {_n(vcc)}",
        f"Vee vee 0 -{_n(vcc)}",
        f"Vin in 0 {_sine(vin_peak, freq_hz)}",
    ]
    if class_ab:
        rb = (vcc - 0.65) / bias_current_a
        lines += [
            ".model dbias d(is=1e-14 n=1)",
            f"Cin in bm {_n(1.0 / (2 * math.pi * freq_hz * 2.0))}",
            f"Rb1 vcc bu {_n(rb)}",
            "D1 bu bm dbias",
            "D2 bm bd dbias",
            f"Rb2 bd vee {_n(rb)}",
            "Q1 vcc bu out qn",
            "Q2 vee bd out qp",
        ]
    else:
        lines += ["Q1 vcc in out qn", "Q2 vee in out qp"]
    lines += [f"RL out 0 {_n(rl_ohms)}"]
    t = 1.0 / freq_hz
    sim = _pick(analysis, {"tran": _tran(t, 4, 400), "dc": f".dc Vin -{_n(vcc)} {_n(vcc)} {_n(vcc / 200)}"},
                "class_b_pushpull")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(class_b_pushpull)


if __name__ == "__main__":
    main()
