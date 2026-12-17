<a name="03-reference-model-and-model-verification"></a>

# 🧮 03. Reference model and model verification

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Functional design · L1*

**🎯 At a glance.** Develop an independent numerical oracle and test its behavior before relying on an RTL implementation.

**🎓 Learning objectives.** Distinguish an authored model, an executable scenario and its recorded observations. Understand numerical bounds, reproducible vectors and report interpretation.

A reference model defines observable functional and numerical behavior without
copying the implementation under test. Model and Model Tests have independent
owners: `fx model` manages the reference sources and `fx mtest` manages the
independent tests and latest native execution. Neither runs RTL or Trace.

<a name="reference-model"></a>

## 🧭 In this chapter

- [📘 1. Numerical contract and independent oracle](#1-numerical-contract-and-independent-oracle)
- [🧮 2. Model: authored source lifecycle](#2-model-authored-source-lifecycle)
- [🧮 3. Model Tests: authored scenarios and options](#3-model-tests-authored-scenarios-and-options)
- [⚙️ 4. Native execution and acceptance rules](#4-native-execution-and-acceptance-rules)
- [📦 5. Artifacts and provenance](#5-artifacts-and-provenance)
- [🧪 6. Worked example: signed saturation](#6-worked-example-signed-saturation)
- [📘 7. Portable numerical vectors](#7-portable-numerical-vectors)
- [📘 8. Independent checks for other project types](#8-independent-checks-for-other-project-types)
- [🩺 9. Interpret reports and diagnose failures](#9-interpret-reports-and-diagnose-failures)
- [🔗 Source contract and references](#source-contract-and-references)
- [📘 Engineering numerical plots](#engineering-numerical-plots)
- [🧮 Model Verification Explorer](#model-verification-explorer)

---

## 🧭 Model verification at a glance

| Engineering question | Where to investigate |
| --- | --- |
| What should the algorithm compute? | Numerical contract and independent oracle |
| Which inputs, seeds and expected results are exercised? | Authored scenarios and Model Tests |
| What actually executed? | Runner observations, execution summary and Evidence |
| How can the same numerical cases reach RTL verification? | Portable vectors and the RTL replay contract |

A reference model is valuable because it defines expected behavior independently of the RTL implementation.

<a name="1-numerical-contract-and-independent-oracle"></a>

## 📘 1. Numerical contract and independent oracle

For a signed fixed-point code x with F fractional bits, the represented value
is x / 2^F. An N-bit signed code has integer bounds -2^(N-1) and 2^(N-1)-1.
Define the rounding mode, intermediate widths, sign extension, overflow,
saturation and state-update order at each relevant boundary.

A model may use
logical sample counts or accepted events, but should not inherit the RTL bus
schedule unless that timing is an explicit part of the functional contract.

Python integers do not overflow at fixed widths; C arithmetic and Octave
floating-point operations need deliberate quantization and range treatment.

Distinguish a known-answer test from a characterization. A known-answer test
uses independently derived outputs. A convergence measurement requires a
specified seed, input distribution, initial state, transient interval and
measurement criterion. A plot is not a test oracle. For a blind adaptive
algorithm, transmitted truth is used only by the independent verification
logic, not as an input to the blind algorithm.

```mermaid
flowchart LR
    C[Reviewed numerical contract] --> M[Reference Model]
    C --> O[Independent expected values]
    S[Authored stimuli and configuration] --> M
    S --> O
    M --> A[Observed outputs]
    A --> X[Compare against independent oracle]
    O --> X
    X --> R[Native testcase outcome]
    R --> E[Execution Evidence]
    R --> V[Optional checked vector export]
    V --> E
```

<a name="2-model-authored-source-lifecycle"></a>

## 🧮 2. Model: authored source lifecycle

The model lives under `WORKSPACE/design/model/`. The project name determines
scaffold filenames; it must be a Python/C-compatible identifier beginning
with a letter or underscore, then letters, digits or underscores. If Config
is absent, the workspace name is used.

This is stricter than the generic
Config name syntax. The accepted inventory recursively includes visible model
sources and data, plus applicable imported SoC model dependencies. Hidden
entries, caches, results, build/dist/sim_build and reports are excluded;
visible symlinked sources are rejected.

| Option | Meaning |
|---|---|
| `--setup` | Render only missing files in the chosen source language |
| `--lang` | `python` (default), `c`, `octave`, `matlab`; setup only |
| `--force`, `-f` | Setup only; replace the selected canonical scaffold files |
| `--validate` | Accept the current nonempty authored model inventory; no native execution |
| `--summary` (default) | Compact source and Evidence observation |
| `--show` | Detailed source inventory and recorded changes |
| `--ws PATH` | Workspace override |
| `--json` | Structured observation |

The shared options are in [Workspace and Config](../03_workspace.md#shared-cli-options).
No separate settings JSON is owned by Model. Language selects scaffolding,
not an execution filter. `--lang python` creates `<name>_model.py`, C creates
`.c` and `.h`, and Octave/MATLAB share `.m`. Generic scaffolds intentionally
leave behavior to be authored. Class names, helper organization and method
signatures are not prescribed by the native runner. Model validation checks
inventory safety and accepts file hashes; it does not compile, import or
numerically verify the model. There is no Model `--run` action.

<a name="3-model-tests-authored-scenarios-and-options"></a>

## 🧮 3. Model Tests: authored scenarios and options

Model Tests needs a usable model and test entry point, but can execute
independently of accepted Spec, Config or Model Evidence. Qualification has
its own additional acceptance and traceability requirements.

| Option | Meaning and default |
|---|---|
| `--setup` | Create missing `<name>_model_tests` entry point |
| `--lang` | `python` (default), `c`, `octave`, `matlab`; setup only |
| `--force`, `-f` | Setup only; replace the selected entry point |
| `--validate` | Accept authored Model Tests inventory, not an execution |
| `--run` | Execute all discovered entry-point language groups |
| `--tool octave` / `--tool matlab` | Select the `.m` interpreter for run; default Octave |
| `--timeout INTEGER` | Positive seconds per native invocation, run only; otherwise backend defaults |
| `--summary` (default) | Compact latest case counts and Evidence |
| `--show` | Detailed source, runner and case observations |
| `--report` | Generate offline HTML review from existing results |
| `--view` | Generate the report and request browser opening |
| `--open` | Open with report; not a native verification action |
| `--ws PATH` | Workspace override |
| `--json` | Structured output; do not combine with browser opening |

The setup language is a preference shared with Model. `--tool` and `--timeout`
are operational MTest run preferences, not authored model metadata. There is
no generic per-case or seed filter on this command; the authored test entry
point controls the cases and seeds it runs. The shared CLI reference explains
how to isolate one invocation from saved preferences.

The runner discovers `<name>_model_tests.py`, `.c` and `.m` at the root of
`dv/model/`. A Python scenario catalogue is optional: static discovery finds
non-private modules under `scenarios/` containing `CASES`/`SCENARIO` or both
`inputs` and `expected` functions, with unique leaf names. Native C and `.m`
case hints can be read from `scenarios.h` and `scenarios.m` using their known
catalogue syntax. These are inspection hints; they do not prove execution.
Custom entry points may run cases that cannot be discovered statically.

```mermaid
flowchart TD
    I[Model and Model Tests inventories] --> B[Discover language entry points]
    B --> P[Python pytest and JUnit]
    B --> C[C compiler or Make then native binary]
    B --> M[Octave or MATLAB interpreter]
    P --> R[Case outcomes, reasons and runner exits]
    C --> R
    M --> R
    R --> S[Latest summary and native artifacts]
    S --> E[Recorded execution Evidence]
    E --> H[Explicit HTML report]
```

<a name="4-native-execution-and-acceptance-rules"></a>

## ⚙️ 4. Native execution and acceptance rules

| Backend | Native contract | Default timeout per call |
|---|---|---|
| Python | Current Python invokes pytest from model directory; disables cache plugin; parses JUnit testcase failure, error and skip nodes | 180 s |
| C | GCC C11, `-Wall -Wextra -Werror`, source include directories and `-lm`, or authored Makefile with supplied variables; run resulting binary | 90 s for build, 90 s for run |
| Octave | `--quiet --no-gui --path` with authored source directories, execute `.m` entry | 180 s |
| MATLAB | `-batch` with source search path and entry script; no fallback to Octave | 180 s |

For a C Makefile, the variables `MODEL_DIR`, `MODEL_TEST_ENTRY` and
`MODEL_TEST_BINARY` identify the source root, entry point and expected output
binary. A successful build without that binary is an error. For C and `.m`
execution, a line such as `PASS saturation`, `FAILED saturation` or
`NOT_RUN saturation` reports a named case. Case names use identifier syntax;
duplicate observations are rejected. Python uses real JUnit results: skips
map to NOT_RUN, failures/errors map to FAILED. When several language groups
are discovered, case identities are qualified by runner, for example
`python:saturation` or `c:saturation`. A native exit of zero without observed
cases is not a passing execution.

The Task checks availability of the selected native runner. With no model,
no entry point or no available runner it returns NOT_RUN. When at least one
runner is usable, it executes the discovered groups and records failures or
unavailability. Overall status is FAILED for tool/test failures; otherwise
NOT_RUN if a runner or case was unavailable/unexecuted; otherwise PASS.

It
checks that the authored source inventory and hashes have not changed during
the run before sealing the outputs. A timeout is a failed execution, not a
verified result. A new execution replaces the latest per-language results,
not a numbered history of attempts.

<a name="5-artifacts-and-provenance"></a>

## 📦 5. Artifacts and provenance

```text
WORKSPACE/
  design/model/
    demo_model.py
    demo_model.c
    demo_model.h
    demo_model.m
  dv/model/
    demo_model_tests.py
    demo_model_tests.c
    demo_model_tests.m
    scenarios/                     # Optional authored organization
    Makefile                       # Optional C build
    results/
      summary.json                 # Latest schema-1 status and cases
      python/
        junit.xml
        stdout.log
        stderr.log
        vectors/                   # If explicitly exported by a test
      c/                           # When this runner group is discovered
      octave/ or matlab/           # Selected .m runner group
    reports/index.html             # Explicit report action
  .fx/evidence/
    design/model/                  # Accepted model inventory
    dv/model/accepted/             # Accepted authored test inventory
    dv/model/                      # Actual executed model/test inputs and outputs
    dv/reports/model/              # Derived HTML review
```

`summary.json` records `schema`, `status`, `cases`, `case_reasons`, `runners`
and UTC execution time. Native exit codes can be null when a runner did not
complete. The executable itself is not sealed as a portable model result.
All actual result artifacts except the temporary native model test executable
are inventoried. Native backends expose `FLEXSOC_MODEL_ARTIFACTS`, the absolute
per-runner output directory; write plots, logs, metrics and numerical vectors
there rather than to authored sources.

The acceptance record and execution record are independent. Changing a model
or test source can leave a historical PASS with STALE freshness. `--validate`
updates the acceptance snapshot, not the old execution. Re-run the tests to
establish a current result.

<a name="6-worked-example-signed-saturation"></a>

## 🧪 6. Worked example: signed saturation

This standalone Python example is small enough to calculate all expected
values independently. Begin in a new workspace and generate the editable
entry points:

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/model-saturation"
fx config --init --name demo --version 1.0.0
fx config --validate
fx model --setup --lang python
fx mtest --setup --lang python
```

Replace `design/model/demo_model.py` with the following code. The function
models an integer sum clamped to the signed 16-bit range; the operands are
assumed to be valid signed input codes.

```python

def saturating_add(a: int, b: int) -> int:
    """Clamp the mathematical sum to a signed 16-bit code."""
    return min(32767, max(-32768, a + b))
```

Replace `dv/model/demo_model_tests.py` with the following independent checks.
The expected constants are derived from the mathematical range, not from a
second invocation of `saturating_add`.

```python
from demo_model import saturating_add


def test_saturation():
    samples = [(100, -40), (32767, 1), (-32768, -1), (-1, 1)]
    expected = [60, 32767, -32768, 0]
    observed = [saturating_add(a, b) for a, b in samples]
    assert observed == expected
```

Now accept the authored sources and execute the real pytest runner:

```bash
fx model --validate
fx mtest --validate
fx mtest --run
fx mtest --show
fx evidence --summary
fx mtest --view
```

A successful execution should show one passing case, a zero Python runner
exit and current verified execution Evidence. The case name here is the
native pytest name `test_saturation` because there is no declared scenario
catalogue mapping it to `saturation`. Allocate the actual observed name if
adding a testplan.

An HTML report is an observation of the recorded result,
not another test. Introduce a wrong expected constant in a separate lab to
observe a real FAILED result; restore the source and rerun before relying on
its verification. This example does not qualify an IP or verify RTL.

<a name="portable-functional-vectors-schema-1"></a>

<a name="7-portable-numerical-vectors"></a>

## 📘 7. Portable numerical vectors

Portable vectors let a Model Test export independently checked transactions
for replay at RTL and gate level. They are numerical codes, not a waveform,
RTL clock schedule or CSR command list. Clock/reset sequencing, handshakes,
latency, bus accesses and snapshot checks remain authored RTL scenario logic.

```mermaid
flowchart LR
    T[Passed numerical case] --> V[Vector JSON and Model execution record]
    V --> S[Explicit consuming scenario]
    S --> R[RTL simulation]
    S --> G[GLS post-SYN]
    S --> P[GLS post-IMPL]
    R --> C[Cross-abstraction report]
    G --> C
    P --> C
```

Schema 1 has exactly `schema`, `case`, `seed`, `configuration`, `inputs` and
`expected`. Case/field/stream names begin with a letter, followed by letters,
digits or underscores. Seed is a nonnegative integer (the consuming RTL
scenario may impose stronger constraints). Configuration contains named
integer, Boolean or string scalars or lists of those values. Each direction
has nonempty streams with exactly `fields` and `records`. Every field has
integer `width` (1–4096 bits) and Boolean `signed`; every record has exactly
the declared field names, with integer values in their valid representable
range. Fixed-point scale is part of the authored numerical configuration, not
a floating-point wire value. For example:

```json
{
  "schema": 1,
  "case": "impulse_response",
  "seed": 1,
  "configuration": {"adapt": false, "sample_frac": 15, "initial_taps": [32768, -16384]},
  "inputs": {
    "samples_in": {
      "fields": {"sample": {"width": 16, "signed": true}},
      "records": [{"sample": 16384}, {"sample": 0}]
    }
  },
  "expected": {
    "samples_out": {
      "fields": {"result": {"width": 16, "signed": true}},
      "records": [{"result": 8192}, {"result": -4096}]
    }
  }
}
```

This abbreviated schema example is not the complete authored Single vector.
An authored Model Test writes a portable JSON document to
`$FLEXSOC_MODEL_ARTIFACTS/vectors/<case>-<seed>.json` after checking independent
expected results. Use exclusive creation to avoid duplicate exports. The Model
Task validates the schema and filename before publishing its overall result.
No RTL setup or backend import is required to author this data. An RTL scenario
reads it with `support.export.read_vectors`; the framework independently uses
`load_verified_vectors(run_dir, case, seed, runner="python")`, which requires
RECORDED/CLEAN/VERIFIED execution Evidence, overall PASS, the matching passing
case and runner exit, sealed summary and exact vector. It returns data and
all workspace-owned dependency files. `wire_records` converts already validated
signed codes to unsigned HDL bit patterns (for example -4096 in 16 bits is
0xF000); it does not accept or silently truncate invalid numerical values.

Single's `impulse_response` exports ten checked samples at seed 1. Multi's
`interpolation` exports twelve complex I/Q inputs and three checked output
symbols at seed 1. Other seeds are not implicitly generated. The authored RTL
and GLS scenarios using those vectors require the Model execution first.
Independent protocol-only scenarios do not gain that prerequisite. Explicit
handoff to a selected PPA workspace verifies identical Config and transfers
only the sealed closure, refusing conflicting files. See the [Single tutorial](../tutorials/02_single_clock_dsp.md)
and [Multi tutorial](../tutorials/03_multi_clock_dsp.md) for the corresponding
project intent. A passing test with the same name is not enough: the dashboard
must confirm that its recorded dependencies bind to the same vector.

<a name="8-independent-checks-for-other-project-types"></a>

## 📘 8. Independent checks for other project types

For the four-bit GPIO interrupt model, derive the expected result from
previous accepted pins `p`, current pins `c` and the four enable masks:

```text
rise = (~p & c) & rising_enable
fall = (p & ~c) & falling_enable
level = (c & high_enable) | (~c & low_enable)
irq = (rise | fall | level) & 0xF
```

With p=0, c=5, high enable=5, low enable=10 and both edge enables zero,
the result is 15. Check against the authored `interrupt_levels` case;
exercise masking, reset and the independent pin state as separate cases.

The Single example uses `FixedAdaptiveEqualizer` and `EqualizerConfig`;
Multi uses `FixedTiming` and `TimingConfig`. The authored `demo_model.py`
entry points delegate the numerical implementation to `dsp_model/`. Native
Python tests dispatch independent scenario `verify()` functions. C and
Octave use their own case catalogues and checked cross-language vectors.
The models advance on accepted samples, not on simulated RTL clock edges.

For Multi, linear interpolation between signed I/Q codes (-100, 200) and
(100, -200) at the Q20 midpoint gives (0, 0). Derive this using rational
arithmetic, then test negative halfway cases, extreme values and saturation.
Multi uses Q20 interpolation positions, complex Gardner error and bounded
PI correction; output count depends on the interpolated positions, rather
than a fixed one-output-per-input rule.

FIFO order, independent reset
sequencing, lost ADC samples and ready/valid stability require actual RTL
observations. For adaptive filtering or timing recovery, distinguish a known-answer test
from convergence measurements: specify stimulus, initial state, transient
window, seed and measurement definition. Transmitted truth symbols belong
only to the independent test oracle, not to the blind algorithm.

<a name="9-interpret-reports-and-diagnose-failures"></a>

## 🩺 9. Interpret reports and diagnose failures

Use `fx mtest --show` to identify failed or unexecuted cases and the native
runner exit, then inspect the per-runner stdout/stderr and the Python JUnit
where available. A missing executable, empty case list, invalid JUnit or
incorrect expectation is not repaired by accepting source hashes. A stale
result indicates a changed input/output or newly discovered source.

Re-run
only after the authored change has been reviewed. The offline explorer
provides testcase filtering, dataset plots and source/Evidence views; see
[report controls](#model-verification-explorer) and
[plotting guidelines](#engineering-numerical-plots) for the artifact
metadata and supported plots. Native C and `.m` logs do not imply that they
produced the Python plots. Characterization data and independent verification
results must remain distinct.

<a name="source-contract-and-references"></a>

## 🔗 Source contract and references

`tasks/design/model/model.py` owns model acceptance and source discovery. `tasks/dv/model/tests.py`, `scenarios.py`, `backends.py`
and `report.py` own the Model Tests lifecycle, native case observations and
review. Model export belongs to `tasks/dv/model/tests.py`; verified vector
import and transfer belong to `tasks/dv/rtl/functional/scenario.py`. These
paths are relative to `src/flexsoc/`.

- [pytest JUnit output](https://docs.pytest.org/en/stable/how-to/output.html)
- [GNU Octave command-line options](https://docs.octave.org/interpreter/Command-Line-Options.html)
- [Single numerical contract](../../tests/fixtures/single/spec/tds.md)
- [Multi numerical contract](../../tests/fixtures/multi/spec/tds.md)


<a name="engineering-numerical-plots"></a>

## 📘 Engineering numerical plots

Plots answer a specific engineering question. Do not select columns by ordinal
position, derive acceptance from rendered pixels, or infer physical units from a
name. Each authored scenario owns its measurements and the plot definition.

### Data and metadata

Write numeric results under `FLEXSOC_MODEL_ARTIFACTS/<dataset>/` during the
explicit Model Tests producer. Each dataset contains `vectors.csv` (header and
full finite numeric rows), `metrics.json` (measured metrics), and `plots.json`:

```json
{
  "schema": 1,
  "case": "blind_acquisition",
  "rows": 16384,
  "configuration": {"seed": 1, "window_samples": 256},
  "static_status": "GENERATED",
  "plots": [{
    "title": "Equalization convergence",
    "x": "sample",
    "x_label": "Sample index",
    "y_label": "MSE (normalized amplitude squared)",
    "kind": "line",
    "scale": "log",
    "series": [{"column": "mse_after", "label": "Equalized"}],
    "limits": [{"value": 0.0002, "label": "Final-tail MSE reference"}],
    "equal_axes": false,
    "image": "plot-01.svg"
  }]
}
```

This is an illustrative schema, not a result. The actual metadata refers to
columns that were recorded. `kind` is `line` or `scatter`; `scale` is the y-axis
scale (`linear` or `log`). `equal_axes` requests equal physical axis scaling
(e.g. I/Q constellation, not a time-versus-amplitude eye diagram). `image` is
optional and must refer to an actual recorded SVG in the same folder.

Threshold
lines are references: define separately whether they apply to each point, a
window, a tail statistic, or the complete dataset. Keep characterization
separate from acceptance. Every acceptance assertion uses full numerical data,
not the report preview.

### Presentation

- Use meaningful titles, quantity names and physical units on both axes.
- Identify measured, reference, floating-point and fixed-point series in the
  legend. Use a consistent blue/orange/green/purple palette and legible grid.
- Use dB for spectral magnitude; document the finite display floor. Exclude
  undefined phase or group delay at spectral nulls rather than inventing values.
- For convergence, state the averaging window, seed, channel, initial state and
  acceptance interval. Log plots omit nonpositive values rather than changing them.
- For fixed-point values, state whether the CSV holds integer codes or already
  scaled values. Q15 code / 32768 and Q16 code / 65536 are different contracts.
- Keep I/Q axes equally scaled. Distinguish eye samples from reconstructed
  continuous-time traces; retain the phase reference used for folding.
- Preserve full original CSV. Report previews may be bounded; do not silently
  downsample or interpolate the numerical oracle.

The Single and Multi fixture utilities generate SVGs with Matplotlib when it is
available. They still record full numerical data and plot metadata when it is
absent; `static_status` says so explicitly. The browser does not need Matplotlib.
The optional pin is in each DSP's `design/model/requirements.txt`. For example:

```bash
uv pip install --python .venv/bin/python -r tests/fixtures/single/design/model/requirements.txt
```

Or use the documented explicit uv runtime overlay for the model tests. FlexSoC
never installs plot dependencies implicitly and the global lockfile is unchanged.

### Reference walkthroughs

Single: inspect impulse response, magnitude, phase and group delay; trailing MSE,
coefficient/gradient histories, input power, CMA error, input/output waveform,
channel versus cascade response, fixed-minus-floating deviation, and the step
shift sweep. The sweep is characterization, not a convergence guarantee.

Multi: inspect the Gardner S-curve, residual timing error, applied versus
estimated frequency correction, recovered I/Q constellation, TED error,
fixed-minus-floating position and representative phase-folded ADC eye samples.
The latter uses known stimulus timing, not a measured RTL clock. All these
plots describe Model Tests; RTL internal state must come from actual RTL traces.

<a name="model-verification-explorer"></a>

## 🧮 Model Verification Explorer

The Explorer is a standalone offline HTML snapshot, built from existing Model
Tests results. It requires JavaScript in a local browser, but no HTTP server,
CDN or online resources. Report generation never executes a numerical model.

```bash
export FLEXSOC_WS="$RUN"
fx mtest --summary
fx mtest --show
fx mtest --report --open
fx mtest --report --json
```

The output is `dv/model/reports/index.html`, with independent report Evidence at
`.fx/evidence/dv/reports/model/`. Use `--ws "$RUN"` for an explicit workspace.
`--open` is a presentation action and requires `--report` without `--json`.

### Review workflow

1. Overview: check execution status, passed/failed counts, native runner exit
   codes and freshness. A report's `GENERATED` status is not a test PASS.
2. Tests: filter by case and result. Select the associated authored datasets.
   C and .m cases may only have recorded native logs; the browser does not
   fabricate their plots or claim that each plot was generated by every runner.
3. Signals: choose dataset and plot, toggle series, adjust the first/last row
   sliders or zoom with the mouse wheel. Hover over the chart to inspect a
   recorded row. Reset view, fullscreen and links to the original CSV and SVG
   support detailed review. Metrics and configuration remain visible beside data.
4. Sources: filter the hierarchical paths, inspect line-numbered previews and
   open original files. Current source is labeled as matching an executed hash
   only when verified. Source previews have a 64 KiB limit; no historical source
   reconstruction is implied. Specs are current unless independently recorded.
5. Evidence: inspect freshness, integrity, changed hashes and recorded artifact
   links. The report does not modify the execution summary or its Evidence.
6. Guide: the built-in guide repeats these controls, fixed-point interpretation,
   the Single and Multi walkthroughs, and the RTL verification handoff.

Dark and light themes are available. The file is a snapshot: regenerate after
another execution or source edit. Stale input with intact outputs remains a
historical result, not current qualification. Missing or altered execution
outputs cannot be used as verified measurements. Older workspaces without
explicit plot metadata retain artifact links but no guessed plots.

Limits: at most 20,000 rows per dataset; up to 16 MiB CSV per dataset and 64 MiB
of CSV inputs across the report. Skipped/truncated previews are explicit and
original verified artifact links remain accessible. The full vector determines
acceptance, not the embedded prefix. See [plotting guidelines](#engineering-numerical-plots).

### Single

Open `blind_acquisition` and select `python/blind_acquisition_1`. Review the
trailing MSE, tap evolution and fixed/float deviation. Read `equalizer.py` and
its filtering, estimation and adaptation components in Sources. Open the
channel response and step shift sweep separately; the sweep is characterization.

### Multi

Open `frequency_tracking`, choose `python/tracking_1_1_1000`, and compare
estimated frequency, applied offset, timing residual, TED and recovered I/Q.
Inspect `gardner_scurve` independently. Read `timing_recovery/recovery.py`, the
interpolator, detector, loop filter and NCO. The numerical model has no RTL clock
or CDC simulation; use the [RTL explorer](06_functional_verification.md#result-reports) for hardware data.

---

## 🎓 Check your understanding

1. Why must the oracle be independent of the implementation under test?
2. How do boundary values and quantization influence the choice of test vectors?

**➡️ Continue:** [Next reference chapter](04_rtl_design.md).

### Numerical vector implementation

The Model writer belongs to `tasks/dv/model/tests.py`. Portable schema-1/2
validation and exact wire encoding use the same pure format routines in
`templates/dv/rtl/functional/support/export.py`, which remains independent
of framework tasks. The
`flexsoc.tasks.dv.rtl.functional.scenario` reader verifies the sealed Model Test result and
returns its source closure; it does not duplicate numerical validation.
Authored Model tests write JSON directly under the selected runner
`vectors/` directory, without importing FlexSoC. The Model Tests Task validates
the portable file before recording the result; malformed vector exports prevent
a PASS even if the native test process succeeded. Local RTL support reads the
portable data without importing the backend. A standalone vector file by itself
is not Model Evidence. The authored Python Model test can also run directly
with native pytest: execute its actual test entry point from `design/model`,
with `FLEXSOC_MODEL_ARTIFACTS` pointing to an empty runner output directory.
When executing independently of FlexSoC, there is no Model seal or framework
PASS; use `mtest --run` to record the verified producer closure. Numerical
and exact output data use the same schema for standalone and framework runs.

Schema 2 retains the schema-1 configuration and exact input format. Expected
fields may additionally declare `fractional_bits`, `atol` and `rtol` alongside
`width` and `signed`. Their records contain finite mathematical references,
not quantized codes. The tolerance is in reference units and is nonnegative.
Exact fields keep the original two-key format. `StreamExpectation.from_vector`
converts exact fields and retains numerical references and their comparison
policy. `wire_records` intentionally rejects numerical expected streams.
The numerical format and independent oracle do not by themselves establish
Model PASS or RTL PASS. See the functional verification chapter for decoding
and comparison semantics.
