# 🧪 Structural verification — source closure, clocks, resets and crossing review

## Why structural analysis is necessary

Simulation observes a finite set of digital traces. It does not generally
expose metastability or every possible clock phase, reset sequence or
structural hazard. Start with the actual elaborated hardware, not regexes
on source names. Filelist records selected source and include closure; Slang
elaboration creates AST/CST and Graph structural observations. Graph is reused
by SDC, TB and CDC/RDC. SDC expresses intended periods, relationships and I/O
assumptions; it is not static timing analysis or post-route extraction. Lint
checks actual tool diagnostics; a successful lint invocation may report
warnings that require review.

For an asynchronous single-bit transfer, a synchronizer reduces metastability
propagation probability; it does not make the probability zero. Short pulses
may be missed. Independent bit synchronizers cannot guarantee coherent bus
values. A handshake or asynchronous FIFO can preserve data coherence under
its protocol assumptions; Gray counters reduce multi-bit transitions but
also require physical constraints and correct sampling. A reset-domain
crossing can occur even within the same clock when state is reset differently.
Asynchronous assertion and synchronized deassertion are distinct, and one
reset release chain cannot be assumed safe for another unrelated clock.

## Lab: observe real RTL

Use section 6 of the [manual lifecycle](../../e2e/ip/lifecycle.md) with GPIO
for a simple example, then Ethernet or Multi DSP for multiple clocks. Select
a physical interface explicitly. Set `itf` to the interface used by your lab.

```bash
fx graph --show --itf "$itf" --isolated
fx sdc --show --itf "$itf" --isolated
fx lint --show --tool slang --itf "$itf" --isolated
fx cdc --show --itf "$itf" --isolated
fx rdc --show --itf "$itf" --isolated
```

Compare Config intent to observed clock and reset ports, assertion edges,
sequential elements and the reported source/destination paths. Check the
actual crossing topology: number and use of synchronizer stages, fan-out,
reconvergence, control/data ordering, reset propagation and coverage gaps.
Look at the underlying RTL and environment contract. Do not equate findings
with unique violations, zero observed crossings with CDC closure, or CLEAN
with technical PASS.

## Engineering review

The structural engine distinguishes observations, technical failures and
reviewable items; the review ledger records decisions for eligible targets.
Inspect identifiers and available review dimensions in the actual detailed
report and `fx cdc -h` / `fx rdc -h`. If a technical failure is present, fix the
design and regenerate the affected stages. For an eligible target, record the
reason only after reviewing its source trace and protocol assumptions. A
valid reason states the specific observed structure, the reviewed design
contract, applicable operating scope and residual obligations; it must not
claim physical metastability signoff. This example deliberately asks for the
actual review identifier and rationale rather than providing a blanket waiver.

```bash
read -r -p 'Stage (cdc or rdc): ' STAGE
read -r -p 'Exact review target selector from the report: ' TARGET
read -r -p 'Engineering rationale: ' REASON
if [[ "$STAGE" == cdc || "$STAGE" == rdc ]]; then
    fx "$STAGE" --accept "$TARGET" -m "$REASON" --itf "$itf" --isolated
fi
fx cdc --summary --require-closed --itf "$itf" --isolated
fx rdc --summary --require-closed --itf "$itf" --isolated
```

A successful closure means the recorded structural review is closed for that
scope; it does not remove residual physical/timing obligations. A changed
RTL or Graph can invalidate the review. Repeat for all selected interfaces.
See [CDC](../../dv/rtl/cdc/readme.md), [RDC](../../dv/rtl/rdc/readme.md),
[Graph](../../design/rtl/graph/readme.md), [SDC](../../design/rtl/sdc/readme.md)
and [Lint](../../dv/rtl/lint/readme.md).
