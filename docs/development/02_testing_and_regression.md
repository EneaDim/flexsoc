# 🧪 Test architecture

[📚 Documentation](../readme.md) · [📖 Development guide](readme.md)

*Tests · Native regression · Portability*

**🎯 At a glance.** Maintain reproducible acceptance tests without replacing native observations or weakening scope.

**🎓 Learning objectives.** Distinguish unit, integration and E2E; reproduce a locked environment; isolate workspace paths and identify the first failing engineering boundary.

## 🧭 In this chapter

- [🧭 Portability checklist](#portability-checklist-for-contributors)
- [📦 Clean native release regression](#clean-native-release-regression)
- [🏗️ ASIC IP workflow through post-implementation analysis](#asic-ip-workflow-through-post-implementation-analysis)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **Unit** | Focused stage or component behavior with minimal prerequisites. |
| **Integration** | Actual interactions between stages and native tools where required. |
| **E2E** | Complete public workflow and release contracts. |
| **Deployment verification** | Native environment integrity; not a substitute for application regressions. |

> [!IMPORTANT]
> Preserve the existing engineering contracts and stage ownership. See [AGENTS.md](../../AGENTS.md) for the permanent contributor rules.

A public stage contract starts at `FlexSoCCLI` or the installed `fx` executable:
CLI → API → LocalExecutor → Task → Result → rendering. Test actual outputs,
exit codes, artifacts, freshness, integrity and the absence of unwanted effects.

Unit is a focused stage lifecycle with its minimum technical prerequisites.
Integration exercises interactions across stages. E2E exercises complete
engineering workflows and release lifecycles through the installed entry point.
Pure domain/component tests remain appropriate for algorithmic invariants and
policy truth tables; controlled inputs are never evidence of native success.

No fake native executable, fake tool output or simulated passing stage is allowed
in a public contract test. Use real Python, GCC, Octave, RegGen, Slang, Verilator,
Cocotb and Formal tools when required. Use GNU Octave for `.m` regression cases;
MATLAB is not a regression prerequisite. Missing prerequisites produce explicit
SKIP; `--require-eda` turns any skip into a failing acceptance run.

Keep test directories aligned with the stage owner. Use `tests/support/cli.py`
for common command capture and `tests/support/paths.py` for repository paths;
no helper silently runs unrelated producers. Author or copy fixture inputs into
isolated temporary workspaces. Deduplicate only when actual inputs, behavior and
assertions are equivalent; parameterize distinct transports, profiles or cases.
The [test guide](../../tests/readme.md) contains the regression commands and
coverage map.


<a name="portability-checklist-for-contributors"></a>

## 🧭 Portability checklist for contributors

| Concern | Rule |
| --- | --- |
| Repository root | Resolve through the existing test support paths and project context, not a developer's home directory or `/workspace`. |
| Temporary directories | Use `tmp_path`; never infer the project by counting parent directories of an arbitrary fixture. |
| Tool discovery | Use the actual native tool resolution and accepted versions. |
| Dependencies | Synchronize the locked Python environment and acquire required pinned vendor inputs before the native campaign. |
| CI comparison | Reproduce the same commit, image digest, suite, and pytest options. A cancelled job is not a failed test. |

CI mounts the checked-out FlexSoC framework into the verified toolchain image, installs the locked Python project and executes native regressions. Use the actual workflow and recorded logs as the authoritative execution recipe; the container path is an execution detail, not a functional requirement.

<a name="clean-native-release-regression"></a>

## 📦 Clean native release regression

Use the pinned environment and the same reviewed application revision for the
whole campaign. The verified image is a toolchain qualification, not an
application regression result. See the [deployment guide](../../deploy/readme.md)
and [test suite](../../tests/readme.md). The existing numbered tutorials are the
manual engineering walkthroughs. This page provides the execution order and
acceptance boundaries, not another IP runner.

### 01 — Prepare the environment

From the repository root in WSL (adjust the technology paths for a container):

```bash
source .venv/bin/activate
uv sync --locked
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
export PDK_ROOT="$HOME/flexsoc-pdks"
export FLEXSOC_JOBS=2
export FLEXSOC_FORMAL_JOBS=1
unset FLEXSOC_WS FLEXSOC_ISOLATED
fx doctor --show
fx pdk --list
```

Doctor must identify the pinned tools. Check the actual platform and physical
views; installing a PDK catalogue is not sufficient. Make sure the pinned
RegGen, lowRISC IP, Ibex and PULP dependencies are materialized. Fetch only
missing dependencies via `fx vendor --fetch NAME`; never replace an existing
vendor directory to hide a mismatch. Check the firmware compiler, memory and
disk before expensive native runs.

### 02 — Clean old test workspaces explicitly

List the old runs first; do not delete the repository, IP libraries, installed
technology or vendor payloads. The following lists top-level directories in
the dedicated user test root. Remove only reviewed disposable directories;
symlinks and files are not included. Do not remove active jobs or saved
release libraries that must be retained.

```bash
ROOT="$HOME/flexsoc-workspaces"
mkdir -p "$ROOT"
find "$ROOT" -mindepth 1 -maxdepth 1 -type d -print
```

Create a separate campaign root after reviewing and cleaning old runs:

```bash
export CAMPAIGN=$(mktemp -d "$ROOT/release-XXXXXX")
mkdir -p "$CAMPAIGN/logs"
```

### 03 — Software and native integration gates

Run one group at a time; stop on unexpected failure. `pipefail` prevents a
successful `tee` from masking failure. The following requires zero skips.

```bash
(
    set -euo pipefail
    make lint 2>&1 | tee "$CAMPAIGN/logs/01-lint.log"
    python -m pytest -v -rs --require-eda tests/unit 2>&1 | tee "$CAMPAIGN/logs/02-unit.log"
    python -m pytest -v -rs --require-eda tests/integration 2>&1 | tee "$CAMPAIGN/logs/03-integration.log"
    make e2e PYTEST_ARGS="-rs --require-eda --durations=20" 2>&1 | tee "$CAMPAIGN/logs/04-e2e.log"
)
```

Alternatively, `make test` executes Unit, Integration and non-ASIC E2E
in order. It does not execute the full ASIC E2E workflows. Run
`make e2e-asic PYTEST_ARGS="-rs --require-eda --durations=20"` only after
these checks pass, or use `make test-all` for the complete ordered campaign.

The Make targets capture test output, keep failure tracebacks compact and
report the 20 slowest tests by default. Failed tests retain their captured
output. Use `PYTEST_ARGS="-s"` for live output during focused debugging, or
`make e2e PYTEST_ARGS="--lf --lfnf=none --require-eda"` to investigate cached
failures without repeating successful E2E tests. Retain the full campaign log
and rerun the complete selection for final acceptance.

Do not treat skipped tests, timeouts, an aggregate runner exit status or
example report values as native qualification. Retain failing logs and fix the
specific prerequisite or product defect before resuming the acceptance group.

### 04 — IP lifecycle and portable workloads

Follow the [Ethernet tutorial](../tutorials/01_ethernet.md) for L1/L2 and release
round-trip. Use the Single and Multi tutorials for the complete Model/RTL
flows, including coverage and explicit engineering review. The runner's
`--flow full` continues from its L1 restored workspace; read the actual path
printed by the runner. Do not auto-accept CDC/RDC reviews to publish L2.

```bash
python scripts/run_ip_flow.py --profile gpio --flow full --itf tlul \
    --formal --jobs 2 --run "$CAMPAIGN/gpio"
python scripts/run_ip_flow.py --profile single --flow full --itf tlul \
    --formal --jobs 2 --run "$CAMPAIGN/single-l2"
python scripts/run_ip_flow.py --profile multi --flow full --itf tlul \
    --formal --jobs 2 --run "$CAMPAIGN/multi-l2"
```

For Single, require a verified replay of `impulse_response`; for Multi,
`interpolation`. These consume the corresponding seed-1 Python export. Model,
RTL and GLS executions retain independent results. See the [Single tutorial](../tutorials/02_single_clock_dsp.md)
and [Multi tutorial](../tutorials/03_multi_clock_dsp.md) for the numerical and
hardware-specific checks. Publish L2 only after resolving all required gates.

### 05 — ASIC baseline and scoped releases

Start with a fixed Single SKY130 run to compare to the historical area8
measurements in the engineering plan. Verify the actual accepted clock,
settings and tool revisions before interpreting a performance difference.
The following uses area8 deliberately for that comparison, not as the general
default. Use a new run for each different physical or synthesis policy.

```bash
export FLEXSOC_WS="$CAMPAIGN/single-asic"
python scripts/run_ip_flow.py --profile single --flow asic --itf tlul \
    --pdk sky130 --period-ns 20 --test impulse_response --syn-profile area8 \
    --syn-strategy logical --jobs 2 --skip-eqy --stop-after post_syn --run "$FLEXSOC_WS"
fx config --itf tlul --test impulse_response --stage post_syn
fx qualify --run --level L3
fx package --save --library "$CAMPAIGN/l3_library"
fx report --view
```

Do not continue if a mandatory L3 gate fails. Inspect GLS runtime and VCD
annotation, STA, signed Liberty contributions and Fusion before the physical
run. Run the same command without the post-SYN stop point, preserving settings:

```bash
python scripts/run_ip_flow.py --profile single --flow asic --itf tlul \
    --pdk sky130 --period-ns 20 --test impulse_response --syn-profile area8 \
    --syn-strategy logical --jobs 2 --skip-eqy --run "$FLEXSOC_WS"
fx config --stage post_impl
fx impl --show
fx signoff --show
fx qualify --run --level L4
fx package --save --library "$CAMPAIGN/l4_library"
fx report --view
```

L4 requires verified physical checkpoints, zero measured routing DRC and
overflow, independent setup and hold PASS, and the same workload closure.
It is not L5 foundry signoff. The cross-abstraction report must identify
verified replay at each abstraction. The runner remains PARTIAL when EQY is
explicitly deferred; the scoped policy can still qualify L3/L4. The automated
native scoped release test additionally exercises save/load integrity:

```bash
python -m pytest -v -rs -s --require-eda \
    tests/e2e/ip/asic/test_asic_workflow.py::test_native_scoped_asic_release
```

The latter runs a separate Nangate45 case; it is not a SKY130 comparison.
The existing native EQY matrix remains enabled in the full regression.

### 06 — PPA, physical and activity experiments

Use [PPA exploration](../reference/08_technology_and_synthesis.md#ppa) in a separate source workspace.
The complete 18-profile comparison is vectorless; do not combine workload
VCD power with vectorless Pareto data. Explicitly select a feasible trial and
transfer the sealed Model closure to that trial only.

Measure GLS profiles and
annotation coverage before proposing any cache or new defaults. Vary one
physical parameter at a time, retaining routing DRC and timing gates. The
engineering plan records the baseline, outstanding experiments and limitations.

### 07 — System and release gates

Run the [processorless](../tutorials/04_processorless_soc.md) and
[processor-based](../tutorials/05_processor_soc.md) tutorial flows. Ibex requires
native RV32 firmware generation and actual boot/scoreboard evidence, not just
an ELF header check. Run the full suites in the final aligned checkout:

```bash
(
    set -euo pipefail
    python -m pytest -v -rs -s --require-eda tests/e2e/ip 2>&1 | tee "$CAMPAIGN/logs/04-ip.log"
    python -m pytest -v -rs -s --require-eda tests/e2e/soc 2>&1 | tee "$CAMPAIGN/logs/05-soc.log"
    python -m pytest -v -rs -s --require-eda tests/e2e/workflows 2>&1 | tee "$CAMPAIGN/logs/06-workflows.log"
)
```

Do not waive failures in the full EQY regression because an independently
scoped qualification allows absent EQY. Record every PASS/FAIL/SKIPPED/TIMEOUT
or NOT_RUN. Merge application and deployment changes deliberately, verify the
main workflow publishes the exact native-verified OCI digest and freezes the
image lock, then require application CI on that immutable image. Report actual
native tutorial results, package integrity and outstanding engineering reviews.

<a name="asic-ip-workflow-through-post-implementation-analysis"></a>

## 🏗️ ASIC IP workflow through post-implementation analysis

Use the existing authored IP fixtures. Start with `single`, then `multi`,
`fsm`, `uart`, and `ethernet`. This technical E2E is separate from L2 review and explicit L3/L4 qualification.
It stops before L5 foundry physical signoff.

### Run and inspect

Activate the pinned environment and set `ORFS_ROOT` to the installed ORFS
checkout (the container default is `/opt/flexsoc/toolchain/share/orfs`).
The selected technology must contain the actual platform and physical views.
See [PDK selection and relocation](../reference/08_technology_and_synthesis.md#pdk).

```bash
source .venv/bin/activate
fx doctor --show
fx pdk --list
yosys -p 'slang_version; help read_slang'
python scripts/run_ip_flow.py -h
RUN="$HOME/flexsoc-workspaces/single-asic"
python scripts/run_ip_flow.py --profile single --flow asic --pdk nangate45 --itf tlul --run "$RUN"
```

The runner creates a fresh workspace, exercises L1, prepares RTL, SDC and DV,
executes the chosen RTL workload, sets up and accepts the selected PDK in a
new selection, then invokes all four ASIC phases through
`fx`. The runner invokes `sta`, `power_estimate`, `gls`, `power_analysis`,
`fusion`, and `eqy` as separate commands, then `impl` and the same analyses
for `post_impl`. The default GLS workload is `smoke`; `--test` explicitly
selects another workload. For initial bring-up, `--skip-eqy` explicitly defers
both EQY stages (no setup, validation or execution). The selected stages must
still succeed; the runner exits zero only for successful selected work and
records `PARTIAL` plus `deferred_analyses` in its workflow summary. Existing
EQY evidence is left untouched; no proof is claimed or waived. Omit the option
when ready to execute the proofs using the same workspace and `--reuse`.
Independent analyses continue after a failure, and Implementation can proceed
with a valid mapped netlist even when post-synthesis signoff fails. The final
runner exit is nonzero if any signoff failed. It does not waive L2 structural reviews or qualify L3/L4. Inspect the
workspace and its `.fx/workflow_summary.json` even if an operation fails.

```bash
fx pdk --show --ws "$RUN" --json
fx syn --show --ws "$RUN" --itf tlul --json
fx signoff --show --ws "$RUN" --stage post_syn --itf tlul --json
fx impl --show --ws "$RUN" --itf tlul --json
fx signoff --show --ws "$RUN" --stage post_impl --itf tlul --json
```

Use the reported artifact paths to inspect the mapped and routed netlists,
ODB, SPEF, timing reports, optional SDF, GLS VCD and power reports. The reports are
native measurements, not fixed expected values. Open the VCD in a waveform
viewer and inspect the same workload on both netlists.

### Resume after a failure

Inspect the failed stage log, correct its authored inputs if needed and run
its explicit validation. Invoke the same runner command with the same workspace
and workload. Successful current stage/analysis records are reused. Existing
PDK settings are never overwritten or implicitly revalidated.

For an older
workspace, follow the explicit migration in the [PDK guide](../reference/08_technology_and_synthesis.md#pdk). For a
failure before RTL/DV prerequisites were accepted, complete those stages using
the public CLI first. The runner does not reauthor an existing workspace.
The [stage guides](../reference/08_technology_and_synthesis.md#syn) describe recovery and outputs.

### Migrate an existing ASIC workspace

The public command names now also name the workspace directories: `syn/` and
`impl/`. Keep all old outputs and evidence intact; copy only authored settings
into the new paths and validate explicitly. For example, from a PDK-enabled
single-clock workspace:

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/single-asic"
mkdir -p "$FLEXSOC_WS/syn/tlul"
cp -n "$FLEXSOC_WS/synthesis/tlul/settings.json" "$FLEXSOC_WS/syn/tlul/settings.json"
fx syn --validate --itf tlul
```

If an old `implementation/tlul/settings.json` exists, copy it similarly to
`impl/tlul/settings.json` and validate with `fx impl --validate --itf tlul`.
The old aggregate Signoff settings remain untouched. Review custom values
and copy them to the new independent settings where appropriate. The runner
creates missing analysis settings with bounded defaults, including EQY depth 5.
Do not move or relabel recorded netlists or evidence; one synthesis rerun is
necessary because producer and template identities changed. L1/L2 and PDK
need not be recreated for the existing single-clock workspace.

For manual debugging, invoke each command explicitly:

```bash
for cmd in sta power_estimate gls power_analysis fusion eqy; do
    fx "$cmd" --setup --stage post_syn --itf tlul
    fx "$cmd" --validate --stage post_syn --itf tlul
    fx "$cmd" --run --reuse --stage post_syn --itf tlul
done
```

For existing FSM or Ethernet workspaces that predate `smoke.py`, copy the
new authored smoke Scenario if desired and explicitly revalidate RTL DV,
or use the previously accepted named workload.

### Native regression

```bash
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic -k "single and nangate45"
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic
```

The test checks actual outputs, proof and scoreboard results, timing status,
activity annotation, fusion matches and unchanged evidence on repeat execution.
No missing native tool counts as a pass. The native test does not implicitly attest or package L3/L4. SDF simulation,
foundry signoff and system-level implementation remain outside this revision.

The single- and multi-clock cases select SKY130 HD and IHP SG13G2. Run
these first, followed by Nangate45. The full pytest E2E still requires EQY.
For a staged technical bring-up without EQY, use separate workspaces per
profile and technology:

```bash
python scripts/run_ip_flow.py --profile single --flow asic --pdk sky130 --itf tlul --skip-eqy --run "$HOME/flexsoc-workspaces/single-sky130"
python scripts/run_ip_flow.py --profile multi --flow asic --pdk sky130 --itf tlul --skip-eqy --run "$HOME/flexsoc-workspaces/multi-sky130"
```

For full native regression (including EQY):

```bash
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic -k sky130
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic -k ihp
```
GF180MCU and ASAP7 remain catalogue-only; the test does not silently substitute
another technology if views are missing.

### Resource budget and physical exploration

A new ASIC workspace can explicitly select a physical policy and synthesis
strategy without hardcoding any IP or modifying the installed PDK:

```bash
python scripts/run_ip_flow.py --profile single --flow asic --pdk sky130 \
  --itf tlul --skip-eqy --jobs 4 --core-utilization 40 --place-density 0.58 \
  --routing-layer-adjustment 0.15 --routing-iterations 50 \
  --syn-strategy logical --syn-profile delay1 --run "$RUN"
```

`--jobs` sets `FLEXSOC_JOBS` for public CLI subprocesses. Native simulation
Make builds use `-jN`; new physical settings and optional electrical synthesis
repair use the same CPU budget. The default is two workers, limited by local
CPU affinity. Formal proof concurrency is independently controlled by
`FLEXSOC_FORMAL_JOBS` (default one). CPU affinity is not a memory guarantee;
choose worker counts according to available RAM. Yosys/ABC and individual
OpenSTA analyses are not made artificially concurrent. The workflow does not
run multiple mutating public Tasks concurrently in one Evidence workspace.

GLS uses Cocotb 2.1's actual Verilator executable and results-file targets as
separate compilation and simulation phases. Both logs are retained. Current
passing GLS results can be reused with `--reuse`; a cross-workload compiled
binary cache is not introduced. The requested synthesis/physical settings are
written only when the stage is first scaffolded.

An incompatible request for
an existing workspace is rejected instead of silently changing its settings.
The original workspace can be kept for comparison. Automatic candidate
selection and formal L3/L4 release qualification are not provided by this
engineering bring-up runner.


### Explicit L3/L4 decisions

After the selected run succeeds, evaluate each applicable scope separately.
Do not use the aggregate runner status as a substitute for qualification.

```bash
export FLEXSOC_WS="$RUN"
fx qualify --run --level L3 --itf tlul --test smoke
fx qualify --show --level L3 --itf tlul --test smoke
fx qualify --run --level L4 --itf tlul --test smoke
fx qualify --show --level L4 --itf tlul --test smoke
```

L4 requires completed physical implementation and passing independent
post-IMPL analyses. If the runner stopped at post-SYN, only evaluate L3.
See [qualification](../reference/12_trace_qualification_release_and_reporting.md#qualification) and [package](../reference/12_trace_qualification_release_and_reporting.md#package)
for required gates, workload scope and distinct release libraries.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why should a test avoid assuming a particular depth of pytest temporary paths?
2. How can a skipped native dependency obscure a release regression?
3. How do you reproduce a failed CI node without editing the test or rebuilding the toolchain?

[↑ Return to the chapter index](readme.md)
