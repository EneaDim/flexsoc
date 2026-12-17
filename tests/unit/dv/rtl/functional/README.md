# Functional verification contract and conformance corpus

## Responsibilities

The accepted Slang Graph supplies the symbolic DUT boundary. Config supplies
clock/reset domains and declared verification interfaces; neither signal names
nor SDC timing exceptions imply a functional protocol. `tb` creates structural
bindings, `rtest` accepts and executes authored scenarios, and the Model stage
executes independent algorithmic tests. Neither `tb` nor `rtest` runs Model
Tests implicitly. The framework owns Filelist, Graph, Evidence and publication.

The runtime consists of `Scenario`, `Testbench`, `ScenarioRunner`, native
protocol drivers, stream monitors, scoreboard and run artifacts. Keep this
implementation in the existing functional template tree, rendered once as the
local `dv/rtl/functional/support/` package shared by the generated entry points.
The static source templates are under `src/flexsoc/templates/dv/rtl/functional/support/`. Keep a single
canonical implementation; local copies are accepted TB inputs and must not be
silently overwritten. Existing authored imports remain supported during the
explicit fixture migration. Validate the actual local scenario classes with workspace-isolated imports. Do not copy Model sources into the runtime.
The existing framework reader verifies Model Evidence; the numerical vector
schema itself must not import Evidence. Standalone replay of Model data is not
proof of accepted Model Evidence; retain provenance for framework execution.

## Existing contracts to preserve

- `test_python_scenario_api.py`: static CONFIG, interface contracts and explicit
  dynamic expectations, independent of simulator handles.
- `test_cocotb_components.py`, `test_rtl_vector_contract.py`: FIFO and mask
  comparisons, binding ownership, missing/extra outputs and measurement bounds.
- `test_rtl_scenario_templates.py`, `test_tb_structure.py`: discovery, authored
  package isolation, Graph-based bindings, preservation and acceptance.
- `tests/unit/dv/test_portable_vectors.py` and `test_vector_handoff.py`: schema 1,
  signed wire encoding, numerical schema 2, identity, sealed Model closure, stale/corrupt rejection.
- `tests/unit/dv/model/`: native Model Python/C/Octave tests and vector export.
- `tests/integration/dv/rtl/functional/`: actual Slang/Cocotb/Verilator flows,
  including negative scoreboard, backpressure and timed CSR operations.
- GLS consumes the same authored scenarios and TB inputs. Coverage and reports
  read existing run artifacts. No stage-specific simulator or Evidence system.

## Numerical and control policy

Exact wire comparison remains the default. A Model is optional. For an
algorithmic (non-bit-exact) Model, use explicit fixed-point decoding and
requirement-derived bounds on numerical fields; never relax protocol, count,
order or missing/extra checks. Keep schema-1 Model vectors exact and validate
all consumed provenance. Aggregate metrics remain authored checks.

Keep CONFIG, planned inputs, independent expected results, requested/accepted
inputs, observed outputs and completed control operations distinct. Reuse
`config.json`, stream artifacts and `control.jsonl`. A trace is not a replay
schedule: feedback and concurrency remain native Python scenarios. A CSR bus
completion is not necessarily the effective datapath configuration boundary.

## Regression commands

Run in the existing project environment:

```sh
python -m pytest -q -rs tests/unit/dv/rtl/functional tests/integration/dv/rtl/functional \
    tests/unit/dv/model tests/unit/dv/test_portable_vectors.py tests/unit/dv/test_vector_handoff.py
```

Use `--require-eda` for qualification. Missing real tools do not establish
functional correctness. Keep native logs, record actual skips and preserve
strict negative assertions. The standalone component tests run actual authored Model cases and consume
local portable vectors with backend imports denied. The native integration test
`test_generated_makefile_runs_without_backend_imports` invokes the generated
Makefile directly and checks JUnit and actual transfer exports. It requires the
real simulator toolchain. Direct execution does not produce framework Evidence;
GLS and complete native qualification remain separate gates.
