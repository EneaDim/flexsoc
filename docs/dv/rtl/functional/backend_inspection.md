# 🔍 Inspecting the Python-direct RTL DV backend

## CLI → API → Executor → Task → Result

- `fx rtest` CLI: `src/flexsoc/interfaces/cli/dv/rtl/functional/command.py`
- RTL Tests API: `src/flexsoc/api/dv/rtl/functional/api.py`
- RTL Tests Task: `src/flexsoc/tasks/dv/rtl/functional/tests.py`
- Shared Python operations: `src/flexsoc/tasks/dv/rtl/functional/tests.py`
- `fx tb` CLI: `src/flexsoc/interfaces/cli/dv/rtl/functional/tb.py`
- TB API: `src/flexsoc/api/dv/rtl/functional/tb.py`
- TB Task: `src/flexsoc/tasks/dv/rtl/functional/tb.py`
- Execution boundary: `src/flexsoc/executors/local.py`
- Clock and reset validation: `src/flexsoc/tasks/design/rtl/graph/clock_reset.py`
- Coverage: `src/flexsoc/tasks/dv/rtl/functional/coverage.py`

## Source templates

- RTL scenarios: `src/flexsoc/templates/dv/rtl/functional/tests/scenario.py.j2` (generic); authored examples: `tests/fixtures/<profile>/dv/rtl/functional/scenarios/`
- Model scenarios: `src/flexsoc/templates/dv/model/tests/python/model_tests.py.j2` (generic); authored examples: `tests/fixtures/<profile>/dv/model/`
- Cocotb entrypoint: `src/flexsoc/templates/dv/rtl/functional/tb/cocotb/tb.py.j2`
- SystemVerilog wrapper: `.../cocotb/tb.sv.j2`
- Makefile: `.../cocotb/Makefile.j2`
- Shared runtime, drivers, monitors and scoreboard: `tasks/dv/rtl/functional/tests.py`

## Workspace inspection

```text
$RUN/.flexsoc/settings.json
$RUN/design/rtl/csr/py/<top>_regmap.py
$RUN/design/rtl/interfaces/<itf>/<top>.sv
$RUN/design/rtl/interfaces/<itf>/flist/rtl.f
$RUN/design/rtl/interfaces/<itf>/graph/graph.json
$RUN/dv/rtl/functional/scenarios/<name>.py
$RUN/dv/rtl/functional/scenarios/common.py
$RUN/dv/rtl/functional/interfaces/<itf>/tb/cocotb/<top>_tb.py
$RUN/dv/rtl/functional/interfaces/<itf>/tb/cocotb/<top>_tb.sv
$RUN/dv/rtl/functional/interfaces/<itf>/tb/cocotb/Makefile
$RUN/dv/rtl/functional/interfaces/<itf>/results/<name>/
```

Inspect a fresh run:

```bash
RUN="$HOME/fx36_single_full"
code "$RUN/dv/rtl/functional/scenarios/smoke.py"
code "$RUN/dv/rtl/functional/interfaces/reg_iface/tb/cocotb/demo_tb.py"
code src/flexsoc/tasks/dv/rtl/functional/tests.py
export FLEXSOC_WS="$RUN"
fx rtest --show --interfaces
fx rtest --show --test smoke
fx rtest --show --itf reg_iface --test smoke
```

The workspace contains authored bindings and scenarios, not copied runtime code or input vector intermediates. Inspect `config.json`,
`control.jsonl` and per-interface vectors under the result directory after a real run.
Use the real WSL EDA integration suite as the simulator acceptance gate.
