<a name="02--single-clock-dsp--fixed-point-adaptive-fir-equalization"></a>

# 📐 02 — Single-clock DSP — fixed-point adaptive FIR equalization

[📚 Documentation](../readme.md) · [🎓 Tutorials](readme.md) · [📖 Engineering reference](../reference/readme.md)

*Fixed-point DSP · RTL · ASIC exploration*

## 🎯 Laboratory overview

| Learning profile | Details |
| --- | --- |
| Difficulty | Intermediate / advanced |
| Engineering focus | Constant-modulus adaptive FIR equalization, numerical verification and implementation trade-offs. |
| Preparation | [Installation](../01_installation.md) · [Workspace and Config](../03_workspace.md) |
| Evidence to retain | Authored inputs, native observations, reports and scoped decisions where applicable. |

**🎓 Learning objectives**

- Derive the fixed-point arithmetic and distinguish rounding, saturation and adaptation.
- Compare Python, C, Octave and RTL under an independent oracle.
- Replay a verified workload on a mapped/implemented netlist; compare PPA candidates under compatible constraints.

> [!IMPORTANT]
> Use a fresh workspace and follow the selected variant only. Keep the fixture read-only and stop on unexpected results. The lab describes an engineering exercise, not a guarantee of qualification.

> [!TIP]
> The command blocks are written for an activated Bash environment. In Docker, follow [Installation](../01_installation.md) to synchronize and activate the container-specific environment first; omit native `source .venv/bin/activate` lines if that environment is already active. For GUI actions in a headless container, use the generated report or waveform on the host. Do not treat a viewer launch failure as a passing or failing technical check.

## 🧭 Laboratory checkpoints

| Boundary | Review before continuing |
| --- | --- |
| **1–4 · Algorithm** | Independent models, numeric checks, Trace and L1 decision. |
| **5–8 · RTL** | CSR, elaboration, verification and scoped L2 decision. |
| **9–10 · Reuse** | Save/restore and review a qualified IP snapshot. |
| **ASIC continuation · L3/L4** | Selected netlist, matching workload, native timing/power and physical outputs; assess the explicit policy. |
| **PPA experiment** | Compare only compatible, complete candidates; retain unsuccessful attempts too. |

Use the [Single fixture](../../tests/fixtures/single/README.md) and
[TDS](../../tests/fixtures/single/spec/tds.md). Use TL-UL for the initial experiment and ASIC continuation; verify each additional transport before claiming an aggregate release. The configured IP identity is
`demo/1.0.0`; keep it in a different private library from Multi, which uses the
same identity. This project uses Python, C and GNU Octave to model a real
sample constant-modulus adaptive equalizer; no known transmitted symbols are
used inside the algorithm.



<a name="contents"></a>

## 🧭 Contents

1. [Environment and Config](#1-environment-and-config)
2. [Establish the specification and allocations](#2-establish-the-specification-and-allocations)
3. [Implement an independent functional model and its tests](#3-implement-an-independent-functional-model-and-its-tests)
4. [Trace, qualify and checkpoint L1](#4-trace-qualify-and-checkpoint-l1)
5. [Design the register contract and RTL microarchitecture](#5-design-the-register-contract-and-rtl-microarchitecture)
6. [Elaborate, constrain and inspect every selected interface](#6-elaborate-constrain-and-inspect-every-selected-interface)
7. [Build the verification boundary and run authored scenarios](#7-build-the-verification-boundary-and-run-authored-scenarios)
8. [Formal verification and L2 decision](#8-formal-verification-and-l2-decision)
9. [Publish a private release and prove it is reusable](#9-publish-a-private-release-and-prove-it-is-reusable)
10. [Engineering handover](#10-engineering-handover)

[ASIC continuation through L4](#asic-continuation-from-one-verified-vector-to-l4) · [PPA exploration](#ppa-exploration-as-a-separate-experiment)

<a name="mathematical-contract"></a>

## 🧠 Mathematical contract

> **🔎 Engineering checkpoint.** Work the unity-tap impulse case by hand before inspecting the model. Record the expected integer output and why adaptation order matters.

The FIR operates on a delay line and a tap vector. For accepted sample n,
compute the output with the **old** coefficients before calculating the
adaptation gradient.

The ideal real-valued criterion is `y*(R-y*y)`; the TDS
defines the exact integer shifts, ties-to-even rounding and saturation for
every step. The power estimator gates adaptation, the gradient IIR filters
updates and the coefficient bank is committed for the next accepted sample.

```mermaid
flowchart LR
    X[Sample] --> D[Delay line]
    D --> F[FIR MAC and quantize]
    F --> Y[Output]
    F --> G[CMA error and gradient]
    D --> G
    X --> P[Power estimator]
    P --> G
    G --> I[Gradient IIR]
    I --> U[Coefficient update]
    U --> F
```

Read TDS-001 and TDS-002. Derive a simple impulse case: with one unity tap
encoded as `2^16`, other taps zero and input code 16384, the output code is
16384 before adaptation. Check negative ties, saturation and disabled
adaptation independently. Floating-point convergence alone cannot establish
bit-exact correctness. Known symbols may be test oracles for error statistics,
not an input to blind adaptation.

### Numeric representation and acceptance

| Quantity | Format |
| --- | --- |
| Sample / output | signed 16-bit, 15 fractional bits |
| Tap | signed 18-bit, 16 fractional bits |
| FIR product / accumulator | signed 34 / 40-bit, 31 fractional bits |
| Energy / gradient | Q30; use the TDS for individual storage widths |

An exact product is accumulated before rounding. Saturation is different from
wrap; ties-to-even applies to both signs. The fixture compares 1,024 authored
sample/output/tap vectors across Python, C and Octave.

The blind acquisition
experiment uses seeds 1, 7 and 23 with 16,384 samples each and evaluates the
last 1,024: MSE below 0.0002, improvement ratio above 100 and fixed/float RMS
deviation below 0.001; completed updates must exceed 16,000 across each run.
These are specified acceptance thresholds, not newly measured results.



<a name="1-environment-and-config"></a>

## ⚙️ 1. Environment and Config

Start at the repository root in an activated Bash shell. Choose a new private lab if the proposed directory exists. Configure project identity only; hardware intent is introduced in section 5.

```bash
source .venv/bin/activate
PROFILE=single
TOP=demo
VERSION=1.0.0
SCOPE=tlul
REPO="$PWD"
FIXTURE="$REPO/tests/fixtures/$PROFILE"
LAB="$REPO/workspace/manual-$PROFILE"
RUN="$LAB/authored"
L1_LIB="$LAB/l1_library"
L2_LIB="$LAB/l2_library"
INTERFACES=("$SCOPE")
fx doctor --show
fx config --init --name "$TOP" --version "$VERSION" --ws "$RUN"
cd "$RUN"
fx config --validate
fx config --show
```

Choose a new `LAB` if that path already exists; initialization must not replace
existing work. Use the same shell for the absolute fixture and
release paths. For an aggregate release, set `SCOPE=all` and
`INTERFACES=(reg_iface tlul axi_lite)` rather than treating `all`
as a physical interface. This is a manual session: use remembered preferences
and explicit overrides where scope changes, not `--isolated`. Use Vim if
manual editing is needed. Stop on any unexpected status. At L1 there is no
need to declare clock periods, resets or RTL ports.

<a name="2-establish-the-specification-and-allocations"></a>

## 📐 2. Establish the specification and allocations

```bash
fx spec --setup
cat "$RUN/spec/tds.md"
cp -a "$FIXTURE/spec/." "$RUN/spec/"
fx spec --validate
fx spec --show
```

Read CDS, TDS, requirements and testplan in that order. Draw a block diagram,
identify interfaces and exceptions, select numerical representation and define
observable acceptance criteria. A Testplan item allocates a requirement to a
model or RTL case or an existing L2 gate; it is not an observed result.

Select
one requirement from this tutorial and follow it into a test source.
Do not confuse an implementation detail with a measurable requirement. See
[Specification tutorial](../reference/02_specification.md#specification).

<a name="3-implement-an-independent-functional-model-and-its-tests"></a>

## 🧠 3. Implement an independent functional model and its tests

**Setup → Edit → Validate → Show — Model**

```bash
fx model --setup --lang python
fx model --setup --lang c
fx model --setup --lang octave
cp -a "$FIXTURE/design/model/." "$RUN/design/model/"
fx model --validate
fx model --show
```

**Setup → Edit → Validate → Run → Show — Model Tests**

```bash
fx mtest --setup --lang python
fx mtest --setup --lang c
fx mtest --setup --lang octave
cp -a "$FIXTURE/dv/model/." "$RUN/dv/model/"
fx mtest --validate
fx mtest --run
fx mtest --show
fx mtest --report
fx mtest --view
```

The Model defines logical state transitions or numerical transformations;
verify it using independent known-answer vectors, boundary conditions and
stateful sequences. Keep algorithm controls separate from CSR encodings and
RTL timing. The model may specify sample-count semantics where required, but
it is not a bus transaction model.

For C and Octave compare the quantization,
reset and arithmetic conventions against Python, not floating-point agreement
alone. The native runners must all produce the intended case outcomes.
Inspect `dv/model/results/` and the recorded result. Report generation never
reruns the model. The [Model tutorial](../reference/03_model_and_model_tests.md#reference-model) explains
how to construct and test a numerical oracle.

### Model and RTL allocation

Inspect all three real language runners.
Read the model hierarchy and cross-language scenarios. Ensure sample ordering,
rounding at each operation and state update are the same across languages.
Read the Testplan for requirements that are algorithmic versus those allocated
to the hardware interface. Model parameters are logical algorithm controls;
CSR programming and RTL parameter overrides are separate namespaces.

Inspect the authored folded core and its arithmetic
modules. One accepted sample can consume many cycles while arithmetic is
shared; backpressure and input-ready behavior are thus part of the RTL
contract rather than the numerical model. Follow the [scenario authoring lab](../reference/06_functional_verification.md#complete-authored-scenario-example)
for the actual sample binding, scoreboard and control sequence. It uses
ready/valid transfers and raw unsigned payload codes. For the seed-1
`impulse_response` scenario, the Model Test exports the ten independently
checked inputs and outputs, and the RTL/GLS consumers use that verified
vector. Run Python Model Tests before accepting the RTL catalogue. Other
scenarios retain their authored numerical predictions. Exercise stalls, reset and coefficient snapshots;
check that one accepted input causes one ordered output and that the observed
results agree numerically. A fixed-latency assumption must not substitute for
observed valid/ready transfers.



<a name="4-trace-qualify-and-checkpoint-l1"></a>

## 🛡️ 4. Trace, qualify and checkpoint L1

> **🔎 Engineering checkpoint.** Keep numeric observations and the scoped L1 decision together; inspect any failing runner before proceeding.

Evidence lists only discovered records and seals, not future RTL or ASIC
stages. Qualification checks the required records for the selected level.

```bash
fx trace --run --level L1
fx trace --show --level L1
fx evidence --summary
fx qualify --run --level L1 --itf "$SCOPE"
fx qualify --show --level L1 --itf "$SCOPE"
fx package --save --level L1 --itf "$SCOPE" --library "$L1_LIB"
RESTORED="$LAB/l1_restored"
fx package --load "$L1_LIB/$TOP/$VERSION" --ws "$RESTORED" \
    --level L1 --itf "$SCOPE"
cd "$RESTORED"
RUN="$RESTORED"
fx qualify --show --level L1 --itf "$SCOPE"
```

Trace L1 shows only L1 Model allocations and counts their current coverage.
RTL declarations are optional at this point; no RTL tests are executed.

Require `QUALIFIED` before saving and after loading. The L1 package isolates
functional engineering inputs and observed results. Keep the L1 and L2
libraries separate, since both use the same name/version path. **All remaining
steps operate on the L1-restored workspace.** This is an actual continuation,
not a second L1 workspace initialization. See [Qualification and reuse](../reference/12_trace_qualification_release_and_reporting.md#qualification).

<a name="5-design-the-register-contract-and-rtl-microarchitecture"></a>

## 🏗️ 5. Design the register contract and RTL microarchitecture

**Hardware intent — Edit → Validate → Show.** In this fixture-based lab copy
only the authored hardware configuration now. In a real project declare
clocks and resets with `fx config --clock DOMAIN PORT` and
`fx config --reset DOMAIN PORT low` (or `high`), set periods with
`fx config --period DOMAIN NS`, and declare known pairwise relationships with
`fx config --async DOMAIN DOMAIN` or `fx config --sync DOMAIN DOMAIN`.
The existing JSON remains editable for CSR banks and stream bindings.

```bash
cp "$FIXTURE/config/settings.json" "$RUN/.fx/settings.json"
```

The fixture defines the Single Clock DSP timing intent; use the public option to set it explicitly:

```bash
fx config --period main 20
```

Review and accept the current hardware intent:

```bash
fx config --show
fx config --validate
fx qualify --run --level L1 --itf "$SCOPE"
fx qualify --show --level L1 --itf "$SCOPE"
fx config --itf "$SCOPE"
```

20 ns is the authored DSP target, not a measured limit. Config Evidence currently covers
all settings bytes; accepting the hardware settings requires a new L1
attestation for the restored workspace.

Spec/Model/Model Tests do not need
reruns merely because hardware settings were added when their Evidence is
still CLEAN/VERIFIED. If any gate is stale, investigate and repeat only the
necessary stage operations. The sealed L1 checkpoint remains unchanged.

**CSR and RTL — Setup → Edit → Validate → Produce → Show**

```bash
fx csr --setup
cp -a "$FIXTURE/design/rtl/csr/." "$RUN/design/rtl/csr/"
fx csr --validate
fx csr --rtl
fx csr --sw
fx csr --doc
fx csr --export
fx csr --py
fx csr --show
fx rtl --setup
cp -a "$FIXTURE/design/rtl/core/." "$RUN/design/rtl/core/"
fx rtl --validate
fx rtl --show
```

HJSON fixes the software-visible register map and field access; RegGen produces
register RTL and collateral. Inspect offsets, widths, access modes, reset values,
write strobes, status updates and software drivers. The core connects local
register structures to state machines and datapaths; it does not depend on a
specific CSR transport.

Separate combinational next-state, sequential updates,
clock/reset ownership and handshake semantics. Evaluate widths, overflow,
latency, storage and backpressure before accepting the source. Generated tops
bind actual core ports to transport wrappers; never hand-copy generated
register RTL to a second source of truth. See [CSR and RTL tutorial](../reference/04_rtl_design.md#rtl-design).

<a name="6-elaborate-constrain-and-inspect-every-selected-interface"></a>

## 📐 6. Elaborate, constrain and inspect every selected interface

```bash
itf="${INTERFACES[0]}"
fx config --itf "$itf"
fx rtl --top
fx flist --setup
fx flist --run
fx flist --validate
fx graph --run
fx graph --validate
fx graph --show
```

Review Graph clock/reset candidates and diagnostics before proceeding. If a
primary clock or unambiguous reset association is absent, use
`fx config --discover tlul` (or the selected physical interface), inspect
and complete the authored intent, then validate Config, renew L1 qualification
and refresh affected RTL, Filelist and Graph results. Do not copy inferred
frequencies or assume asynchronous relationships. With a complete reviewed
fixture there is no need to run discovery. SDC leaves unknown pairs timed.

```bash
fx sdc --run
fx sdc --show
# Review the generated SDC; edit with Vim if needed before acceptance.
fx sdc --validate
fx lint --run --tool slang
fx lint --validate
SDC="design/rtl/interfaces/$itf/sdc/demo.sdc"
fx cdc --run --itf "$itf" --sdc "$SDC"
fx cdc --validate --itf "$itf"
fx rdc --run --itf "$itf" --sdc "$SDC"
fx rdc --validate --itf "$itf"
```

Inspect actual Slang source closure and hierarchy. Verify configured clocks
against elaborated input ports and reset guards; review generated SDC clock
and I/O assumptions. Lint success does not imply absence of warnings. CDC/RDC
`REVIEW` is not technical PASS or automatic closure. A genuine failure must
be fixed and the affected producers rerun. In the next block set `itf` to one
of the selected interfaces and repeat the inspection for each.

```bash
itf="${INTERFACES[0]}"
fx flist --show --itf "$itf"
fx graph --show --itf "$itf"
fx sdc --show --itf "$itf"
fx lint --show --tool slang --itf "$itf"
fx cdc --show --itf "$itf"
fx rdc --show --itf "$itf"
```

### Inspect pre-scan DFT independently

CDC, RDC and DFT consume the same persisted Slang Graph (`graph.json` and
`ast.json.gz`). The selected SDC is a separate, explicit intent input; none
of these stages regenerates Graph or executes another analysis. Review the
clock/reset roots, crossing endpoints, rule findings, timing-exception audit
and residual obligations before drawing conclusions. A timing exception is
not a CDC/RDC waiver.

```bash
fx dft --run --itf "$itf" --sdc "$SDC"
fx dft --validate --itf "$itf"
fx dft --show --itf "$itf"
fx dft --summary --itf "$itf"
```

This first screening deliberately uses the accepted functional SDC. The lab
has not established a scan-shift mode; a REVIEW for unresolved shift controls,
reset inactivity or multiple partitions is a valid engineering observation.
A technical FAIL must be diagnosed, not waived. If the run reports a nonzero
exit, inspect `--show` separately. Do not copy illustrative mode assumptions
into the functional SDC to make DFT pass. A genuine shift experiment requires
its own workspace-local `<top>.sdc` with justified stable controls. DFT PASS
covers only the implemented pre-scan structural checks, not scan insertion,
ATPG or fault coverage. DFT is optional for L2 unless explicitly allocated by
the Testplan; an allocated gate also needs current, verified, review-closed
Evidence. See [DFT screening and review](../reference/05_structural_verification.md#independent-rtl-dft-screening).

For a separate **illustrative shift-mode screen**, assume the Single fixture's
primary `clk_i` can be externally driven at 20 ns and its active-low `rst_ni`
can be held inactive. These are explicit experimental assumptions, not an
existing scan architecture. Keep the accepted functional constraints intact:

```bash
(
    set -euo pipefail
    SHIFT_DIR="design/rtl/interfaces/$itf/sdc/shift"
    mkdir -p "$SHIFT_DIR"
    test ! -e "$SHIFT_DIR/demo.sdc"
    cat > "$SHIFT_DIR/demo.sdc" <<'SDC'
# Illustrative pre-scan shift-mode assumptions for the Single fixture.
create_clock -name clk_i -period 20 [get_ports clk_i]
set_case_analysis 1 [get_ports rst_ni]
SDC
    fx dft --run --itf "$itf" --sdc "$SHIFT_DIR/demo.sdc"
)
fx dft --show --itf "$itf"
fx dft --summary --itf "$itf"
```

The second DFT run records this mode instead of the previous screening for the
selected interface. Inspect the observed partitions and reset/gate findings;
this is not a proof of scan readiness. The functional CDC/RDC results are
unchanged. Keep the shift file only as a documented experiment; do not allocate
it as a qualification gate without engineering approval.

For an aggregate release, repeat section 6 for every physical interface in
`INTERFACES`, selecting each via `fx config --itf` before the commands.

Review every eligible finding or obligation using its actual identity and
source trace. Record a justified decision only for a reviewed target; see
[Structural verification](../reference/05_structural_verification.md#engineering-review-closure) for the
review procedure. Do not use a generic acceptance to hide unresolved design
errors. A current closure is required on every selected interface before L2.

<a name="7-build-the-verification-boundary-and-run-authored-scenarios"></a>

## 🔬 7. Build the verification boundary and run authored scenarios

```bash
fx config --itf "${INTERFACES[0]}"
fx tb --setup
fx tb --validate
fx rtest --setup
# Only remove the untouched generic starter in this new lab.
rm "$RUN/dv/rtl/functional/scenarios/functional.py"
cp -a "$FIXTURE/dv/rtl/functional/." "$RUN/dv/rtl/functional/"
fx rtest --validate
fx rtest --show --interfaces
fx rtest --list
```

### Inspect the autonomous verification workspace

```bash
FUNCTIONAL="$PWD/dv/rtl/functional"
ls "$FUNCTIONAL/support"
find "$FUNCTIONAL/scenarios" -name '*.py' -print
ls "$FUNCTIONAL/interfaces/$itf/tb/cocotb"
```

The generated SystemVerilog wrapper, Python testbench and Makefile bind the
actual DUT ports from Graph. The authored `scenarios/` contain configuration,
stimulus, independent expected results, the functional sequence and final
checks. The sibling `support/` contains `drivers.py` (CSR, streams and monitors),
`runtime.py` (clock/reset and execution), `scenario.py` (the data contract and
loader), `scoreboard.py` (exact or numerical checking), `export.py` (portable
vectors and observed results), and `__init__.py`. These files come from the
canonical templates, not a second backend. Do not import `flexsoc.tasks` in
an authored scenario. Setup preserves existing edits; use the current support
in this fresh lab and never overwrite an older authored workspace implicitly.

Use [direct Make/Cocotb execution](../reference/06_functional_verification.md#execute-a-generated-testbench-independently)
if you want to run the generated testbench without FlexSoC installed. Supply
its resolved RTL filelist, any scenario-specific parameters, the local CSR
map and the Model data/code actually consumed by the case. Direct Make does
not produce framework Evidence or qualification; the commands in this lab use
`rtest --run` to record those results.

For an aggregate release, repeat TB setup and validation for each physical
interface before running the catalogue.

The generated harness is based on the observed Graph, not guessed clock or
port names. Model predictions and accepted scenario inputs are independent
of the generated wrapper. Inspect the profile scenario factory, reset and
configuration sequence, stimulus, expected transactions and timeout.

Logical
fields map to real pins and the generated CSR map; accepted transfers obey the
configured handshake. Each scenario must perform real checks, not just wait
for simulation completion.

First run one case:

```bash
SMOKE=smoke
itf="${INTERFACES[0]}"
fx rtest --run --test "$SMOKE" --coverage --itf "$itf"
fx rtest --show --test "$SMOKE" --itf "$itf"
fx rtest --report --test "$SMOKE" --itf "$itf"
fx rtest --view --test "$SMOKE" --itf "$itf"
```

Study `run.json`, native JUnit and `sim.log`, `control.jsonl` and the recorded
waveform. Require positive checks and no failures. An empty scenario or failed
native compilation is not verification. Then use the actual accepted catalogue
(including nested DSP scenarios) for full closure, without guessing names.

### Inspect the real controller and scenario catalogue

`demo_equalizer` contains `u_controller` and `u_datapath`; the one shared
signed 18x32 multiplier serves FIR, power, energy, error and gradient.
One sample is in flight. For N active taps with ready held high the
input-handshake to output-valid latency is N+1 or 2N+3 cycles (adapting),
and initiation interval N+3 or 2N+5. At N=8 these are 9/19 and 11/21 cycles;
stalls extend service time. These cycle contracts are not STA measurements.

| Scenario | Primary review |
| --- | --- |
| `smoke`, `impulse_response` | basic control and ten-sample portable vector |
| `saturation`, `tap_count` | clipping and legal reduced tap capacity |
| `blind_acquisition`, `low_signal` | fixed-point reference and adaptation gate |
| `backpressure`, `latency` | stable output and actual handshake edges |
| `invalid_commands`, `reconfig`, `reset` | rejected controls, epochs and reset |

After the initial smoke, execute `impulse_response` and `latency` individually,
then the full accepted catalogue. Inspect the actual waveform and scoreboard.

```bash
itf="${INTERFACES[0]}"
# Read the exact Model export from section 3 and the authored RTL importer.
python -m json.tool dv/model/results/python/vectors/impulse_response-1.json
cat dv/rtl/functional/scenarios/filtering/impulse_response.py
fx rtest --run --itf "$itf" --test impulse_response --seed 1 --coverage
fx rtest --show --itf "$itf" --test impulse_response
RESULT="dv/rtl/functional/interfaces/$itf/results/impulse_response"
python -m json.tool "$RESULT/run.json"
python -m json.tool "$RESULT/config.json"
cat "$RESULT/control.jsonl"
find "$RESULT" -maxdepth 2 -type f | sort
fx rtest --run --itf "$itf" --test latency --coverage
fx rtest --show --itf "$itf" --test latency
```

### Follow the exported Model vector into the RTL scoreboard

The Python Model Test in `dv/model/scenarios/components/impulse_response.py`
checks the hand-computed FIR impulse before writing
`dv/model/results/python/vectors/impulse_response-1.json`. The JSON contains
configuration, seed, field widths and signedness, ten samples and ten expected
results. It is not a waveform or an RTL response. The expected signed Q15 codes
are `8192, -4096, 2048` followed by seven zeros.

The RTL scenario reads this exact file:

```python
from support.export import read_vectors, wire_records

vector = read_vectors(run, "impulse_response", seed)
inputs = wire_records(vector.data["inputs"]["samples_in"])
expected = wire_records(vector.data["expected"]["samples_out"])
```

Here `run` is the IP workspace and `seed` is the scenario seed. The full
fixture also converts the mathematical configuration to CSR writes, declares
the input and expected stream records, waits for checked transfers and verifies
the final snapshot. `wire_records` maps the negative value `-4096` to the
unsigned 16-bit HDL pattern `0xf000`; the numerical oracle is not recalculated
from DUT observations. The same vector can be used by RTL and GLS. FlexSoC
verifies Model provenance before accepting or executing the scenario. The
standalone reader deliberately has no Evidence dependency.

Check `inputs/`, `requested/`, `accepted/`, `expected/` and `actual/` in
`RESULT`, together with the native JUnit result. Compare all ten ordered
transfers, not just the first nonzero values. Read and execute `reconfig`,
which checks the old epoch before programming a new CSR configuration, and
`backpressure`, which exercises output stalls. Those scenarios retain their
own independent expectations rather than importing a different Model case.

```bash
fx rtest --run --itf "$itf" --test reconfig --seed 1 --coverage
fx rtest --show --itf "$itf" --test reconfig
fx rtest --run --itf "$itf" --test backpressure --seed 1 --coverage
fx rtest --show --itf "$itf" --test backpressure
```

Use `control.jsonl` for the order of control operations and accepted bus
transactions. Bus completion does not prove when a new configuration becomes
effective in the datapath; that boundary belongs to the authored test. For a
non-bit-exact reference, see the numerical `StreamExpectation` contract in
[Functional verification](../reference/06_functional_verification.md#scenario-api):
compare decoded fixed-point data using explicit tolerances while preserving
exact protocol and ordering checks.

### Optional: run the same impulse case directly with Make

The regular RTL run above records FlexSoC Evidence. To exercise the autonomous
workspace separately, first prepare a resolved native filelist in the
FlexSoC environment, then launch the generated Makefile directly. The impulse
case uses the default eight taps, so no parameter override is needed.

```bash
(
    set -euo pipefail
    DIRECT=$(mktemp -d "$PWD/dv/rtl/functional/direct-impulse.XXXXXX")
    python - "$itf" "$DIRECT" <<'PY'
from pathlib import Path
import shutil
import sys
from flexsoc.tasks.design.rtl.flist.flist import Filelist

# Preparation only: preserve the verified source/include ordering.
with Filelist(Path.cwd(), sys.argv[1]).native_filelist() as native:
    shutil.copyfile(native, Path(sys.argv[2]) / "rtl.f")
PY
    env -u PYTHONPATH make -C "dv/rtl/functional/interfaces/$itf/tb/cocotb" \
        SIM=verilator TEST_NAME=impulse_response SEED=1 WAVES=0 \
        FLEXSOC_FILELIST="$DIRECT/rtl.f" SIM_BUILD="$DIRECT/build" \
        FLEXSOC_ARTIFACTS="$DIRECT" COCOTB_RESULTS_FILE="$DIRECT/results.xml"
    cat "$DIRECT/results.xml"
    cat "$DIRECT/control.jsonl"
    find "$DIRECT" -maxdepth 2 -type f | sort
)
```

This preparation uses the backend only to resolve the existing filelist.
Make runs the generated local Python support and the real RTL. To move it to
a separate environment, carry the local scenario, support, Model vectors and
model code, CSR map, wrapper and actual RTL/include files; resolve the native
paths at their destination. The simulator needs Cocotb and its BFM dependencies,
not the FlexSoC package. The direct output is intentionally separate from
RTest results; no framework seal or `run.json` is created by Make.

```bash
(
    set -euo pipefail
    catalogue=$(fx rtest --show --all --json)
    names=$(python -c 'import json,sys; d=json.load(sys.stdin); t=d["tests"]; assert t and set(t)==set(d["scenarios"]); assert all(d["scenarios"][n]=="CLEAN" for n in t); print("\n".join(t))' <<< "$catalogue")
    mapfile -t SCENARIOS <<< "$names"
    for itf in "${INTERFACES[@]}"; do
        for scenario in "${SCENARIOS[@]}"; do
            fx rtest --run --test "$scenario" --coverage --itf "$itf"
        done
        fx rtest --summary --all --itf "$itf" --rich
        fx trace --run --level L2 --itf "$itf"
        fx trace --show --level L2 --itf "$itf"
        fx coverage --run --itf "$itf"
        fx coverage --validate --itf "$itf"
        fx coverage --show --itf "$itf"
    done
)
```

The full catalogue loop is optional automation of the same public commands,
not a different verification procedure. The initial smoke is intentionally repeated in the full matrix so the
qualification run executes the complete catalogue under one explicit selection.
Code coverage measures exercised RTL points, not correctness or requirement
coverage. Trace must record current results for every selected interface.
See [Functional verification](../reference/06_functional_verification.md#rtest) and
[Coverage](../reference/06_functional_verification.md#coverage).

<a name="8-formal-verification-and-l2-decision"></a>

## 🛡️ 8. Formal verification and L2 decision

```bash
fx formal --setup
cat "$RUN/dv/rtl/formal/formal.json"
fx formal --validate
fx formal --run --scope csr --itf "$SCOPE"
fx formal --summary --scope csr --itf "$SCOPE" --require-eligible
fx formal --show --scope csr --itf "$SCOPE"
```

The default CSR proof inventory checks generated register-core, transport and
top-connectivity objectives. Inspect assumptions, proof and cover modes,
actual tool provenance and witness results; it is not a proof of the complete
IP algorithm. DSP fixtures also supply optional authored property sources;
those are separate exercises, not a replacement for required CSR proof targets.
See [Formal tutorial](../reference/07_formal_verification.md).

After completing genuine CDC/RDC reviews:

```bash
(
    set -e
    for itf in "${INTERFACES[@]}"; do
        fx cdc --summary --require-closed --itf "$itf"
        fx rdc --summary --require-closed --itf "$itf"
    done
    fx evidence --summary
    fx qualify --run --level L2 --itf "$SCOPE"
    fx qualify --show --level L2 --itf "$SCOPE"
)
```

Require a current `QUALIFIED` attestation, not merely CLEAN records. Review
all blockers and residual obligations; no qualification or publication may
silently rerun a stage. The L1 checkpoint remains independently meaningful.

### Verification and release

For an L2 release inspect the required and optional proof scopes. The optional authored property sources in
`dv/rtl/formal/vip` and `tb` are useful for additional property objectives;
required CSR proofs remain separate. Use measured coverage and Trace for
all authored scenarios and report any untested parameter configurations.
Document the throughput/latency trade-off of folded arithmetic without
claiming a synthesized area or maximum clock frequency at L2. For independent
clocks and more complex sample transfer see [Multi-clock DSP](03_multi_clock_dsp.md).

### Equalizer implementation note

The tap index uses the minimum elaboration-dependent width (at least one
bit) for the legal 1..8 tap count. The existing full-width formal observation
is preserved. Bounded right shifts use guard/sticky rounding with a signed
arithmetic quotient; ties-to-even and all integer-code results are unchanged.

The controller schedule, sample handshake, fixed-point formats and specified
cycle latencies are unchanged. Physical timing improvement is an engineering
objective, not an accepted timing result until native STA has been rerun.




<a name="9-publish-a-private-release-and-prove-it-is-reusable"></a>

## 📦 9. Publish a private release and prove it is reusable

```bash
fx package --save --level L2 --itf "$SCOPE" --library "$L2_LIB"
CHECK="$LAB/l2_restored"
fx package --load "$L2_LIB/$TOP/$VERSION" --ws "$CHECK" \
    --level L2 --itf "$SCOPE"
cd "$CHECK"
fx qualify --show --level L1 --itf "$SCOPE"
fx qualify --show --level L2 --itf "$SCOPE"
fx evidence --summary
du -sh "$L1_LIB/$TOP/$VERSION" "$L2_LIB/$TOP/$VERSION"
```

The Load must restore a current qualification on the matching environment;
`HISTORICAL` is not a current attestation. The manifest and ZIP cover the
qualified file inventory, not the entire workspace. Inspect the scope, logical
hashes and provenance; do not modify the package. Verify real native reuse
in the restored workspace only:

```bash
(
    set -e
    fx mtest --run
    fx mtest --show
    for itf in "${INTERFACES[@]}"; do
        fx lint --run --tool slang --itf "$itf"
        fx lint --show --tool slang --itf "$itf"
        fx rtest --run --test "$SMOKE" --coverage --itf "$itf"
        fx rtest --show --test "$SMOKE" --itf "$itf"
        fx coverage --run --itf "$itf"
        fx coverage --summary --itf "$itf"
    done
)
```

Rerunning tests can invalidate dependent Trace or qualification in this
working copy. That is correct: the original sealed release is unchanged.
To requalify a changed design, reaccept the affected inputs, rerun the
required producers and Trace, then evaluate the exact scope again. Never
replace a shared release merely because a smoke test passes.

<a name="10-engineering-handover"></a>

## 📦 10. Engineering handover

Deliver reviewed specifications, model and RTL source, the register contract,
interface/clock/reset requirements, measured scenario results, structural and
formal limitations, and the scoped package manifest. Explain which checks are
functional, which are structural, and which establish a specific proof
objective.

A qualified IP is not a qualified SoC or silicon signoff. Keep the
private checkpoint and release until reviewed; delete only known disposable
lab workspaces when they are no longer needed. For automated reproduction use
the [single IP runner](../../scripts/readme.md), not a second hand-written
orchestrator.

<a name="asic-continuation-from-one-verified-vector-to-l4"></a>

## 📐 ASIC continuation: from one verified vector to L4

> **🔎 Engineering checkpoint.** Keep the verified workload, accepted constraints and chosen netlist identity aligned. Passing one gate workload is not universal equivalence.

Use a current TL-UL workspace from sections 1–7 (before L2 restore,
or explicitly select its restored copy). An L2 attestation is not a technical
prerequisite for SYN; accepted Filelist, SDC and PDK are. For GLS, also retain
accepted CSR/TB/RTest and Model vector prerequisites. Never reuse the Multi
workspace with the same project identity. Keep original results and use
`--new-attempt` for changed settings. All commands below specify scope and
use explicit ASIC scope overrides. Keep `REPO`, `LAB` and `RUN` from the preceding sections and enter the intended workspace. Confirm the authored clock requirement (20 ns for Single).

```bash
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
export PDK_ROOT="$HOME/flexsoc-pdks"
export FLEXSOC_JOBS=2
cd "$RUN"
fx pdk --list
fx pdk --setup --name sky130
fx pdk --validate
fx pdk --show
fx syn --setup --itf tlul
cat "$RUN/syn/tlul/settings.json"
fx syn --validate --itf tlul
fx syn --run --itf tlul --new-attempt
fx syn --show --itf tlul
fx sta --setup --stage post_syn --itf tlul
fx sta --validate --stage post_syn --itf tlul
fx sta --run --stage post_syn --itf tlul --new-attempt
fx sta --show --stage post_syn --itf tlul --json
```

If setup WNS is negative, inspect the actual path endpoints, logic/cell delay,
clock budget and constraints; use [PPA exploration](#ppa-exploration-as-a-separate-experiment)
to compare profiles before editing RTL. Preserve the authored design requirement (20 ns for Single).
Pre-CTS hold is advisory for L3; constraint coverage and electrical warnings
are distinct from setup slack. An existing mapped netlist is not a timing pass.

<a name="replay-the-verified-workload-on-a-mapped-netlist"></a>

## 📐 Replay the verified workload on a mapped netlist

Use `TEST=impulse_response`, or `interpolation` for the Multi tutorial. Ensure
the exact accepted case/seed and portable Model vector exist before running
GLS. Execute setup, review settings, validate, run and show one producer at a
time. This block selects the mapped abstraction; repeat with `post_impl` only
after successful implementation. No producer runs another implicitly.

```bash
TEST=impulse_response
STAGE=post_syn
(
    set -e
    for CMD in power_estimate eqy; do
        fx "$CMD" --setup --stage "$STAGE" --itf tlul
        fx "$CMD" --validate --stage "$STAGE" --itf tlul
        fx "$CMD" --run --stage "$STAGE" --itf tlul
        fx "$CMD" --show --stage "$STAGE" --itf tlul
    done
)
```

Stop if either producer fails; a deferred EQY must remain explicitly unproved.
Review each workload setting before running the following producer sequence.
GLS generates the VCD consumed by Power Analysis; Fusion correlates saved
STA and activity-power results. The loop stops on a nonzero command; inspect
its output before starting the next block.

```bash
(
    set -e
    for CMD in gls power_analysis fusion; do
        fx "$CMD" --setup --stage "$STAGE" --itf tlul --test "$TEST"
        fx "$CMD" --validate --stage "$STAGE" --itf tlul --test "$TEST"
        fx "$CMD" --run --stage "$STAGE" --itf tlul --test "$TEST"
        fx "$CMD" --show --stage "$STAGE" --itf tlul --test "$TEST"
    done
)
fx signoff --show --stage "$STAGE" --itf tlul --test "$TEST"
fx qualify --run --level L3 --itf tlul --test "$TEST"
fx qualify --show --level L3 --itf tlul --test "$TEST"
```

For Single, compare the ten signed-code samples at Model, RTL and GLS boundaries. Require
positive actual checks, zero failures and exact vector dependency. EQY proof
status, GLS functional status and STA timing status are independent. Inspect
activity annotation and any signed Liberty contributions rather than treating
an estimate as measured workload power. Save only after reviewing a current
qualified scope:

```bash
fx package --save --level L3 --itf tlul --test "$TEST" --library "$LAB/l3_library"
```

<a name="physical-implementation-and-l4"></a>

## 🏗️ Physical implementation and L4

Use the selected current mapped netlist, not a copied report. Inspect and
accept physical settings before executing.

```bash
fx impl --setup --itf tlul
cat "$RUN/impl/tlul/settings.json"
fx impl --validate --itf tlul
fx impl --run --itf tlul --new-attempt
fx impl --show --itf tlul --json
STAGE=post_impl
fx sta --setup --stage "$STAGE" --itf tlul
fx sta --validate --stage "$STAGE" --itf tlul
fx sta --run --stage "$STAGE" --itf tlul --new-attempt
fx sta --show --stage "$STAGE" --itf tlul
```

Repeat the two producer loops from the mapped section without resetting `STAGE` to `post_syn` or changing `TEST`. Do not repeat the L3 qualification commands.
Inspect final checkpoint completion, extraction, routing DRC and overflow,
setup and hold WNS/TNS and annotation coverage. Require current results on the
same selected netlist and workload; never reuse post-SYN evidence as post-IMPL.

```bash
fx signoff --show --stage post_impl --itf tlul --test "$TEST"
fx qualify --run --level L4 --itf tlul --test "$TEST"
fx qualify --show --level L4 --itf tlul --test "$TEST"
```

Only after a current qualified L4 scope:

```bash
fx package --save --level L4 --itf tlul --test "$TEST" --library "$LAB/l4_library"
fx report --view
```

Foundry DRC/LVS, antenna and silicon signoff are outside this claim. Retain the
actual package and report, including limitations. If the EDA tools are missing,
record NOT_RUN, not an illustrative timing pass.

<a name="ppa-exploration-as-a-separate-experiment"></a>

## 🏭 PPA exploration as a separate experiment

> **🔎 Engineering checkpoint.** Record the independent variables, constraints and comparison metrics before inspecting the Pareto set.

Use [PPA exploration](../reference/08_technology_and_synthesis.md#ppa) to compare the 18 ABC recipes on
the same accepted inputs. Use an independent source workspace; do not mutate
the already qualified baseline. Select a setup-feasible candidate only after
reviewing area, slack, power and hold.

Area, power and timing objectives can
conflict. A vectorless PPA point is not measured workload power. The explicit
candidate handoff in the guide prepares Model/DV evidence for replay without
resynthesizing. Continue with the same L3/L4 steps on the selected candidate.

<a name="references"></a>

## 🔗 References

- [Engineering reference](../reference/readme.md) for numerical and DV concepts.
- [Synthesis and ABC](../reference/08_technology_and_synthesis.md#syn) and [PPA](../reference/08_technology_and_synthesis.md#ppa).
- [ORFS flow variables](https://openroad-flow-scripts.readthedocs.io/en/latest/user/FlowVariables.html)
  for utilization and placement density; [TritonRoute](https://openroad.readthedocs.io/en/latest/main/openroad/drt/README.html)
  for detailed routing.
- [Qualification](../reference/12_trace_qualification_release_and_reporting.md#qualification), [Package](../reference/12_trace_qualification_release_and_reporting.md#package)
  and [Signoff](../reference/11_gate_verification_and_signoff.md#signoff) for exact claims and limits.

These are executable lab instructions, not a recorded successful native run.
Use the actual reports and never copy illustrative values into Evidence.

<a name="automated-regression"></a>

## 🔬 Automated regression

After the manual review, run the actual fixture and native regression separately.

```bash
cd "$REPO"
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/test_dsp_reference_workflows.py -k single
python -m pytest -v -rs --require-eda tests/e2e/ip/asic -k "single and sky130"
```

Retain native logs and record the selected workload, tool versions and scope.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why must the FIR output use the old coefficient bank?
2. Explain a rounding or saturation boundary that a floating-point convergence plot could miss.
3. How would you compare two mapping candidates without changing the stimulus or clock target?

[↑ Return to the tutorial index](readme.md)
