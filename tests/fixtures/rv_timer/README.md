# RV Timer — Programmable timer

Single-hart, single-channel 32-bit timer with programmable prescaling, increment, compare and interrupt behavior. This is an authored IP fixture, not a published release.

## Source layout

- `config/settings.json`: authored IP identity, clocks, reset and CSR configuration.
- `spec/`: customer and technical specifications, requirements and testplan.
- `design/model/rv_timer_model.py`: independent functional reference model.
- `dv/model/rv_timer_model_tests.py`: native pytest entry point; helper cases live in `scenarios/`.
- `design/rtl/csr/rv_timer.hjson`: authored register definition.
- `design/rtl/core/`: synthesizable core and any component modules.
- `dv/rtl/functional/scenarios/`: authored RTL verification scenarios.

See [TDS](spec/tds.md) for the architecture, integration constraints and
behavioral contract; see [Testplan](spec/testplan.yaml) for verification scope.

## Workflow

From the repository root, with the installed toolchain and a fresh workspace:

```bash
python scripts/run_ip_flow.py --profile rv_timer --flow l1
python scripts/run_ip_flow.py --profile rv_timer
```

L1 exercises the model, traceability, qualification and package round-trip.
The full flow additionally exercises the RTL and native verification stages
for the selected interfaces. It does not by itself grant L2 qualification.
See the [workflow guide](../../../scripts/readme.md) for prerequisites
and explicit qualification commands.
