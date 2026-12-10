# 🧪 RTL Tests — authored Python scenarios and simulation

Each `dv/rtl/functional/scenarios/<name>.py` exports `build(seed=1)` returning
`Scenario` with `model_config`, `rtl_parameters`, `csr_config`, planned inputs,
expected output frames and a native async sequence. Static discovery lists
modules with a top-level `build()`; `common.py` is a helper, not a scenario.
See the [Scenario API](python_scenario_api.md) and
[authoring tutorial](scenario_tutorial.md).

```bash
fx config --itf reg_iface
fx rtest --show --interfaces
fx rtest --setup
# Complete the authored functional scenario before validation.
fx rtest --validate
fx flist --run
fx graph --run
fx tb --setup
fx tb --validate
fx rtest --run --test smoke
fx rtest --show --test smoke
fx rtest --summary
```

Setup preserves authored edits. Validate parses and builds scenarios, checks
logical capabilities and accepts sources, Config, CSR map and model dependencies
through Evidence; it never simulates RTL. Run requires accepted scenarios and testbench, a current filelist and CSR
Python map where used. Their Evidence tracks the consumed Config bytes;
a separate Config acceptance is not a simulation prerequisite. It invokes the real
Make/Cocotb/Verilator producer once for one interface/test. No implicit setup or
validation. Native exit code zero alone is insufficient: JUnit, real functional
activity and the finalized runtime trace must all agree. AXI-Lite uses the
pinned `cocotbext-axi` dependency. `--seed` is passed to the scenario factory and
Cocotb; `--timeout` bounds the process. The scenario's `timeout_us` bounds its
simulation. `--coverage` instruments the actual Verilator build. `--no-waves`
disables FST recording for large IP or SoC runs without disabling checks or
coverage. New scaffolds omit trace flags when disabled. Authored Makefiles must
honor `WAVE_FILE`/`WAVES`; existing sources are never rewritten implicitly.

`scenario.py` owns scenario contracts and discovery, `runtime.py` owns the
shared Cocotb components, and `waveform.py` owns the viewer. `tests.py` retains
the public imports used by authored testbenches and owns execution and results.
Visible authored datasets and TB helpers are tracked recursively, regardless of
extension. Builds remain isolated per scenario; their identity includes the
Makefile and waveform selection.

Results under `dv/rtl/functional/interfaces/<itf>/results/<test>/`:

- `sim.log`, `results.xml`, `run.json`, optional `wave.fst`, `coverage.dat`.
- `config.json`: separate `rtl_parameters`, `model_config`, clocks, resets,
  `csr_config` operations, seed, vector widths and checking policy.
- `inputs/`, `requested/`, `accepted/`, `expected/`, `actual/`: distinct planned,
  requested, actually transferred, expected and observed records, per interface.
  Scalar records use fixed-width hexadecimal `.vec`; structured payloads use JSONL.
- `control.jsonl`: timestamped CSR/transfer/control events and final outcome,
  including pending checks on failure. Abrupt process termination may leave
  incomplete artifacts; it cannot be PASS.

These are output artifacts, not input files required by the simulator. The
current layout retains the latest attempt for each interface/test (run.json
includes an attempt ID). Do not run overlapping simulations of the same pair
in the same workspace. Execution Evidence tracks the runtime artifacts under
`dv/rtl/functional/execution/<itf>/<test>`. `--list`, `--summary` and `--show`
are read-only. `--wave` opens an existing current waveform. Structured boundary views reuse
verified Graph metadata; raw waveform views do not require new RTL elaboration. `--clean --itf`
explicitly removes generated functional results only.

The previous `Scenario(...).drive(...)` operation-list API and implicit TB
assembly are replaced, not supported in parallel. Use new workspaces for the
three tutorial profiles or migrate authored sources explicitly; setup does not
rewrite them. The real-tool tests in the test guide are the acceptance gate.

## Reporting and interactive context

Use `fx rtest --report --itf axi_lite --test smoke --open` to generate and
request opening a standalone HTML result snapshot. `--show` remains a reader.
Use `--report --all --itf axi_lite` for all scenarios on that transport. See
[RTL results](results.md) and [CLI context](../../../workspace/cli-rendering.md)
for persisted selectors, `--no-coverage`, actual runtime counts and timing/size metrics.
