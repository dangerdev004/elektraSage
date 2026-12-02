"""
flash_adc_spice.py  -  SPICE / ngspice netlist for: Flash ADC  (Tier 3, item 45)

Run:  python flash_adc_spice.py                (asks for the values, Enter = default)
      python flash_adc_spice.py <values...>    (values in the order of the function arguments)
Save: python flash_adc_spice.py <values...> > flash_adc.cir
Needs spice_common.py in the same folder.
"""
import warnings
from spice_common import (_n, _pick, _pos, _title, run_cli)


def flash_adc(bits: int = 3, vref: float = 5.0, r_ohms: float = 1000.0, vin_v: float = None,
              ramp_time_s: float = 1e-3, vdd: float = 5.0, analysis: str = "tran") -> str:
    """
    N-bit flash (parallel) ADC. A ladder of 2^N equal resistors from Vref to ground makes the 2^N - 1
    thresholds k * LSB (k = 1 ... 2^N - 1), LSB = Vref / 2^N. One comparator per threshold gives a
    thermometer code t1 ... t<2^N-1> (t_k is high while Vin >= k LSB), and the encoder turns the number of
    high comparators into the binary output:
        code = floor(Vin / LSB)  (0 ... 2^N - 1)
    Comparators and encoder are behavioural voltage sources (high = vdd, low = 0 V), so no XSPICE or
    digital library is needed. A real flash ADC needs 2^N - 1 comparators, which is why N is limited to 8.
    vin_v = None: Vin is a ramp from 0 to Vref over ramp_time_s (all codes appear in order);
    vin_v = x: Vin is held at x volts (use analysis "op" for the single result).
    Outputs: b0 (LSB) ... b<N-1> (MSB), thermometer nodes t1 ..., input node in, node cnt (code as volts),
    and rec (the code converted back to volts, code * LSB, a staircase under the ramp).
    """
    if int(bits) != bits or not 1 <= bits <= 8:
        raise ValueError("bits must be a whole number from 1 to 8")
    n = int(bits)
    _pos(vref=vref, r_ohms=r_ohms, ramp_time_s=ramp_time_s, vdd=vdd)
    if vin_v is not None and not 0 <= vin_v <= vref:
        raise ValueError("vin_v must be between 0 and vref")
    levels = 2 ** n
    lsb = vref / levels
    if n >= 6:
        warnings.warn(f"flash_adc: {n} bits needs {levels - 1} comparators: this is why flash converters are "
                      f"limited to about 8 bits in practice.", stacklevel=2)
    lines = [
        _title(f"{n}-bit flash ADC, Vref = {_n(vref)} V, LSB = {_n(lsb)} V, {levels - 1} comparators"),
        f"Vref ref 0 {_n(vref)}",
    ]
    if vin_v is None:
        lines.append(f"Vin in 0 PWL(0 0 {_n(ramp_time_s)} {_n(vref * (1 - 1e-6))})")
    else:
        lines.append(f"Vin in 0 {_n(vin_v)}")
    # resistor ladder: R1 is the bottom one (ground to tap 1) ... R<levels> is the top one (tap <levels-1> to Vref)
    for k in range(1, levels + 1):
        lo = "0" if k == 1 else f"tap{k - 1}"
        hi = "ref" if k == levels else f"tap{k}"
        lines.append(f"R{k} {lo} {hi} {_n(r_ohms)}")
    for k in range(1, levels):
        lines.append(f"Bt{k} t{k} 0 V={_n(vdd)}*u(V(in)-V(tap{k}))")
    lines.append("Bcnt cnt 0 V=" + "+".join(f"u(V(in)-V(tap{k}))" for k in range(1, levels)) if levels > 1 else "Bcnt cnt 0 V=0")
    for j in range(n):
        lines.append(f"Bb{j} b{j} 0 V={_n(vdd)}*(floor(V(cnt)/{2 ** j}+0.001)-2*floor(V(cnt)/{2 ** (j + 1)}+0.001))")
    lines.append(f"Brec rec 0 V=V(cnt)*{_n(lsb)}")
    sim = _pick(analysis, {"tran": f".tran {_n(ramp_time_s / (50 * levels))} {_n(ramp_time_s)}", "op": ".op"}, "flash_adc")
    lines += [sim, ".end"]
    return "\n".join(lines) + "\n"


def main():
    run_cli(flash_adc)


if __name__ == "__main__":
    main()
