# 🧮 Single-clock DSP — fixed-point adaptive FIR equalization

Use the [Single fixture](../../../tests/fixtures/single/README.md) and
[TDS](../../../tests/fixtures/single/spec/tds.md). Execute the [manual lifecycle](lifecycle.md)
with `PROFILE=single`, `SCOPE=reg_iface` or `all`. The configured IP identity is
`demo/1.0.0`; keep it in a different private library from Multi, which uses the
same identity. This project uses Python, C and GNU Octave to model a real
sample constant-modulus adaptive equalizer; no known transmitted symbols are
used inside the algorithm.

## Mathematical contract

The FIR operates on a delay line and a tap vector. For accepted sample n,
compute the output with the **old** coefficients before calculating the
adaptation gradient. The ideal real-valued criterion is `y*(R-y*y)`; the TDS
defines the exact integer shifts, ties-to-even rounding and saturation for
every step. The power estimator gates adaptation, the gradient IIR filters
updates and the coefficient bank is committed for the next accepted sample.

```mermaid
flowchart LR
    X[Sample] --> D[Delay line]
    D --> F[FIR MAC and quantize]
    F --> Y[Output]
    F --> G[CMA error and gradient]
    D --> G
    X --> P[Power estimator]
    P --> G
    G --> I[Gradient IIR]
    I --> U[Coefficient update]
    U --> F
```

Read TDS-001 and TDS-002. Derive a simple impulse case: with one unity tap
encoded as `2^16`, other taps zero and input code 16384, the output code is
16384 before adaptation. Check negative ties, saturation and disabled
adaptation independently. Floating-point convergence alone cannot establish
bit-exact correctness. Known symbols may be test oracles for error statistics,
not an input to blind adaptation.

## Modeling and RTL allocation

Run lifecycle sections 1–4 and inspect all three real language runners.
Read the model hierarchy and cross-language scenarios. Ensure sample ordering,
rounding at each operation and state update are the same across languages.
Read the Testplan for requirements that are algorithmic versus those allocated
to the hardware interface. Model parameters are logical algorithm controls;
CSR programming and RTL parameter overrides are separate namespaces.

Then run sections 5–7. Inspect the authored folded core and its arithmetic
modules. One accepted sample can consume many cycles while arithmetic is
shared; backpressure and input-ready behavior are thus part of the RTL
contract rather than the numerical model. Follow the [scenario authoring lab](../../dv/rtl/functional/scenario_tutorial.md)
for the actual sample binding, scoreboard and control sequence. It uses
ready/valid transfers, unsigned raw payload codes and predictions computed
from the independent model. Exercise stalls, reset and coefficient snapshots;
check that one accepted input causes one ordered output and that the observed
results agree numerically. A fixed-latency assumption must not substitute for
observed valid/ready transfers.

## Verification and release

Finish sections 8–10. The optional authored property sources in
`dv/rtl/formal/vip` and `tb` are useful for additional property objectives;
required CSR proofs remain separate. Use measured coverage and Trace for
all authored scenarios and report any untested parameter configurations.
Document the throughput/latency trade-off of folded arithmetic without
claiming a synthesized area or maximum clock frequency at L2. For independent
clocks and more complex sample transfer see [Multi-clock DSP](multi_clock_dsp.md).
