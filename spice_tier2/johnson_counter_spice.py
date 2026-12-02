"""
johnson_counter_spice.py  -  SPICE / ngspice netlist for: Johnson Counter  (Tier 2, item 39)

Run:  python johnson_counter_spice.py                (asks for the values, Enter = default)
      python johnson_counter_spice.py <values...>    (values in the order of the function arguments)
Save: python johnson_counter_spice.py <values...> > johnson_counter.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_check_bits, _clock, _dff_models, _n, _pick, _pos, _title, run_cli)


def johnson_counter(stages: int = 4, clk_hz: float = 1000.0, vdd: float = 5.0, analysis: str = "tran") -> str:
    """
    Johnson (twisted-ring) counter: N D flip-flops on one clock, Q of each stage feeds D of the next and
    the INVERTED output of the last stage feeds D of the first. It cycles through 2N states
    (N = 4: 0000 1000 1100 1110 1111 0111 0011 0001), so each output is a 50 % square wave at
    clk / (2N), shifted by one clock period from its neighbour. All flip-flops start at 0.
    Outputs: q0 ... q<N-1> (q0 is the stage fed by the inverted last output).
    """
    n = _check_bits(stages, 2, 16)
    _pos(clk_hz=clk_hz, vdd=vdd)
    t = 1.0 / clk_hz
    lines = [
        _title(f"{n}-stage Johnson counter, clock {_n(clk_hz)} Hz, modulus {2 * n}, Vdd = {_n(vdd)} V"),
        _dff_models(vdd),
        f"Vclk clk 0 {_clock(vdd, clk_hz, t)}",
    ]
    for k in range(n):
        d = f"qb{n - 1}" if k == 0 else f"q{k - 1}"
        lines.append(f"X{k} clk {d} q{k} qb{k} dff")
    lines.append(".ic " + " ".join(f"V(x{k}.s)=0 V(x{k}.m)=0" for k in range(n)))
    sim = _pick(analysis, {"tran": f".tran {_n(t / 400)} {_n((2 * n + 2.5) * t)} uic"}, "johnson_counter")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(johnson_counter)


if __name__ == "__main__":
    main()
