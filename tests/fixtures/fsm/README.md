# FSM controller reference IP

A CSR-free, ten-state registered controller (`fsm_ip`, release `1.0.0`).
The state table and transition specification are the original FSM example.
All 14 inputs are synchronous to `clk_i`; safe release of the asynchronous
active-low reset is an integration obligation.

| Authored source | Purpose |
| --- | --- |
| `config/settings.json` | Single clock/reset, input launch intent and core selection |
| `spec/` | Requirements and independent test allocation |
| `design/model/fsm_ip_model.py` | Independent event priority and output oracle |
| `design/rtl/fsm/controller/` | TXT transitions and CSV state/output table |
| `dv/model/fsm_ip_model_tests.py` | All 16 transitions, reset/hold and concurrent inputs |
| `dv/rtl/functional/scenarios/` | Independent priority and active-state reset scenario |

No generated RTL, DOT, patterns, results or package are stored here. The native
transition scenario is produced by `fx fsm --run --publish-rtl --publish-dv`.
Follow the [complete FSM lab](../../../docs/reference/04_rtl_design.md#worked-project-generated-fsm-controller) or run its E2E test.
The L1 checkpoint is supported; CSR-free L2 remains blocked by the current
formal eligibility policy. This fixture is not a profile of the CSR IP runner.
