# 🔧 CSR and synchronous RTL design

## Translate the model into microarchitecture

Functional behavior does not determine a unique hardware implementation.
Choose parallel versus shared arithmetic, pipeline boundaries, storage depth,
control state, throughput and latency. Each register owns a clock and reset
contract. Describe combinational next-state and sequential state updates;
make widths, signed operations, reset values and enable conditions explicit.
Avoid accidental latches, inferred clock gating and combinational feedback.
Define a ready/valid transfer at the active edge where both signals are true;
while stalled, data and validity must follow the interface contract. Distinguish
input acceptance, internal completion and output delivery. A folded DSP core
may process a sample over many cycles while the mathematical model is atomic.

Register maps are hardware/software contracts. HJSON expresses widths,
offsets, field access, reset, write strobes and hardware updates. Generated
register RTL and C/Python collateral must share that definition. A software
read-only status field driven by hardware is not a writable configuration bit.
The authored core uses local register structures; generated tops attach
RegIface, TL-UL or AXI-Lite. Bus-specific adapters must preserve the observable
functional contract, but protocol timing differs.

## Lab: timer microarchitecture

Use [RV Timer](../../e2e/ip/rv_timer.md). Complete sections 1–4, then section 5
of the [manual lifecycle](../../e2e/ip/lifecycle.md). Inspect the authored
HJSON and core before generating outputs. Derive the modulo-32-bit count
update and prescale terminal relation from TDS-002. Draw the clocked state
transition on a tick, disabled cycle and software write; identify ambiguous
simultaneous events from the TDS/RTL, not a guessed precedence. Locate count,
compare, interrupt enable/state/test and reset values. Examine both generated
register RTL and the Python map used by the scenarios.

```bash
fx csr --show --isolated
fx rtl --show --isolated
```

Then select a bus and execute section 6 through Graph and SDC. Inspect the
actual generated top, source closure and hierarchy. A source text module name
is insufficient to identify an elaborated boundary; parameters and generated
instances affect it. Use the actual observed ports and clock/reset guards.

## Design review

For Single DSP, explain how shared multiply-accumulate hardware trades
throughput for arithmetic resources; do not attach area/timing numbers to RTL
without a mapped synthesis result. For Multi DSP, identify each asynchronous
FIFO and explain why source order and reset recovery are system obligations.
For all IPs check boundary directions, width/parameter propagation and
software-visible semantics. A generated top is not evidence that native
elaboration or functional verification succeeded.

See [RTL coding style](../../design/rtl/coding_style.md), [CSR reference](../../design/rtl/csr/readme.md),
[Core](../../design/rtl/core/readme.md) and [interface tops](../../design/rtl/interfaces/readme.md).
