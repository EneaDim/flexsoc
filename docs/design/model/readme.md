# 🧮 Model and Model Tests — authored sources and native execution

Model and Model Tests are two distinct, independently invoked FlexSoC stages.

- **`fx model`** owns the editable functional reference model in `RUN/design/model/`.
- **`fx mtest`** owns editable test cases and scenarios in `RUN/dv/model/`, and the last test execution in `RUN/dv/model/results/`.
- **Evidence** owns acceptance, SHA-256 hashes, integrity seals and file freshness in `RUN/.flexsoc/evidence/`.
- **Trace** owns specification/test/result links and is never run implicitly.

No Model files are copied into DV. No Spec, RTL or Trace stage is required to run Model or Model Tests. Model Tests need *real model and test source files*, but they do not require a previously accepted `CLEAN` Evidence record.

## Quick start

```bash
export FLEXSOC_WS="$PWD/runs/dev"
fx config --init --name uart

fx model --setup --lang python
# Edit RUN/design/model/uart_model.py
fx model --summary                     # MISSING until explicitly accepted
fx model --validate                    # accept current authored Model sources
fx model --show --json --isolated

fx mtest --setup
# Edit RUN/dv/model/uart_model_tests.py; add helpers as needed.
fx mtest --validate                    # accepts authored tests; runs no tools
fx mtest --run                         # executes the native pytest runner
fx mtest --summary
fx mtest --show --json --isolated
fx evidence --summary
```

`--ws RUN` may be passed to every command to override the shell context for a single invocation. `fx model` and `fx mtest` support both `--summary` and `--show` as distinct, read-only views. `--json` changes only the representation, not the requested Task action.


### Inspecting authored sources before running tests

`fx model --summary` and `fx mtest --summary` show aggregate counts; use
`fx model --show` and `fx mtest --show` for source inventories.
Before the first `fx mtest --run`, the summary counts declared testcase IDs
from optional authored Python, C, and .m scenario catalogues as `NOT_RUN`
(e.g., six Python cases for Single or five for Multi). This inspection does
not execute authored scenario code. For custom scenario formats whose case
IDs cannot be statically determined, no testcase count is invented; running
the native runner produces the authoritative testcase outcomes.


## Authored fixtures: model, scenarios, and tests

Single uses `FixedAdaptiveEqualizer` / `EqualizerConfig` for the blind adaptive FIR; Multi uses
`FixedTiming` / `TimingConfig` for the complex timing loop. `demo_model.py`
is the convergence point, with implementation under `dsp_model/`. Each
scenario in `dv/model/scenarios/` defines an independent `verify()` function;
`demo_model_tests.py` dispatches them through pytest. C and Octave use their
own native scenario catalogues and cross-language known vectors. The model
state advances by accepted samples, not RTL cycle count. See the fixture TDS
for numerical acceptance thresholds and the supported RTL formats.


## Multi-clock Python numerical contract

The Multi timing recovery model advances on accepted complex samples, not on
TX, ADC or DSP clock edges. It uses Q20 interpolation positions, complex Gardner
error and bounded PI correction; output count depends on the interpolated
positions, not a fixed one-output-per-input rule. The independent model tests
measure convergence and cross-language agreement. FIFO ordering, reset
coordination, lost ADC samples and ready/valid stability require real RTL
simulation. See `tests/fixtures/multi/spec/tds.md` for the precise contract.

## Scaffold selection and overwrite policy

| Option | Values | Behavior |
|---|---|---|
| `--lang` | `python` (default), `c`, `octave`, `matlab` | Select the scaffold language, not the language of future runs |
| `--force`, `-f` | Flag, only with `--setup` | Regenerate the selected authored files, replacing edits |

`--setup` creates **only missing** authored entry points and protects existing edits. `--force` replaces only the selected scaffold, not helper files or data. Neither operation accepts sources. `--validate` explicitly accepts the current authored files; neither acceptance nor a hash match proves functional correctness. The C model includes a header; Octave and MATLAB share one `.m` scaffold. The repository groups source templates under `design/model/{python,c,matlab}/` and `dv/model/tests/{python,c,matlab}/`. These are template directories, not mandatory workspace subdirectories. Python classes and method names in the scaffold are illustrative, not part of the execution contract. There are three authored source formats and four execution environments (pytest, GCC/native C, Octave, MATLAB).

Example for generic C authoring:

```bash
fx config --lang c
fx model --setup
fx mtest --setup
# Complete the authored C model and independent tests before running.
fx model --validate
fx mtest --validate
fx mtest --run
```

The templates are starting points. They do **not** impose a clock or RTL configuration on the run. The generic templates do not define functional oracles; author the model and checks before execution. Complete fixture cases live in `tests/fixtures/`.

## Run-local files

```text
RUN/
├── design/model/
│   ├── <name>_model.py              # Python, when authored
│   ├── <name>_model.c               # C, when authored
│   ├── <name>_model.h               # C, when authored
│   └── <name>_model.m               # Octave, when authored
├── dv/model/
│   ├── scenarios/                  # Optional authored organization
│   ├── <name>_model_tests.py
│   ├── Makefile                    # Optional custom C build
│   ├── <name>_model_tests.c
│   ├── <name>_model_tests.m
│   └── results/
│       ├── summary.json             # One latest public test report
│       ├── python/                  # Only when Python was executed
│       │   ├── junit.xml
│       │   ├── stdout.log
│       │   └── stderr.log
│       ├── c/                       # Only when C was executed
│       │   ├── stdout.log
│       │   └── stderr.log
│       └── octave/ or matlab/      # Selected .m runner, when present
│           ├── stdout.log
│           └── stderr.log
└── .flexsoc/evidence/
    ├── design/model/{evidence.json,evidence.sha256}
    └── dv/model/
        ├── accepted/{evidence.json,evidence.sha256}
        ├── evidence.json            # Execution only
        └── evidence.sha256
```

The layout above shows **possible files**, not directories that are created for every run. Model sources always live in `design/model`, authored tests always in `dv/model`. `mtest --run` discovers existing test entry points, not helper catalogues. A multi-runner execution prefixes case names with runner labels, for example `python:smoke` and `c:smoke`.

When at least one native runner is available and the required sources exist, the next execution replaces the **previously published runner result directories**, with no `attempts/` history. A request that cannot execute any runner returns NOT_RUN with a reason and leaves the historical execution intact. It never deletes the authored test or model sources. A failed runner is recorded as `FAILED`, with its available stdout/stderr and report. JUnit XML is the native pytest report only; the shared FlexSoC result is `summary.json`.

Evidence for `dv/model` records the **actual model and test inputs** and the produced report/logs. `freshness` and `integrity` are independent of the technical `PASS`/`FAILED`/`NOT_RUN` status. Missing upstream acceptance is not an execution blocker.

## Verification and limits

- Python uses native pytest and parses the JUnit XML result for testcase outcomes.
- C uses GCC by default or an authored Makefile, then executes the native binary. The binary is a transient execution artifact.
- GNU Octave or MATLAB executes the same `.m` entry point, with the selected native interpreter. No fallback is attempted.
- C and `.m` entry points use the existing testcase stdout protocol (`PASS`, `FAILED`, `NOT_RUN` plus testcase name); they do not need JUnit.
- A missing runner produces NOT_RUN if no actual failure was observed; other available groups still execute. A native failure, timeout or zero exit without observed cases cannot produce PASS. The runner code is `null` when no process exit code is available.
- A failed runner may produce an overall exit code 2 while still publishing `summary.json` and available diagnostics.
- The sources must have a Python/C-compatible identifier name. Run names containing dashes are accepted by Config but cannot directly name generated Python/C model modules; use an identifier such as `uart_core` for these scaffolds.
- EDA, RTL simulation, full IP verification and Trace are outside these stages. No tools are installed automatically.

### Repository tests

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider \
  tests/unit/design/model/test_model_cli.py tests/unit/dv/model/test_model_tests_cli.py \
  tests/unit/design/model/test_model_flow.py tests/unit/dv/model/test_model_tests_flow.py \
  tests/integration/dv/model/test_config_spec_model_flow.py
```

These tests invoke the public FlexSoC CLI through the real API, LocalExecutor and Task. The standard regression uses native pytest, GCC and GNU Octave. MATLAB is an optional application backend and is not required for regression. Missing required tools are reported explicitly; tests do not install them.

## Understanding summary and show

`fx model --summary` reports authored model source paths, operation status,
and Evidence freshness/integrity. `fx model --show` additionally lists each
source path and the Evidence location. Neither view executes the model.

`fx mtest --summary` reports both model and test source paths, counts of
`PASS`, `FAILED` and `NOT_RUN` cases, the latest technical execution status,
and Evidence health. `fx mtest --show` includes each case name, status,
reason and the latest `summary.json` path. Case labels in terminal tables
are printable and bounded; native full case IDs remain in JSON.

`RECORDED / CLEAN / VERIFIED` for Model Tests is normal after `--run`:
the run's actual inputs and outputs were fingerprinted and match their stored
hashes. It is not an input acceptance or technical qualification. Running `--validate` afterwards updates only `dv/model/accepted`; the historical execution and its freshness remain unchanged. The primary Evidence view describes the acceptance before the first execution, then the execution when present. `acceptance_freshness`, `acceptance_integrity` and `execution_status` distinguish the two in JSON. For the complete status vocabulary and what
`--summary`, `--show`, and `--json` do, see the
[stage and CLI status reference](../../stages/readme.md).

## Python scenario organization

The complete Single, Multi and Ethernet reference models and test cases live in `tests/fixtures/<profile>/design/model` and `dv/model`. The framework only initializes generic language-specific scaffolds. Each scenario module owns independently authored values; named test functions execute the actual model and compare independent expectations.


## Modular authored models and tests

The conventional `<ip>_model.py`, `.c`/`.h`, `.m` and `<ip>_model_tests.*`
remain entrypoints. Organize implementation code below `design/model/` and
verification utilities below `dv/model/`. RTL scenario helper packages belong
below `dv/rtl/functional/scenarios/`; executable factories remain at its first
level. No helper is automatically a test case.

The shared authored inventory walks both roots recursively in sorted order, independently of the runner language. Every visible regular file is tracked, including build scripts, dependency manifests, binary libraries, MAT files, coefficient tables and datasets. Hidden entries and generated directories (`__pycache__`, `results`, `build`, `dist`, `sim_build`, `reports`) are excluded; symlinks in visible source trees are rejected. Arbitrary external resources are not automatically discovered. Keep local dependencies in the tracked roots and declare/version external dependencies. Python uses normal imports (including optional packages). Octave and MATLAB receive the discovered `.m` source directories, and the script may configure additional paths itself.

Model, Model Tests and RTL scenario Evidence records track the appropriate
source inventory, including additions, removals and edits. The L1 snapshot
contains authored sources and the recorded Model Tests artifacts rather than
unrecorded build products or virtual environments. All runners receive `FLEXSOC_MODEL_ARTIFACTS` as an absolute output directory: Python uses `os.environ`, C uses `getenv`, and .m scripts use `getenv`. Nested output files are recorded by the producer. Do not write analysis products into authored
source directories.

### Native execution and custom C builds

`fx mtest --run` selects the native pytest entry point, the C test executable,
and (when a `.m` entry point exists) the selected interpreter. For a MATLAB
installation, use `fx mtest --run --tool matlab`; the default is `octave`.
`--lang matlab` and `--lang octave` both create the same `.m` scaffold; `--tool`
selects the execution environment, not the source format. `--tool` and
`--timeout` are stage-local runtime preferences. Timeout is in seconds per
native invocation; defaults are 180 for Python/.m and 90 each for C build/run.
No automatic language conversion, toolbox substitution or tool installation
is performed.

For C, the default GCC build compiles all discovered `.c` translation units
and adds their header directories. When this is unsuitable, author an optional
`dv/model/Makefile`. The default Make target must build the native executable
at `$(MODEL_TEST_BINARY)`; FlexSoC supplies absolute `MODEL_DIR`,
`MODEL_TEST_ENTRY` and `MODEL_TEST_BINARY` variables. For example:

```makefile
all:
	$(CC) -std=c11 -I"$(MODEL_DIR)" "$(MODEL_DIR)/demo_model.c" "$(MODEL_TEST_ENTRY)" -o "$(MODEL_TEST_BINARY)"
```

This is illustrative, not a required Makefile template. Select source files,
compiler, flags, libraries and build system in the authored Makefile. It may
call CMake or other tools. Write generated objects under `build/` or the
artifact directory, not into the authored inventory. The executable runs
from `dv/model/`; Python runs from `design/model/` and pytest exposes the test
entry's directory. The .m script runs from the test directory. Both the
Makefile and test executable receive `FLEXSOC_MODEL_ARTIFACTS`.

### Project-local DSP dependencies

Use NumPy and SciPy from the existing environment when sufficient. If the IP
needs an additional DSP package, author a pinned `design/model/requirements.txt`
and use an explicit uv runtime overlay, for example:

```bash
uv run --no-sync --with-requirements "$RUN/design/model/requirements.txt" \
    fx mtest --run --ws "$RUN" --isolated
```

Apply the same overlay to RTL scenario validation and execution when they import
that model. uv resolves/installs the declared packages in its runtime environment;
FlexSoC itself does not install packages implicitly, alter its global lockfile,
or certify the third-party packages. The authored requirements file is hashed
as a source; package resolution and binary provenance are not attested by this
version. No overlay is needed if the model uses only the existing dependencies.

## Numerical review

The DSP fixtures organize model implementation in functional subpackages and
native C/Octave subdirectories. Optional fixture scenario catalogues use unique leaf names; the framework can display static hints when unambiguous. Native test entry points are authoritative. Custom tests need no `scenarios` directory or registration convention.

Use `fx mtest --report --open` for the offline review, without rerunning tests.
See [Model Verification Explorer](../../dv/model/results_explorer.md) and
[Engineering numerical plots](../../dv/model/plotting_guidelines.md) for usage and metadata.

### Domain objects and native execution

`ReferenceModel` owns the model identity and authored source inventory shared
by Model and Model Tests. `ModelScenarios` discovers authored entry points and
static scenario declarations. `ModelBackend` defines the native execution
contract, implemented by Python, C and MATLAB/Octave backends. All use the
shared ProcessRunner; only observed native case results contribute to technical
status. ModelTestsTask retains acceptance, aggregation and Evidence publication.
The existing offline FlexSoC report and its shared palette consume the same
recorded result schema; no report is treated as an independent test execution.

The [Model Tests guide](../../dv/model/readme.md) owns the verification entry points, native backends and reporting contract.
