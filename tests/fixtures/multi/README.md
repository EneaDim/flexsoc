# Multi — Complex RX front-end and Gardner timing recovery

This authored reference fixture implements the DSP contract described in its specifications. No generated tops, register packages, testbenches or simulator products are checked in.

## Source layout

- `config/settings.json`: clocks, CSR banks and stream bindings.
- `spec/`: CDS, TDS, atomic requirements and verification plan.
- `design/model/`: Python convergence point, modular fixed-point reference, C and Octave equivalents.
- `dv/model/`: independent model tests, vectors, plots and metrics.
- `design/rtl/csr/`: authored RegGen HJSON.
- `design/rtl/core/`: authored modular RTL, reusing shared primitives.
- `dv/rtl/functional/scenarios/`: native Scenario API factories, model predictions and CSR checkpoints.
- `dv/rtl/formal/`: separate OpenTitan-style FPV checkers and binds; not executed by the current flow.

See `spec/tds.md` for precise supported parameters, rounding, configuration, timing contract and outstanding limits.

## Workflow

From the repository root, using the actual pinned tools:

```bash
python scripts/run_ip_flow.py --profile multi --flow l1
python scripts/run_ip_flow.py --profile multi
```

The default full flow uses a fresh workspace, exercises all authored model languages and all three interfaces, and runs Lint, CDC, RDC, RTL simulation and coverage. Only L1 is packaged and qualified; no synthesis or L2 release qualification is implied. See the [workflow guide](../../../scripts/readme.md).


## Clock and reset contract

TX, ADC and DSP clocks are explicitly asynchronous. All three active-low
resets form one coordinated acquisition epoch (`reset_groups`). Assert all
three before acquisition; do not reset either FIFO endpoint independently.
The environment must quiesce traffic before reset, discard buffered data,
provide locally synchronized reset deassertion for each external reset,
and resume only after all three releases are complete. A fault
invalidates the current acquisition epoch; reset/reconfigure before restart.
This is an external integration obligation, not a proof of reset sequencing.
The combined TX enable is registered in the ADC domain before the existing
2-FF synchronizer, adding one ADC cycle to enable/disable propagation.

## RTL architecture and directed cases

`demo_timing_recovery` composes interpolation, detection and control blocks
from matching DSP source directories; `demo_rx_frontend` owns the FIFOs,
gearbox and unpacker. Existing HDL module/instance names and FPV bindings
are unchanged. Functional case packages are `frontend`, `timing_recovery`
and `protocol`; `smoke` stays at the root. `invalid_configuration` and
`throughput` exercise the two previously unallocated requirements.

The full flow runs every authored case across all three transports. A new
workspace is required after these source-path changes; previous Evidence
is not proof of the new source closure.
