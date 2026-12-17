# 🧪 FlexSoC regression suite

Validate real behavior, not a mocked implementation. See [test architecture](../docs/development/02_testing_and_regression.md).

<a name="organization"></a>

## 📁 Organization

- `unit/`: focused stage lifecycles through the real CLI → API → Executor → Task → Result;
  component tests cover pure algorithms and controlled policy boundaries.
- `integration/`: cross-stage workflows, real hardware primitives and fabric integration.
- `e2e/`: complete IP and SoC workflows through the installed `fx` executable.
- `fixtures/`: [authored fixture inventory](fixtures/README.md), never modified in place.
- `support/`: shared real CLI capture and stable repository paths; no hidden producers.

The Unit and Integration trees follow `config`, `spec`, `core`, `design` and `dv`.
E2E follows `ip/l1`, `ip/l2`, `ip/lifecycle`, `soc/processorless`,
`soc/processor` and `workflows`, with full ASIC workflows isolated in `ip/asic`. Component tests are not claims of native success.

<a name="run-the-regression"></a>

## ▶️ Run the regression

From the repository root in the pinned environment:

```bash
source .venv/bin/activate
make doctor
python -m pytest --collect-only -q
make test PYTEST_ARGS="-rs --durations=20"
# Run the full physical implementation campaign separately, only when ready.
make e2e-asic PYTEST_ARGS="-rs --require-eda --durations=20"
```

`make test` runs Unit, Integration and non-ASIC E2E in that order, stopping
at the first failing suite. `make test-all` runs the same strict regression
and then the ASIC E2E suite last. `make e2e` excludes `tests/e2e/ip/asic` by
default; `make e2e-asic` runs those full workflows, including synthesis,
post-synthesis verification and physical implementation. No test is removed
from the repository. This split does not skip native tool checks in Unit or
Integration.

For targeted debugging, use `make unit`, `make integration`, `make e2e` or
`make e2e-asic` with `TEST=path`, `K=expression` or `PYTEST_ARGS="-x"`.
An explicit `TEST` overrides the target's default selection. Both aggregate
targets reject `TEST` and `K` and always enable `--require-eda`.

All Make regression targets use pytest's captured output by default: test
progress, compact failure tracebacks, captured output for failed tests, a short
result summary and the 20 slowest tests. Use `PYTEST_ARGS="-s"` for live tool
output when debugging one test. The standard pytest cache remains enabled:
`make e2e PYTEST_ARGS="--lf --lfnf=none --require-eda"` reruns recorded failures
in that selection, without rerunning the whole suite if no failures are cached.
A focused rerun does not replace full regression acceptance.

Historical release portability is checked independently in Integration. The
UART software-only republication E2E starts from a newly qualified L2 release
covering all three interfaces, not the historical UART library entry.

Without `--require-eda`, missing native prerequisites cause explicit skips.
With it, **any skip fails the acceptance run**. Use `-k`, a directory or a
specific test node to investigate a failure. Do not interpret SKIP as PASS.

<a name="stage-coverage-map"></a>

## 📊 Stage coverage map

| Domain / command | Focused Unit | Integration / E2E |
| --- | --- | --- |
| Doctor / Vendor | `unit/core/toolchain/`, `unit/cli/` | Real probes; fetch success requires authorized network |
| Config | `unit/config/` | `integration/cli/` |
| Spec | `unit/spec/` | `e2e/ip/l1/` |
| Evidence / Trace | `unit/core/evidence/`, `unit/core/trace/` | `integration/core/trace/` |
| Qualification / Package | `unit/core/qualify/`, `unit/core/package/` | `integration/core/package/`, `e2e/ip/l1/`, `e2e/ip/l2/` |
| Model / MTest | `unit/design/model/`, `unit/dv/model/` | `integration/dv/model/`, `e2e/ip/l1/` |
| FSM | `unit/design/rtl/fsm/` | `integration/design/rtl/fsm/`, `e2e/ip/l2/test_fsm_workflow.py` |
| CSR / RTL | `unit/design/rtl/csr/`, `unit/design/rtl/ip/` | `integration/design/rtl/` |
| Filelist / Graph / SDC | `unit/design/rtl/flist/`, `unit/design/rtl/graph/`, `unit/design/rtl/sdc/` | `integration/design/rtl/` |
| Lint / CDC / RDC | `unit/dv/rtl/lint/`, `unit/dv/rtl/cdc/`, `unit/dv/rtl/rdc/`, `unit/dv/rtl/crossing/` | `integration/dv/rtl/cdc/`, `integration/dv/rtl/rdc/`, `e2e/ip/l2/structural/` |
| TB / RTest / Coverage | `unit/dv/rtl/functional/` | `integration/dv/rtl/functional/`, `e2e/ip/l2/` |
| Formal | `unit/dv/rtl/formal/` | `e2e/ip/l2/formal/` |
| SoC | `unit/design/soc/` | `integration/design/soc/`, `e2e/soc/` |
| Primitives | `unit/hardware/primitives/` | `integration/hardware/primitives/` |
| Runner | `unit/scripts/` | `integration/workflows/`, `e2e/workflows/` |

<a name="native-prerequisites"></a>

## ⚙️ Native prerequisites

| Tool | Purpose |
| --- | --- |
| Python / pytest | Actual independent model checks and CLI |
| GCC | C model and firmware/driver checks |
| Octave | Native `.m` verification |
| Vendored RegGen and pinned Python dependencies | CSR RTL, SW, docs, export, Python map |
| Slang | Filelist, elaboration, lint, symbolic boundary and TB validation |
| Verilator, Cocotb, make | Actual simulation and functional checks |
| Graphviz (`dot`) | Render the FSM visualization regression |
| Verilator Coverage | Instrumented database aggregation |
| fst2vcd / vcd2fst | Native waveform conversion |
| Verible | Independent native lint |
| Yosys, SymbiYosys, pinned solver/frontend and timeout | Native proof attempts and negative controls |
| RISC-V toolchain | Ibex firmware and SoC integration |

GNU Octave is the required `.m` interpreter for the standard regression. MATLAB
is an optional application backend, not a test prerequisite. The missing-runner
negative control isolates tool discovery and still executes actual Python.

Verify the pinned toolchain and exact missing dependencies in skip diagnostics.
Do not substitute executables, native output, fabricated PASS reports or API
responses. Vendor fetching is intentionally not an offline-safe success test.

<a name="permanent-rules"></a>

## 📋 Permanent rules

- Public tests invoke the root CLI or installed `fx`; assert real exit code,
  Result, actual files and Evidence. A focused stage test needs only its actual
  prerequisites; Config is explicit when the stage consumes it.
- `--show` and `--summary` are read-only inspections. Validate native results
  against measured artifacts; report generation is a separate action.
- Pure component/policy tests can use controlled domain inputs to exercise
  individual invariants. They are identified separately and never certify
  native EDA success. Positive L1 fixtures execute real pytest.
- Preserve meaningful profile, transport, negative-control and scope cases.
  Merge only equivalent tests; do not lower gate criteria to reduce counts.
- Use temporary isolated workspaces, copy authored fixture inputs, and never
  overwrite checked-in release packages. No tool outcome is inferred from hashes.

See [IP runner](../scripts/readme.md), [lifecycle](../docs/reference/01_lifecycle_and_evidence.md),
[reporting](../docs/development/04_reporting.md), and [formal](../docs/reference/07_formal_verification.md).

## ASIC technical regression

`unit/core/pdk`, `integration/core/pdk`, `unit/syn`, `unit/signoff` and
`integration/syn` cover the contracts, portable view identity and native
Yosys frontend smoke test.
`e2e/ip/asic` runs native synthesis through post-implementation analysis on
single, FSM, multi, UART and Ethernet profiles. Start with `-k single` before
the full expensive suite. See the [ASIC workflow](../docs/development/02_testing_and_regression.md#asic-ip-workflow-through-post-implementation-analysis).
