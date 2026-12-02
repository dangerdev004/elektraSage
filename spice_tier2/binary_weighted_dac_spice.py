"""
binary_weighted_dac_spice.py  -  SPICE / ngspice netlist for: Binary-Weighted DAC  (Tier 2, item 37)

Run:  python binary_weighted_dac_spice.py                (asks for the values, Enter = default)
      python binary_weighted_dac_spice.py <values...>    (values in the order of the function arguments)
Save: python binary_weighted_dac_spice.py <values...> > binary_weighted_dac.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_bit_pulse, _check_bits, _n, _opamp_subckt, _pick, _pos, _title, OPAMP_RAIL_V, run_cli)


def binary_weighted_dac(bits: int = 4, r_msb_ohms: float = 10000.0, step_volts: float = None,
                        rf_ohms: float = None, code: int = None, vlogic: float = 5.0,
                        step_time_s: float = 1e-3, analysis: str = "tran") -> str:
    """
    Binary-weighted-resistor DAC with an inverting op-amp summer. Input k drives the virtual ground
    through R_k = R_msb 2^k (k = 0 is the MSB), so
        Vout = -(Rf Vlogic / (R_msb 2^(N-1))) * code,   step = Rf Vlogic / (R_msb 2^(N-1))
    Give EITHER step_volts (Rf = step R_msb 2^(N-1) / Vlogic) OR rf_ohms. With neither: 0.5 V per code.
    code = None counts 0 ... 2^N-1, one code per step_time_s (staircase); code = n holds one code.
    Outputs: out; bit sources b0 (MSB) ...
    """
    n = _check_bits(bits)
    _pos(r_msb_ohms=r_msb_ohms, vlogic=vlogic, step_time_s=step_time_s)
    if step_volts is not None and rf_ohms is not None:
        raise ValueError("give either step_volts OR rf_ohms, not both")
    levels = 2 ** n
    scale = r_msb_ohms * 2 ** (n - 1) / vlogic
    if rf_ohms is not None:
        _pos(rf_ohms=rf_ohms)
        rf = rf_ohms
    else:
        sv = 0.5 if step_volts is None else step_volts
        _pos(step_volts=sv)
        rf = sv * scale
    step = rf / scale
    if step * (levels - 1) > OPAMP_RAIL_V:
        warnings.warn(f"binary_weighted_dac: full scale -{step * (levels - 1):.4g} V is beyond +/-15 V: "
                      f"the top codes will clip.", stacklevel=2)
    if n >= 7:
        warnings.warn(f"binary_weighted_dac: {n} bits needs a {2 ** (n - 1)}:1 spread of resistor values: "
                      f"an R-2R ladder is far easier to build accurately.", stacklevel=2)
    if code is not None and not (int(code) == code and 0 <= code < levels):
        raise ValueError(f"code must be a whole number from 0 to {levels - 1}")
    lines = [
        _title(f"{n}-bit binary-weighted DAC, R_msb = {_n(r_msb_ohms)}, Rf = {_n(rf)}, "
               f"step = {_n(step)} V per code"),
        _opamp_subckt(),
    ]
    for k in range(n):
        j = n - 1 - k
        if code is None:
            lines.append(f"Vb{k} b{k} 0 {_bit_pulse(j, step_time_s, vlogic)}")
        else:
            lines.append(f"Vb{k} b{k} 0 {_n(vlogic * ((int(code) >> j) & 1))}")
        lines.append(f"R{k} b{k} inn {_n(r_msb_ohms * 2 ** k)}")
    lines += ["XU1 0 inn out opamp", f"Rf out inn {_n(rf)}"]
    sim = _pick(analysis, {"tran": f".tran {_n(step_time_s / 50)} {_n(levels * step_time_s)}", "op": ".op"},
                "binary_weighted_dac")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(binary_weighted_dac)


if __name__ == "__main__":
    main()
