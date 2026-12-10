# 🧪 Functional RTL verification — stimulus, observation and independent checking

## Verification architecture

A useful simulation contains more than a driver and a waveform. A stimulus
producer chooses a transaction or sequence, the driver converts that intent
into legal pin/bus activity, monitors observe accepted transfers and a
scoreboard compares actual observations against independent expectations.
The verification contract defines clock/reset, directions, fields, handshake
and timeout. Verify ordering, multiplicity, payload, protocol and errors;
ensure no pending expected outputs remain at completion. A test that produces
zero useful checks cannot demonstrate functional conformance.

```mermaid
flowchart LR
    S[Authored scenario] --> D[Driver and CSR transport]
    D --> R[Actual RTL]
    S --> M[Independent model or known-answer oracle]
    R --> O[Monitor at DUT boundary]
    O --> C[Scoreboard]
    M --> C
    C --> J[Native result and trace]
```

FlexSoC generates a Graph-derived wrapper and uses the actual Filelist for
Verilator/Cocotb. Scenario authors own functional stimulus, predictions and
control flow; the shared runtime provides transport and checking. Reset,
parameter overrides, model configuration and CSR writes are separate inputs.
A valid/ready transaction occurs on the sampled edge when both are asserted;
for valid-only streams, valid qualifies each sample. Preserve stability while
stalled according to the actual interface contract. Do not count clock edges
as delivered samples when a transfer has not occurred.

## Lab: GPIO and streaming DSP

Complete section 7 of the [manual lifecycle](../../e2e/ip/lifecycle.md) with
[GPIO](../../e2e/ip/gpio.md). Read `common.py` and the `smoke.py` factory.
The test drives pins, writes a register using the generated CSR map, waits for
real sampled behavior and checks pins and readback. For a streaming example
use the separate [scenario authoring lab](../../dv/rtl/functional/scenario_tutorial.md)
on Single DSP. It describes the real `Scenario` API, model controls, raw
payload encodings, prediction ordering and backpressure. Use `--show
--interfaces` to inspect logical-to-physical bindings before authoring.

```bash
fx rtest --show --interfaces --isolated
fx rtest --show --test "$SMOKE" --itf "$itf" --isolated
fx rtest --report --test "$SMOKE" --itf "$itf" --isolated
```

Inspect `run.json`, native JUnit, `sim.log`, `control.jsonl` and waveform under
the selected scenario's result folder. Align reset release, accepted input,
expected output and observed transfer. Distinguish a compile error from a
scoreboard mismatch or timeout; a native process returning zero cannot be
accepted without consistent actual outcomes and positive checks. HTML and
waveform views derive from results; they do not prove anything new.

## Failure-oriented design

In a separate disposable run change an expected GPIO readback to a wrong
value, reaccept the scenario and execute it. Require a real functional
mismatch, not a failed build; inspect the diagnostic and then restore the
correct source. For streaming DSP, consider missing, extra and out-of-order
transactions, stalled sink, reset with pending work and a known data mismatch.
Choose deterministic seeds and boundary values before random exploration.
A pass of an isolated scenario is not full catalogue closure.

See the [RTL Tests reference](../../dv/rtl/functional/readme.md),
[scenario API](../../dv/rtl/functional/python_scenario_api.md),
[CSR access](../../dv/rtl/functional/csr_access.md),
[result and waveform guide](../../dv/rtl/functional/results.md) and
[TB reference](../../dv/rtl/functional/tb.md).
