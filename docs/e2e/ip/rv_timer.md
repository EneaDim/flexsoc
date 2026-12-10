# ⏱️ RV Timer — count, compare and interrupt

Use the [Timer fixture](../../../tests/fixtures/rv_timer/README.md) and
[technical specification](../../../tests/fixtures/rv_timer/spec/tds.md).
Execute the [manual lifecycle](lifecycle.md) with `PROFILE=rv_timer` and
`SCOPE=tlul` (or `all` for release qualification). The design is a single-hart,
single-channel, 32-bit memory-mapped timer, not a complete processor clock or
an assurance of wall-clock accuracy.

## Architecture and arithmetic contract

```mermaid
flowchart LR
    C[Clock] --> P[Prescale counter]
    R[CTRL and CFG0] --> P
    P --> T[Tick enable]
    R --> A[Step adder]
    T --> A
    A --> V[32-bit TIMER_V0]
    V --> A
    V --> Q[Unsigned compare]
    R2[COMPARE_V0] --> Q
    Q --> I[Generated interrupt logic]
```

With software activation asserted (capture inactive) and a stable prescale terminal value `p`, a tick
occurs every `p+1` sampled cycles after the initialized prescale state. On a
tick the count advances by the zero-extended eight-bit step modulo `2^32`.
For example, `p=3`, step 2 and initial count `0xFFFFFFFE` produces zero on the
first tick and 2 on the next. Compare is `>=`, not equality only. At a 10 ns
clock the nominal tick period is 40 ns in this example. This is derived
engineering intent, not measured physical frequency. A software write or
configuration change near a tick requires the actual clocked RTL/CSR ordering;
do not invent a precedence not in the TDS. The GPIO capture mode is a
separate TDS-007 contract: a synchronous one-cycle pulse on the uniquely
selected input toggles capture-active, using the prior state for counting
at that edge. Both selectors clear or both set disable capture. It is not
an asynchronous edge detector.

## Functional design and tests

Follow TDS-001/002/004 and their requirement IDs through the Testplan. Read
`RvTimerModel` in `design/model/rv_timer_model.py` and the authored model tests.
Keep step/prescale settings separate from their register encoding. Construct
known-answer sequences for disabled counting, prescale zero, step zero,
wraparound, equality and greater-than comparison. Use hand-computed results
in addition to model-driven predictions. Run lifecycle sections 1–4 and
inspect which obligations require L2 rather than assuming all behavior can be
qualified by the model.

## RTL and verification

Run lifecycle sections 5–7. Locate the prescale and tick update in
`rv_timer_core.sv`, the software-visible count and compare registers in
`rv_timer.hjson`, and interrupt state/enable/test fields. Verify reset and
inactive counter behavior. Check sampled count updates rather than measuring
host software delay. Read scenarios `counting`, `timer`, `capture`,
`interrupt_test`, `reconfig` and `corners`; identify which observe actual CSR
or interrupt behavior and which conditions their independent oracle covers.
In a waveform align clock/reset, register transactions and interrupt output;
explain the difference between tick latency and interrupt-visible latency.

Use structural reports to confirm the intended single-domain topology;
CLEAN does not remove review obligations. Coverage must come from the native
instrumented runs, not from an arithmetic truth table. Formal CSR proof does
not prove all timer count sequences.

## Release and integration

Complete sections 8–10 with the required proofs, engineering review and
scoped qualification. Load the new private package and rerun smoke. The
system must connect the timer interrupt to its consumer and agree on the
clock. In the [Ibex system](../soc/ibex.md), firmware provides real accesses
and interrupt handling; observe the interrupt path independently of CSR
readback. Neither this lab nor Ibex boot alone proves every RISC-V timer
architecture feature.
