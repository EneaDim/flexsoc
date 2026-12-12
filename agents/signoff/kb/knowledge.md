# Signoff engineering knowledge

## Timing and physical context

The accepted Liberty, clocks, timing exceptions and selected source determine
what STA can establish. Setup checks the latest permissible arrival; hold
checks the earliest arrival. WNS records worst slack and TNS aggregates
negative slack under the native report convention. Missing constraints or
paths are not a pass. Before CTS, hold violations remain measured advisories;
post-route setup and hold must pass across the declared corners for L4.
Extracted SPEF and propagated clock behavior change the analysis boundary.

## Gate-level functional verification

A zero-delay GLS workload verifies real mapped or routed logical behavior,
not delay-dependent hazards or exhaustive equivalence. Cell models and
parameter specialization must match the netlist. Portable scenarios consume
sealed Model vectors at the exact case and seed; the hardware test retains
CSR, clock, reset, protocol and additional assertions. Inspect actual JUnit,
positive scoreboard counts and the VCD, not process exit alone. Keep compile
and simulation costs distinct. Expanded underscore tracing requests internal
signals but does not establish that OpenSTA successfully annotated them.

## Power and correlation

Vectorless estimates use authored input activity/duty assumptions and native
propagation. VCD power uses one specific workload, observation window and
netlist. Distinguish directly annotated pins from propagated activity and
VCD declarations; compare like technology corners and workloads. Preserve
signed internal terms reported by Liberty and flag negative instance totals
for engineering review. Never clip them to make a chart look plausible.
Average trace-window energy is average power times duration, not a transient
waveform. Exact leaf identity allows correlation; overlapping timing paths
share instances and cannot be summed as unique design power.

## Equivalence and qualification

EQY proves the configured gold/gate transformation within its modeled scope.
Unproven partitions, timeout and proof failure are not PASS. Absent EQY is
optional for the scoped L3/L4 policy, but an existing invalid or failed proof
is not waived. Neither L4 nor routing DRC establishes foundry L5 signoff.

## References

- [Independent signoff lifecycle](../../../docs/reference/11_gate_verification_and_signoff.md#signoff) and [timing and power](../../../docs/reference/10_timing_and_power.md).
- [Qualification policy](../../../docs/reference/12_trace_qualification_release_and_reporting.md#qualification) for precise gates.
- [OpenSTA native examples](https://github.com/The-OpenROAD-Project/OpenSTA/blob/master/doc/Examples.md).
- [Verilator v5.050 options](https://github.com/verilator/verilator/blob/v5.050/docs/guide/exe_verilator.rst).
- [Cocotb timing model](https://docs.cocotb.org/en/stable/timing_model.html).
- [EQY documentation](https://yosyshq.readthedocs.io/projects/eqy/en/latest/).

The pinned executable and actual current reports are authoritative for
available options and observed outcomes. See the [upstream reference index](../../../docs/reference/readme.md).
