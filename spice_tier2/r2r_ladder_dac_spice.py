"""
r2r_ladder_dac_spice.py  -  SPICE / ngspice netlist for: R-2R Ladder DAC  (Tier 2, item 36)

Run:  python r2r_ladder_dac_spice.py                (asks for the values, Enter = default)
      python r2r_ladder_dac_spice.py <values...>    (values in the order of the function arguments)
Save: python r2r_ladder_dac_spice.py <values...> > r2r_ladder_dac.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_bit_pulse, _check_bits, _n, _opamp_subckt, _pick, _pos, _title, OPAMP_RAIL_V, run_cli)


def r2r_ladder_dac(bits: int = 4, vref: float = 5.0, r_ohms: float = 10000.0, step_volts: float = None,
                   rf_ohms: float = None, code: int = None, step_time_s: float = 1e-3,
                   analysis: str = "tran") -> str:
    """
    Voltage-mode R-2R ladder DAC with an inverting op-amp summer. Vref drives the first ladder node;
    each node has a 2R leg to a switch that connects it to ground (bit 0) or to the op-amp's virtual
    ground (bit 1); the last node has an extra 2R to ground. Node k carries Vref / 2^k, so
        Vout = -(Rf Vref / (R 2^N)) * code,   step = Vref Rf / (R 2^N)
    Give EITHER step_volts (Rf = step R 2^N / Vref) OR rf_ohms. With neither Rf = R.
    code = None: the code counts 0 ... 2^N-1, one code per step_time_s (a staircase on out);
    code = n: the switches are fixed at that code. Switches have 20 ohm on-resistance (as in the
    Falstad export), which causes a small error. Outputs: out; bit sources b0 (MSB) ... .
    """
    n = _check_bits(bits)
    _pos(vref=vref, r_ohms=r_ohms, step_time_s=step_time_s)
    if step_volts is not None and rf_ohms is not None:
        raise ValueError("give either step_volts OR rf_ohms, not both")
    levels = 2 ** n
    if step_volts is not None:
        _pos(step_volts=step_volts)
        rf = step_volts * r_ohms * levels / vref
    else:
        rf = r_ohms if rf_ohms is None else rf_ohms
        _pos(rf_ohms=rf)
    step = vref * rf / (r_ohms * levels)
    if step * (levels - 1) > OPAMP_RAIL_V:
        warnings.warn(f"r2r_ladder_dac: full scale -{step * (levels - 1):.4g} V is beyond the op-amp's "
                      f"+/-15 V: the top codes will clip.", stacklevel=2)
    if code is not None and not (int(code) == code and 0 <= code < levels):
        raise ValueError(f"code must be a whole number from 0 to {levels - 1}")
    lines = [
        _title(f"{n}-bit R-2R ladder DAC, Vref = {_n(vref)} V, R = {_n(r_ohms)}, Rf = {_n(rf)}, "
               f"step = {_n(step)} V per code"),
        _opamp_subckt(),
        ".model swm sw(vt=0.5 vh=0.1 ron=20 roff=1e12)",
        f"Vref ref 0 {_n(vref)}",
    ]
    for k in range(n):                                   # k = 0 is the MSB
        j = n - 1 - k                                    # bit weight index
        node = f"n{k}"
        src = f"n{k - 1}" if k else "ref"
        if k:
            lines.append(f"Rs{k} {src} {node} {_n(r_ohms)}")
        else:
            lines.append(f"Vtap {node} ref 0")           # node 0 is the reference itself
        lines.append(f"R2_{k} {node} l{k} {_n(2 * r_ohms)}")
        if code is None:
            lines.append(f"Vb{k} b{k} 0 {_bit_pulse(j, step_time_s, 1.0)}")
        else:
            lines.append(f"Vb{k} b{k} 0 {(int(code) >> j) & 1}")
        lines.append(f"Bn{k} bn{k} 0 V=1-V(b{k})")
        lines.append(f"S1_{k} l{k} inn b{k} 0 swm")
        lines.append(f"S0_{k} l{k} 0 bn{k} 0 swm")
    lines += [
        f"Rterm n{n - 1} 0 {_n(2 * r_ohms)}",
        "XU1 0 inn out opamp",
        f"Rf out inn {_n(rf)}",
    ]
    total = levels * step_time_s
    sim = _pick(analysis, {"tran": f".tran {_n(step_time_s / 50)} {_n(total)}", "op": ".op"}, "r2r_ladder_dac")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(r2r_ladder_dac)


if __name__ == "__main__":
    main()
