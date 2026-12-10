# 🧮 Reference modeling and independent model verification

## Design the oracle before the implementation

A reference model captures functional state and numerical behavior without
copying the RTL implementation. Decide what constitutes an accepted input,
what state is retained, when updates are visible and what constitutes an
error. Keep logical controls, bus register encodings and RTL parameters
separate. A model may use discrete sample/cycle counts when those are part of
the contract; it does not inherit the simulator schedule or bus latency.

For arithmetic, specify signedness, scale, intermediate width, rounding,
saturation or wrap explicitly. A fixed-point value with F fractional bits
represents integer code x divided by 2^F. Quantize at the boundaries specified
by the TDS, not only at the final output. Signed right shifts and overflow in
C must be implemented deliberately; Python has unbounded integers and Octave
usually uses double precision, so numerical agreement must be checked with
actual integer codes and independent vectors. For a state machine, specify
initial state, reset, transitions, priority and observable outputs.

## Lab A: independent digital oracle

Use [GPIO](../../e2e/ip/gpio.md) and complete sections 1–3 of the manual
lifecycle. The authored interrupt function combines rising, falling, high and
low terms on four-bit accepted pin values. For previous p, current c and
four enable masks, derive the result independently:

```text
rise = (~p & c) & rising_enable
fall = (p & ~c) & falling_enable
level = (c & high_enable) | (~c & low_enable)
irq = (rise | fall | level) & 0xF
```

For p=0, c=5, high=5, low=10, edge enables zero, the result is 15. Check
this directly against the authored `interrupt_levels` case. Do not compute
expected outputs by invoking the function under test. Exercise width masking,
reset, short excursions, persistent transitions and isolation of per-pin state.

## Lab B: fixed-point DSP and cross-language agreement

Use the [Single DSP](../../e2e/ip/single_clock_dsp.md) or
[Multi DSP](../../e2e/ip/multi_clock_dsp.md) in a separate lab. Their TDS defines
integer rounding and state update at each accepted sample. For Multi,
interpolation between signed I/Q codes (-100,200) and (100,-200) at the Q20
midpoint yields (0,0). Derive this using rational arithmetic; test negative
halfway cases, extremes and saturation. A model's own interpolation routine
is not an independent oracle for itself. Inspect the authored known vectors
and cross-language cases, and compare the actual Python, C and Octave results.

For adaptive filtering or timing recovery, distinguish a known-answer test
from a convergence measurement: the latter depends on stimulus, initial
state, transient window and measurement definition. Keep deterministic seeds
and record the workload. Do not feed the transmitted truth symbols to a blind
algorithm; those belong only to the independent test oracle.

After executing section 3, inspect the real results and HTML explorer:

```bash
fx mtest --summary --isolated
fx mtest --show --json --isolated
fx mtest --report --isolated
```

The native pytest, C compiler/executable and GNU Octave produce observations.
MATLAB is optional and is not the standard regression interpreter. A missing
runner does not become PASS. `--validate` accepts authored sources; it does
not execute them. The report explains recorded cases and plots, not a new
verification execution.

## Review and debug

In a fresh lab introduce an incorrect expected value in one test; revalidate
and rerun. Identify the failed native case, the Trace state, and why the old
qualification cannot apply. Restore the authored expectation and run again.
An RTL scoreboard may reuse the accepted independent model, but must also
verify protocol, order, timing and actual transfers at the DUT boundary.

See [Model reference](../../design/model/readme.md), [MTest](../../dv/model/readme.md),
[plotting guidelines](../../dv/model/plotting_guidelines.md) and
[results explorer](../../dv/model/results_explorer.md).
