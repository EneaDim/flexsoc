# 🔌 GPIO — from a digital pin contract to a qualified peripheral

**Engineering objective:** implement and verify four independent digital
channels, with software-controlled output values and enables, synchronized
input observation, optional filtering and programmable interrupt terms. Use
[GPIO source material](../../../tests/fixtures/gpio/README.md) and its
[technical specification](../../../tests/fixtures/gpio/spec/tds.md). The
[manual lifecycle](lifecycle.md) is the executable companion to this chapter;
start with `PROFILE=gpio`, `SCOPE=tlul`, then repeat on a fresh lab with `all`
for the complete release scope.

## Design intent and microarchitecture

```mermaid
flowchart LR
    B[CSR bus] --> R[Generated register core]
    R --> O[Output and OE registers]
    O --> P[Digital pad interface]
    P --> S[Input synchronizers]
    S --> F[Optional per-pin input filter]
    F --> D[Accepted input readback]
    F --> E[Edge and level detection]
    R --> E
    E --> I[Interrupt outputs]
    D --> R
```

The system owns pad cells and electrical behavior. The functional clock is
`clk_i`, with active-low `rst_ni`; the raw input is asynchronous. Separate
stored output/OE, accepted input and interrupt logic. Reset output enable to
zero so the digital design does not request driving the pads at reset. Do not
specify capture of an arbitrarily short asynchronous pulse. The input filter
adds qualification latency; it is not an analog debounce circuit. The IP has
no sticky interrupt-status register.

## Translate the contract into verification

Read `spec/requirements.yaml` and `spec/testplan.yaml`. For example:

| Requirement | Design decision | Observable check |
| --- | --- | --- |
| `GPIO-RST-001` | Reset stored output and OE to zero | Initial pins in `smoke` |
| `GPIO-OUT-001` | Update on register write, otherwise hold | `smoke`, `corners`, `reconfig` |
| `GPIO-FILT-001` | Per-pin stability counter | Model `input_filter` and RTL `input_filter` |
| `GPIO-INT-003` | Enabled high/low terms | Model and RTL `interrupt_levels` |

Inspect the allocations rather than inferring them from names. Run sections
1–4 of the [lifecycle](lifecycle.md), reading the authored files during setup.
The model `gpio_model.py` masks arithmetic to four bits and separates
`InputFilter` from `interrupt_value`. For a known-answer example, previous
input `0000`, current `0101`, high enable `0101`, low enable `1010` gives
`1111` when no edge terms are enabled. Verify this independently by Boolean
algebra, then check the corresponding model assertion. The model's 16-sample
filter checks do not model analog metastability; the RTL test allows margin
for synchronization and samples at the actual hardware boundary.

## RTL design and DV

Continue sections 5–7. Read `gpio.hjson` and `gpio_core.sv`: locate the
`DIRECT` fields, hardware readback and input filtering. The generated top
changes bus protocol, not the functional core. Calculate the register value
for output 5 and OE 15: `5 | (15 << 4) = 0xF5`. The actual `common.py`
scenario writes that value through the generated CSR map, waits for input
sampling, checks output/OE pins and reads `DIRECT` and `DATA_IN`. It does not
peek at internal register values as a substitute for checking pins.

Run the smoke, then the full accepted catalogue in the lifecycle. Inspect
short and persistent input excursions, edges versus levels, reset and the
random seeds. Lint and structural analysis cover separate risks. The raw
asynchronous input must be treated as such; an absence of observed sequential
crossings does not prove analog CDC safety or eliminate all review findings.
Inspect actual coverage diagnostics and obtain justified closure. Formal CSR
proofs check legal accessibility and connectivity, not all pin histories.

## Engineering handover

Finish sections 8–10 (Formal, Qualification, Package Save/Load and restored
execution). Require actual `QUALIFIED` for the chosen scope, read the manifest
and demonstrate native `smoke` after Load. Explain how changing `GPIO-FILT-001`
behavior would invalidate model, RTL and dependent verification evidence.
The SoC integrator receives register offsets, clock/reset assumptions, pin
behavior and the scoped release, not a physical pad specification.

**Exercise:** in a separate disposable copy, change the expected short-pulse
behavior in an authored model test and rerun acceptance, execution and Trace.
Observe a real failure, restore the original test and reverify. Never change
a sealed release. For the later integration use the [processorless SoC](../soc/processorless.md).
