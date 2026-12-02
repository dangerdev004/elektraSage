"""
up_down_counter_spice.py  -  SPICE / ngspice netlist for: Synchronous Up/Down Counter  (Tier 2, item 38)

Run:  python up_down_counter_spice.py                (asks for the values, Enter = default)
      python up_down_counter_spice.py <values...>    (values in the order of the function arguments)
Save: python up_down_counter_spice.py <values...> > up_down_counter.cir
Needs spice_common.py in the same folder.
"""
from spice_common import (_check_bits, _clock, _dff_models, _n, _pick, _pos, _title, run_cli)


def up_down_counter(bits: int = 4, clk_hz: float = 1000.0, up_clocks: int = 10, down_clocks: int = 10,
                    vdd: float = 5.0, analysis: str = "tran") -> str:
    """
    Synchronous up/down binary counter: N edge-triggered flip-flops on one clock, each built as a
    toggle flip-flop (D = Q xor T). Flip-flop k toggles when
        T_k = Up . Q0 . Q1 ... Q(k-1)  +  Down . Q0' . Q1' ... Q(k-1)'      (T_0 = 1)
    Up = 1 for the first up_clocks clock pulses, then Down for down_clocks pulses (the direction input
    is the node `up`). Starting from 0 it counts 0, 1, ... up_clocks and then back down; the count
    wraps modulo 2^N. Outputs: q0 (LSB) ... q<N-1>, and `up`.
    """
    n = _check_bits(bits, 1, 8)
    if int(up_clocks) != up_clocks or int(down_clocks) != down_clocks or up_clocks < 0 or down_clocks < 0:
        raise ValueError("up_clocks and down_clocks must be whole numbers >= 0")
    _pos(clk_hz=clk_hz, vdd=vdd)
    t = 1.0 / clk_hz
    t_switch = t * (up_clocks + 0.5)          # in the low phase before the next rising edge
    tr = t / 200
    up_wave = (f"PWL(0 {_n(vdd)} {_n(t_switch)} {_n(vdd)} {_n(t_switch + tr)} 0)"
               if down_clocks else f"{_n(vdd)}")
    lines = [
        _title(f"{n}-bit synchronous up/down counter, clock {_n(clk_hz)} Hz, up {int(up_clocks)} then down "
               f"{int(down_clocks)}, Vdd = {_n(vdd)} V"),
        _dff_models(vdd),
        f"Vclk clk 0 {_clock(vdd, clk_hz, t)}",
        f"Vup up 0 {up_wave}",
    ]
    h = f"{_n(vdd / 2)}"
    for k in range(n):
        if k == 0:
            tk = "1"
        else:
            up_prod = "*".join(f"u(V(q{i})-{h})" for i in range(k))
            dn_prod = "*".join(f"(1-u(V(q{i})-{h}))" for i in range(k))
            tk = f"(u(V(up)-{h})*{up_prod}+(1-u(V(up)-{h}))*{dn_prod})"
        lines.append(f"Bd{k} d{k} 0 V={_n(vdd)}*abs({tk}-u(V(q{k})-{h}))")
        lines.append(f"X{k} clk d{k} q{k} qb{k} dff")
    lines.append(".ic " + " ".join(f"V(x{k}.s)=0 V(x{k}.m)=0" for k in range(n)))
    total = (1.5 + up_clocks + down_clocks + 1) * t
    sim = _pick(analysis, {"tran": f".tran {_n(t / 400)} {_n(total)} uic"}, "up_down_counter")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(up_down_counter)


if __name__ == "__main__":
    main()
