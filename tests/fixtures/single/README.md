# Single — Blind adaptive FIR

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
python scripts/run_ip_flow.py --profile single --flow l1
python scripts/run_ip_flow.py --profile single
```

The default full flow uses a fresh workspace, exercises all authored model languages and all three interfaces, and runs Lint, CDC, RDC, RTL simulation and coverage. Only L1 is packaged and qualified; no synthesis or L2 release qualification is implied. See the [workflow guide](../../../scripts/readme.md).

## RTL architecture and directed cases

The CSR boundary instantiates `demo_equalizer` (the stable convergence and FPV
binding scope), which composes an explicit controller and folded datapath
in `design/rtl/core/dsp/equalizer/`. The one shared multiplier and transaction
cycle contract are preserved. Waveform layouts follow the two new instances.
The functional case packages are `filtering`, `adaptation` and `protocol`;
`smoke` stays at the root. `latency` and `invalid_commands` exercise the two
previously unallocated verification requirements.

The full flow runs every authored case across all three transports. A new
workspace is required after these source-path changes; previous Evidence
is not proof of the new source closure.
