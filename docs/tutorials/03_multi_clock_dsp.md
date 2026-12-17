<a name="03--multi-clock-dsp-receiver-timing-recovery"></a>

# 📡 03 — Multi-clock DSP: receiver timing recovery

[📚 Documentation](../readme.md) · [🎓 Tutorials](readme.md) · [📖 Engineering reference](../reference/readme.md)

*DSP-intensive architecture · Asynchronous streams · ASIC boundaries*

## 🎯 Laboratory overview

| Learning profile | Details |
| --- | --- |
| Difficulty | Advanced |
| Engineering focus | Complex I/Q receiver, Gardner timing recovery, elastic streams and multi-clock verification. |
| Preparation | [Installation](../01_installation.md) · [Workspace and Config](../03_workspace.md) |
| Evidence to retain | Authored inputs, native observations, reports and scoped decisions where applicable. |

**🎓 Learning objectives**

- Relate interpolation and timing recovery to accepted sample events.
- Explain FIFO crossings, reset coordination and backpressure.
- Qualify and restore one interface, then investigate the optional ASIC replay boundary.

> [!IMPORTANT]
> Use a fresh workspace and follow the selected variant only. Keep the fixture read-only and stop on unexpected results. The lab describes an engineering exercise, not a guarantee of qualification.

> [!TIP]
> The command blocks are written for an activated Bash environment. In Docker, follow [Installation](../01_installation.md) to synchronize and activate the container-specific environment first; omit native `source .venv/bin/activate` lines if that environment is already active. For GUI actions in a headless container, use the generated report or waveform on the host. Do not treat a viewer launch failure as a passing or failing technical check.

## 🧭 Laboratory checkpoints

| Boundary | Review before continuing |
| --- | --- |
| **1–4 · Functional design** | Specification, numerical model and L1 decision. |
| **5–7 · RTL structure** | CSR banks, hierarchy, timing intent and crossing review. |
| **8–10 · Verification** | RTL checks, Trace, coverage, CSR formal and scoped L2 release. |
| **11–12 · Extension** | Separate authored properties, transport changes and ASIC replay; evaluate new evidence. |

**Project:** `demo` 1.0.0, a complex RX front-end with Gardner timing recovery.
**Goal:** develop a reusable IP from its specification, qualify a selected
interface at L2, then publish and reload the qualified release.

You are the IP engineer. FlexSoC is your development and verification utility:
it prepares scaffolds, invokes real tools, records Evidence and evaluates a
published qualification policy. It does not design the algorithm for you,
approve engineering findings or certify an arbitrary SoC.

This tutorial uses the existing [Multi reference project](../../tests/fixtures/multi/README.md)
as completed authored material. Follow the stages in order, read the sources
before accepting them, and inspect the results before continuing. Nothing needs
to be copied back into the fixture. The command blocks are intended for a Bash
terminal at the repository root, not as one unattended script.

<a name="how-to-work-through-this-tutorial"></a>

## 🧭 How to work through this tutorial

Each authored stage follows **setup → edit → validate**. `setup` creates
starter files; open them before editing. The `cp` commands below simulate
completing that editing work, using reviewed reference material. In your own
IP you would write or edit those files instead. `validate` accepts the final
owned source set and its fingerprints; it is not proof or simulation. Some
setup operations also record the initial scaffold, but that does not remove
the need to validate the completed material. Generated stages instead use
`run` (or a named producer such as `csr --rtl`) followed by validation where
supported. `show`/`summary` read saved results; they do not execute producers.
`qualify` checks Evidence; `package` publishes a qualified scope. No command
silently repairs missing upstream work.

```mermaid
flowchart TD
  C[Config] --> S[CDS and TDS]
  S --> R[Requirements and testplan]
  R --> M[Reference models]
  M --> T[Model Tests]
  R --> TR[Trace L1]
  T --> TR --> L1[Qualification L1]
  C --> CSR[CSR HJSON and RegGen]
  S --> RTL[Authored RTL core]
  CSR --> TOP[Generated interface top]
  RTL --> TOP --> FL[Filelist]
  FL --> G[Graph and SDC]
  G --> CR[CDC and RDC review]
  FL --> LT[Lint]
  FL --> TB[Testbench and RTL Tests]
  M --> TB
  R --> TB --> CV[Coverage]
  R --> TL2[Trace L2 per interface]
  T --> TL2
  TB --> TL2
  CSR --> F[Formal CSR]
  FL --> F
  L1 --> L2[Qualification L2]
  CR --> L2
  LT --> L2
  CV --> L2
  TL2 --> L2
  F --> L2
  L2 --> PK[Package and reload]
```

Arrows indicate engineering dependencies, not implicit execution by a command.
Work in one clean run; if a gate fails, inspect the issue before proceeding.

<a name="contents"></a>

## 🧭 Contents

- [Meet the IP](#1-meet-the-ip-and-define-your-release-boundary)
- [Workspace and configuration](#2-prepare-a-clean-workspace)
- [Specifications and testplan](#3-turn-the-product-needs-into-a-verification-contract)
- [Models and L1](#4-build-the-reference-models-and-qualify-l1)
- [CSR generation](#5-design-the-software-visible-register-interface)
- [RTL and structural checks](#6-implement-and-elaborate-the-hardware)
- [CDC/RDC engineering review](#7-review-cdc-and-rdc-as-an-engineer)
- [RTL tests, Trace L2 and coverage](#8-verify-actual-rtl-behavior)
- [FORMAL CSR](#9-formally-verify-csr-accessibility-and-top-connectivity)
- [L2 qualification and publication](#10-evaluate-qualification-and-publish-a-scoped-l2-release)
- [Extending the release](#11-extend-to-another-interface-or-change-the-design)
- [ASIC replay](#12-replay-the-verified-interpolation-vector-through-the-asic-boundaries)

<a name="1-meet-the-ip-and-define-your-release-boundary"></a>

## 📦 1. Meet the IP and define your release boundary

The receiver accepts complex I/Q samples from an ADC or an external TX loopback
stream, routes them through an elastic front-end, and recovers symbol timing.

```mermaid
flowchart TD
  subgraph TX[TX domain - 7 ns]
    T[External TX I/Q] --> F1[Async FIFO write]
  end
  subgraph ADC[ADC domain - 10 ns]
    F1R[Async FIFO read] --> M[Source mux]
    A[ADC I/Q] --> M
    CA[ADC CSR bank] --> M
    M --> G[Gearbox]
    G --> F2[Async FIFO write]
  end
  subgraph DSP[DSP domain - 4 ns]
    F2R[Async FIFO read] --> U[Unpacker]
    U --> I[Linear interpolator]
    I --> O[Recovered symbols]
    I --> E[Gardner TED]
    E --> P[PI loop filter]
    P --> N[NCO scheduler]
    N --> I
    CD[DSP CSR bank] --> P
  end
  F1 --> F1R
  F2 --> F2R
```

The timing loop combines a linear interpolator, Gardner timing-error detector,
PI loop filter and sampling-position scheduler. The numerical model operates
on accepted samples, not clock edges. Clock crossings and ready/valid behavior
belong to the hardware integration contract.

| Domain | Example period | Integration role |
| --- | ---: | --- |
| TX | 7 ns | External loopback input |
| ADC | 10 ns | ADC input, source selection, packing, ADC CSR bank |
| DSP | 4 ns | Unpacking, timing recovery, DSP CSR bank |

All three clock relationships are asynchronous. The active-low resets form one
coordinated acquisition epoch: quiesce traffic, assert all resets, discard
buffered data, synchronize each release locally and resume only after all have
released. An ADC-loss fault requires reset and reconfiguration. These are
external integration obligations, not proof of safe reset sequencing.

We start with **RegIface** (`reg_iface`), so the first release has one explicit
transport and the shortest verification path. The same CSR maps and core can
later be wrapped with `tlul` or `axi_lite`. An all-interface release needs
current Evidence for all three and an L1 attestation of the same scope.

### What you author and what FlexSoC produces

| Engineer-owned | FlexSoC-generated or recorded |
| --- | --- |
| Config settings, clock/reset and stream contracts | Accepted Config Evidence |
| CDS, TDS, requirements and testplan | Accepted Spec and Trace reports |
| Python/C/Octave model and independent model tests | Native results, logs and L1 attestation |
| CSR HJSON and modular SystemVerilog core | RegGen RTL, register map, headers, documentation, interface tops |
| RTL scenarios and optional formal properties | Filelists, Graph, SDC, simulation/coverage and proof artifacts |
| Review decisions supported by engineering evidence | Sealed review records, L2 attestation and package manifest |

L1 is functional specification/model qualification. L2 adds RTL verification,
structural analysis, engineering review, coverage and CSR formal verification.
Neither implies synthesis, physical timing closure, full bus-standard
certification, or functional proof of every allowed IP parameterization.

<a name="2-prepare-a-clean-workspace"></a>

## ⚙️ 2. Prepare a clean workspace

Install the repository's pinned Python/EDA environment using the project
installation instructions. This exercise needs Python, GCC, GNU Octave, Make,
RegGen dependencies, Slang, Verilator and Cocotb, plus the pinned Yosys/Slang,
SBY and Bitwuzla installation (including Yosys ABC/witness tools for PDR).
Select that toolchain in `PATH` according to your installation; do not copy a
machine-specific toolchain path from another user's shell.

```bash
source .venv/bin/activate
fx -h
fx doctor --show
```

Inspect missing tools and version mismatches before executing producers.
Doctor reports the whole toolchain; distinguish tools consumed by this flow
from unrelated tools. A diagnostic unpinned FORMAL execution is not eligible.

```bash
REPO="$PWD"
FIXTURE="$REPO/tests/fixtures/multi"
RUN="$PWD/workspace/runs/tutorial_multi"
LIB="$PWD/workspace/tutorial_library"
ITF=reg_iface
```

Choose a new `RUN` (and new release destinations). Check `test ! -e "$RUN"`
returns zero before initializing. Do not rerun these initial copy steps over
edited sources. Stop on any unexpected nonzero exit; read the
producer diagnostic rather than forcing a later stage.

```bash
fx config --init --name demo --version 1.0.0 --ws "$RUN"
cd "$RUN"
fx config --validate
fx config --show
```

`--init` creates the workspace and writes the initial settings. Entering the directory establishes the active run. Only project identity is needed
for L1; hardware intent is added in section 5. `--validate` accepts the current
settings and `--show` reads them.
Every subsequent `fx` command uses directory context. Do not initialize again. Check the run with `fx config --show`; enter a different workspace to switch projects.

FlexSoC also remembers compatible operational options such as the interface,
scenario ID and output format in `.fx/cli_settings.json`. This is not the
hardware configuration or Evidence. `fx config --show --options` displays those
preferences; `fx config --reset-options` clears them without changing the IP.
`--isolated` ignores saved preferences and does not remember overrides; it is
useful in automated scripts, not required for this interactive tutorial. It
neither creates a sandbox nor selects another workspace. We change explicit
interface and qualification-level options when the scope changes; for result
views `--all` removes remembered filters. Use the same terminal for the shell
variables below and avoid selecting another project halfway through.

<a name="3-turn-the-product-needs-into-a-verification-contract"></a>

## 🔬 3. Turn the product needs into a verification contract

```bash
fx spec --setup
# Inspect the four starter files in "$RUN/spec" before replacing their contents.
cp -a "$FIXTURE/spec/." "$RUN/spec/"
fx spec --validate
fx spec --show
```

`spec --setup` creates the four editable documents below. The copy represents
the engineering authoring step; `--validate` checks the specification contract
and records the accepted source set, and `--show` displays the result. It does
not execute model or RTL tests. The documents have different jobs:

Read the four files in this order:

1. `cds.md`: customer-facing requirements and integration envelope.
2. `tds.md`: fixed-point formats, rounding, clocks, reset, CSR and RTL behavior.
3. `requirements.yaml`: atomic obligations tied to TDS sections.
4. `testplan.yaml`: allocations of tests to requirements and qualification levels.

The CDS answers **what the SoC customer needs**: complex I/Q reception,
blind timing recovery, independent clocks and a loss/restart contract. It
also states exclusions (no carrier recovery, equalization or decoding).

The TDS answers **how to implement and measure that behavior**: fixed-point
widths and rounding, accepted-sample time, feedback equations, CSR and reset
rules. `requirements.yaml` gives each testable obligation a durable ID,
statement and `spec_refs`; `testplan.yaml` links requirement IDs to verification
methods, levels, model case IDs and RTL scenario IDs. They are not four copies
of the same document. For a new IP, refine product intent into measurable
technical obligations before writing a model.

```mermaid
flowchart LR
  C[CDS-001: paired I/Q] --> T[TDS-001: numerical interpolation]
  T --> R[DEMO-DSP-001]
  R --> P[DEMO-TP-001: L1]
  P --> M[Model: interpolation and open_loop]
  P --> S[RTL: interpolation]
  M --> E[Observed model Evidence]
  S --> F[Observed RTL Evidence]
```

For example, the TDS specifies signed 16-bit I/Q codes and a Q20 fraction
`mu`. The interpolation code is `sat16(x0 + RNE((x1-x0)*mu,20))`;
`RNE` means nearest with ties to even. At half scale, `mu=2^19`, the pair
`(-100,200)` to `(100,-200)` has expected output `(0,0)`. This is a numerical
obligation, independent of hardware latency. The gearboxes and asynchronous
FIFOs have a different obligation: preserve accepted sample order. Read the
actual `DEMO-DSP-003` and `DEMO-TP-003` allocations to see why simulation at
L2 is needed in addition to the model. The level on a testplan item is the
qualification allocation; it does not prevent the same behavior being tested
at another level.

Follow `DEMO-DSP-001` to `TDS-001` (signed complex interpolation), then to
`DEMO-TP-001`, allocated to model cases `interpolation` and `open_loop` and
RTL scenario `interpolation`. Follow `DEMO-DSP-003` to `TDS-003` and
`DEMO-TP-003`: gearbox/FIFO ordering requires actual RTL tests, not just a
numerical model. An allocation is a plan, not an observed passing test.

> **Checkpoint:** Can you explain which requirement belongs to L1 and which
> needs L2, and why? A valid specification alone cannot qualify either level.

<a name="4-build-the-reference-models-and-qualify-l1"></a>

## 🔗 4. Build the reference models and qualify L1

> **🔎 Engineering checkpoint.** Explain the independent expected sample sequence before comparing any hardware output.

```bash
fx model --setup --lang python
fx model --setup --lang c
fx model --setup --lang octave
# Edit the model entry points and add the implementation modules.
cp -a "$FIXTURE/design/model/." "$RUN/design/model/"
fx model --validate
fx model --show
```

`model --setup` creates the selected language's starter entry point(s).
`model --validate` accepts the authored model source inventory; it does not
establish numerical correctness. The model describes accepted samples, not
clock cycles. Python is also used as the RTL scoreboard reference. The three
languages implement the same numerical contract, not three different IPs.

```mermaid
flowchart LR
  X[Accepted I/Q samples] --> I[Linear interpolation]
  I --> Y[Recovered symbols]
  I --> T[Gardner error]
  T --> F[Bounded PI filter]
  F --> N[Q20 next position]
  N --> I
```

Read `dsp_model/config.py`, `arithmetic/fixed.py` and the timing recovery
modules under `dsp_model/timing_recovery/` in `design/model`. Gardner uses
previous/current symbols and the midpoint to calculate a timing error; the PI
filter bounds the correction and the scheduler selects the next position.
Follow the equivalent functions under `c/` and `octave/`.

Compare them against
TDS-001 and TDS-002. In open loop the correction is zero; in closed loop it is
bounded by the programmed limits. The algorithm must not use transmitted
symbols; known transmitted symbols may be used as test oracles.

Now create independent tests, not another copy of the implementation.

```bash
fx mtest --setup --lang python
fx mtest --setup --lang c
fx mtest --setup --lang octave
cp -a "$FIXTURE/dv/model/." "$RUN/dv/model/"
fx mtest --validate
fx mtest --show
```

`mtest --setup` creates one editable test entry point per selected language. The reference project replaces those entry points with its own named modules. `mtest --validate` accepts the authored test inventory; `--show` lets you see
which cases have not yet been executed. Open `dv/model/demo_model_tests.py`:
it discovers modules with stable `SCENARIO` IDs and calls their `verify()`
functions. The C and Octave runners execute corresponding authored cases.
The immutable `known_vectors.csv` supplies an additional reference oracle.
Do not calculate expected values by calling the exact function being tested.

Open `design/model/demo_model.py`. It exposes `FixedTiming`, `TimingConfig`
and `interpolate` from the modular implementation. Read the corresponding C
and Octave entry points. The TDS defines signed S(16,15) I/Q samples, Q20
sampling positions and rounding to nearest, ties-to-even. A simple independent
oracle in `dv/model/scenarios/components/interpolation.py` checks that the
midpoint of `(-100, 200)` and `(100, -200)` is `(0, 0)`.

The model suite also
checks the timing loop, open-loop behavior, tracking and known vectors. The
seed-1 interpolation case additionally exports twelve signed I/Q inputs and
three independently checked output symbols. Keep the sealed Model results
when restoring L1; RTL and GLS replay this exact vector, not a locally
regenerated output stream.

```bash
fx mtest --run
fx mtest --show
fx mtest --report
fx mtest --view
fx trace --run --level L1
fx trace --show --level L1
fx qualify --run --level L1 --itf "$ITF"
fx qualify --show --level L1 --itf "$ITF"
```

`mtest --run` invokes the real test runners and records observed results.
`trace --run` joins the accepted specification allocations to those observed
model test results; `trace --show --level L1` displays missing and covered L1
allocations only. RTL declarations are optional for L1 and are not displayed
or executed.
`qualify --run --level L1` checks the scoped L1 policy against that Evidence;
`qualify --show` reads the attestation, not a new verification run.
FlexSoC discovers all complete authored model/test language pairs. Python
uses native pytest, C uses GCC and the compiled test program, and Octave
executes its native tests. Do not remove a language to hide an unavailable
runner. Inspect `dv/model/results/summary.json`, native logs, and the L1
Trace report. Every allocated L1 case must have observed passing results.

> **Exercise (after completing the main flow, in a separate scratch run):**
> change the expected interpolation midpoint in a model test to an incorrect
> value, validate the tests and rerun them. Observe a real failure; then
> restore the test, validate and rerun. Editing accepted bytes makes old
> Evidence stale. Never edit a report or force a qualification to PASS.

At this checkpoint require a current `QUALIFIED` L1 attestation for the
selected interface. Save it and continue RTL development from a new restored
workspace, not the original L1 run:

```bash
fx qualify --show --level L1 --itf "$ITF"
fx package --save --level L1 --itf "$ITF" --library "${LIB}_l1"
L1_RESTORED="${RUN}_l1_reloaded"
fx package --load "${LIB}_l1/demo/1.0.0" --ws "$L1_RESTORED" \
    --level L1 --itf "$ITF"
RUN="$L1_RESTORED"
cd "$RUN"
fx config --reset-options
fx config --itf "$ITF"
fx qualify --show --level L1 --itf "$ITF"
```

The L1 checkpoint is separate from the final L2 library. Require current L1
after Load before continuing.

<a name="5-design-the-software-visible-register-interface"></a>

## 📡 5. Design the software-visible register interface

Inspect the authored fixture `$FIXTURE/config/settings.json` before copying it: find `clock_domains`, `clock_relationships`,
`reset_groups`, `csr_banks` and `verification_interfaces`. Locate the logical
streams `adc_in`, `tx_loopback_in`, and `symbols_out`. Notice that the ADC
stream has no ready signal; losing an ADC sample is a real fault condition.

> **Your design decision:** Which clock owns each CSR bank? What must the SoC
> do before releasing reset? Explain this before moving to the specification.



Add the authored clock/reset and CSR/verification bindings only now:

```bash
cp "$FIXTURE/config/settings.json" "$RUN/.fx/settings.json"
fx config --show
fx config --validate
fx qualify --run --level L1 --itf "$ITF"
fx qualify --show --level L1 --itf "$ITF"
```

Config's complete settings hash is part of L1, so a new current L1 attestation
is required. Preserve current Model evidence, and resolve any stale gates
explicitly. Use `fx config --period DOMAIN NS`, `--reset DOMAIN PORT low` or
`high`, and `--async`/`--sync` to edit existing hardware intent. Inspect
Graph after elaboration; `fx config --discover reg_iface` can add missing
primary candidates from that physical interface, without rerunning Slang.

```bash
fx csr --setup
# Edit one HJSON map for each configured bank.
cp -a "$FIXTURE/design/rtl/csr/." "$RUN/design/rtl/csr/"
fx csr --validate
fx csr --rtl
fx csr --sw
fx csr --doc
fx csr --export
fx csr --py
fx csr --show
```

`csr --setup` creates an HJSON skeleton per configured bank. `--validate`
accepts the maps; `--rtl` invokes RegGen to produce hardware register types,
register-core RTL and metadata. `--sw` generates software access collateral;
`--doc` generates register documentation; `--export` emits SystemRDL;
`--py` generates the Python register map consumed by the RTL scenarios.
`--show` reports the maps and products. These producers are explicit; none of
them tests bus transactions or proves register semantics.

The authored maps are `demo_adc.hjson` and `demo_dsp.hjson`. Locate ADC
`CTRL.EN`, `CTRL.LOOPBACK`, `COMMAND.COMMIT` and `STATUS`. The DSP bank owns
loop configuration and coherent snapshot registers. Distinguish shadow
configuration from the one-commit-per-epoch operation in the TDS. A legal
bus write is not necessarily a legal state transition for the application.

RegGen produces the register RTL and metadata; the Python map
`design/rtl/csr/py/demo_regmap.py` gives scenario code a bus-independent
view of the logical banks, register offsets and masks. Software headers,
register docs and SystemRDL exports are useful integration collateral.
The SoC assigns the actual bank base addresses; no global map is inferred.
Inspect ADC `CTRL`: bits 0/1 are EN/LOOPBACK, software read/write, hardware
read-only, with reset codes 1/0. `COMMAND.COMMIT` is a write-only external
field with a hardware write strobe. `STATUS` is software read-only and hardware
updated. Explain why writing a shadow value is not the same as committing it.
These exact HJSON policies are independent inputs to the automatic CSR proof.

```mermaid
flowchart LR
  H[Authored HJSON] --> RG[RegGen]
  RG --> RTL[Register RTL and types]
  RG --> SW[Software collateral and Python map]
  H --> FP[Expected formal CSR semantics]
  RTL --> FP
```

> **Your turn:** Find the reset value of ADC `CTRL.EN` in the HJSON and
> trace it into the generated collateral. Why does a read-only status field
> driven by hardware need different checks from a stored RW configuration bit?

<a name="6-implement-and-elaborate-the-hardware"></a>

## 📡 6. Implement and elaborate the hardware

```bash
fx rtl --setup
# Replace the core scaffold and add the authored RTL hierarchy.
cp -a "$FIXTURE/design/rtl/core/." "$RUN/design/rtl/core/"
fx rtl --validate
fx rtl --top
fx flist --run
fx flist --validate
fx graph --run
fx graph --validate
fx sdc --run
fx sdc --validate
fx sdc --show
fx lint --run --tool slang
fx lint --validate --tool slang
fx lint --show --tool slang
```

`rtl --setup` creates the authored core skeleton; `rtl --validate` accepts
the complete core source set. `rtl --top` produces the selected bus-facing
wrapper. `flist --run` resolves actual RTL files and includes; `graph --run`
elaborates that saved closure using Slang. `graph --validate` checks the
saved result without elaborating again. `sdc --run` produces timing intent;
`--validate` accepts the current constraints; `--show` displays them. `lint
--run --tool slang` executes lint, `--validate` checks its saved result, and
`--show` displays diagnostics. Read the warnings, not just the exit code.

Read `demo_core.sv`, then `frontend/demo_rx_frontend.sv`, `frontend/demo_gearbox.sv`,
`frontend/demo_unpacker.sv` and `dsp/demo_timing_recovery.sv`. Find the two
asynchronous FIFOs, the source mux and the timing control modules. The core
is bus-independent: FlexSoC generates the selected interface top, connecting
its local CSR banks to the authored `reg2hw`/`hw2reg` ports. Filelist records
source closure; Graph elaborates it for structural analysis. SDC expresses
clock intent, not physical timing signoff. Lint reports actual warning
priorities; successful execution does not imply a warning-free design.

Inspect `design/rtl/interfaces/$ITF/flist/rtl.f` in your run. It must not
contain the formal-only verification source set.

<a name="7-review-cdc-and-rdc-as-an-engineer"></a>

## 🔬 7. Review CDC and RDC as an engineer

> **🔎 Engineering checkpoint.** Identify source/destination domains and reset assumptions for each crossing. Distinguish structural observations from protocol-level correctness.

```bash
SDC="design/rtl/interfaces/$ITF/sdc/demo.sdc"
fx cdc --run --itf "$ITF" --sdc "$SDC"
fx cdc --validate --itf "$ITF"
fx cdc --show
fx rdc --run --itf "$ITF" --sdc "$SDC"
fx rdc --validate --itf "$ITF"
fx rdc --show
fx cdc --summary
fx rdc --summary
```

### Inspect pre-scan DFT independently

CDC, RDC and DFT consume the same persisted Slang Graph (`graph.json` and
`ast.json.gz`). The selected SDC is a separate, explicit intent input; none
of these stages regenerates Graph or executes another analysis. Review the
clock/reset roots, crossing endpoints, rule findings, timing-exception audit
and residual obligations before drawing conclusions. A timing exception is
not a CDC/RDC waiver.

```bash
fx dft --run --itf "$ITF" --sdc "$SDC"
fx dft --validate --itf "$ITF"
fx dft --show --itf "$ITF"
fx dft --summary --itf "$ITF"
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

`cdc --run` and `rdc --run` analyze the saved graph for clock and reset
crossings respectively; `--validate` checks recorded results, `--show`
reports the findings, and `--summary` exposes the closure state. They are
independent structural screens, not functional proofs. Trace the TX-to-ADC and ADC-to-DSP paths from actual reported endpoints to
source code. Check how FIFO pointer synchronization and data coherence work.
Review reset-domain observations against the coordinated reset-epoch contract.
A structural candidate is not a proof of metastability safety, protocol
correctness or recovery/removal timing.

The reports distinguish technical findings, residual obligations and analysis
coverage. `REVIEW/OPEN` can coexist with successful command execution and
CLEAN/VERIFIED Evidence. It still blocks L2. A technical `FAIL` cannot be
accepted by the review action; correct the design or analysis inputs and
rerun affected stages. For an eligible review item, inspect the exact reported
ID, dimension, endpoints and limitations. Only after collecting real supporting
verification and the responsible engineer's decision should you record an
acceptance, using the documented `--accept ID -m MESSAGE` action with an actual
reviewer, reason and reference. See the [CDC review procedure](../reference/05_structural_verification.md#engineering-review-closure)
and [RDC review procedure](../reference/05_structural_verification.md#engineering-review-closure).
This tutorial intentionally supplies no pre-approved IDs or blanket waiver.
For a real non-crossing review target, use the following command shape only
once the actual engineering decision exists. Set `STAGE` to `cdc` or `rdc`,
`TARGET` to its recorded target ID, `DIMENSION` to the reviewed dimension
(`assessment`, `obligations` or `coverage`), and the other variables to actual
decision metadata. The same selector accepts a crossing or individual finding ID.

```bash
fx "$STAGE" --accept "$DIMENSION:$TARGET" -m "$REASON" \
    --reviewer "$REVIEWER" --reference "$REFERENCE" \
    --itf "$ITF"
```

This records a decision, not a proof or a correction of the underlying finding.
Inspect each stage's closure after any decisions:

```bash
fx cdc --summary --require-closed
fx rdc --summary --require-closed
```

If review is open, record the remaining work. You may collect independent
simulation and FORMAL Evidence next, provided their inputs are valid, but
must return to close the review before qualifying or packaging L2.

<a name="8-verify-actual-rtl-behavior"></a>

## 🔬 8. Verify actual RTL behavior

```bash
fx tb --setup --period-ns 10
fx tb --validate
fx rtest --setup
# Replace only the untouched generic starter with the named Multi scenarios.
rm "$RUN/dv/rtl/functional/scenarios/functional.py"
cp -a "$FIXTURE/dv/rtl/functional/." "$RUN/dv/rtl/functional/"
fx rtest --validate
fx rtest --show --interfaces
fx rtest --show
```

### Inspect the autonomous verification workspace

```bash
FUNCTIONAL="$PWD/dv/rtl/functional"
ls "$FUNCTIONAL/support"
find "$FUNCTIONAL/scenarios" -name '*.py' -print
ls "$FUNCTIONAL/interfaces/$ITF/tb/cocotb"
```

The generated wrapper, Python testbench and Makefile bind the actual Graph
ports. Authored `scenarios/` define configuration, stimulus, independent
expectations and checks. The local `support/` owns drivers, runtime,
scenario loading, scoreboard and vector export. See the
[TB and scenario contract](../reference/06_functional_verification.md#scenario-api)
for the six generated Python modules. Use local imports (`from support import
Scenario`), not backend imports. Setup preserves authored edits; never replace
an older workspace's support without an explicit migration.

Use [direct Make/Cocotb execution](../reference/06_functional_verification.md#execute-a-generated-testbench-independently)
if you want to run the generated testbench without FlexSoC installed. Supply
its resolved RTL filelist, any scenario-specific parameters, the local CSR
map and the Model data/code actually consumed by the case. Direct Make does
not produce framework Evidence or qualification; the commands in this lab use
`rtest --run` to record those results.

`tb --setup` generates the Cocotb testbench and build collateral for the
selected top; `tb --validate` checks the generated/accepted testbench.
`rtest --setup` creates editable scenarios, not tests of the finished IP.
`rtest --validate` builds and checks the authored scenario contract using the
accepted model and CSR Python map, without simulation. `rtest --show
--interfaces` describes stream bindings, and `rtest --show` displays the
scenario/result inventory. The 10 ns option is a fallback; the authored 7/10/4 ns clock periods remain
in force unless a scenario explicitly selects another supported clock test.
Open `dv/rtl/functional/scenarios/timing.py` for shared CSR encoding and
snapshot utilities, and read the authored `timing_recovery/interpolation.py`
scenario for the verified vector replay. The `FixedTiming` reference predicts
internal state for snapshot checks; the interpolation output scoreboard uses
the sealed Model vector. Other scenarios retain their authored predictions. The simulator executes the actual RTL. `gearbox_order` uses unique sample
codes and factor four; `async_clocks` uses independent clock periods and
factor one. These are scenario-specific elaborations, not a proof of every
possible parameter value.

Start with a single instrumented smoke test. Inspect its actual events.

```bash
fx rtest --run --test smoke --coverage
fx rtest --show --test smoke
fx rtest --report --test smoke
fx rtest --view --test smoke
```

`rtest --run --test smoke --coverage` compiles and simulates the actual
selected RTL using Cocotb/Verilator and records native coverage. `--show`
reads its saved result. `--test smoke` selects only the smoke scenario;
this selection is remembered. Under `dv/rtl/functional/interfaces/$ITF/results/smoke/`, inspect `run.json`,
`control.jsonl`, `config.json`, and the input/expected/actual records. A
requested transfer is not necessarily an accepted transfer. Check that the
scenario actually makes positive checks and compares observed I/Q data.

### Replay the verified interpolation workload

The independent Python Model Test at
`dv/model/scenarios/components/interpolation.py` publishes
`dv/model/results/python/vectors/interpolation-1.json` only after its checks.
The RTL importer is `dv/rtl/functional/scenarios/timing_recovery/interpolation.py`.
It reads the data through `support.export.read_vectors`, converts signed I/Q
codes with `wire_records` and uses the exported expectations in the scoreboard.
It also specifies the gearbox and samples-per-symbol parameter values and
checks the CSR snapshots; it does not derive expected outputs from RTL.

```bash
python -m json.tool dv/model/results/python/vectors/interpolation-1.json
cat dv/rtl/functional/scenarios/timing_recovery/interpolation.py
fx rtest --run --test interpolation --seed 1 --coverage --itf "$ITF"
fx rtest --show --test interpolation --itf "$ITF"
RESULT="dv/rtl/functional/interfaces/$ITF/results/interpolation"
python -m json.tool "$RESULT/run.json"
python -m json.tool "$RESULT/config.json"
cat "$RESULT/control.jsonl"
find "$RESULT" -maxdepth 2 -type f | sort
```

Compare the twelve accepted I/Q samples and three independently expected
symbols with the actual outputs. The runtime can wait on independent clock
domains; the scenario does not assume one output per input. The backend
checks the Model seal separately from the local data reader. Other scenarios
such as `async_clocks`, `source_switch` and `backpressure` exercise different
control and transfer contracts; the full catalogue below includes them.

Now execute the entire accepted scenario catalogue, including nested authored
scenario modules. The smoke case is deliberately included again in the complete
matrix; a scenario is not omitted because its name is absent from an old list.

```bash
(
    set -euo pipefail
    catalogue=$(fx rtest --show --all --json --itf "$ITF")
    names=$(python -c 'import json,sys; d=json.load(sys.stdin); t=d["tests"]; assert t and set(t)==set(d["scenarios"]); assert all(d["scenarios"][n]=="CLEAN" for n in t); print("\n".join(t))' <<< "$catalogue")
    mapfile -t SCENARIOS <<< "$names"
    for scenario in "${SCENARIOS[@]}"; do
        fx rtest --run --test "$scenario" --coverage --itf "$ITF"
    done
)
fx rtest --summary --all
fx trace --run --level L2
fx trace --show --level L2
fx coverage --run
fx coverage --validate
fx coverage --show
```

`rtest --summary --all` ignores the remembered scenario and interface filters.
It tells you which simulations ran, but does not establish which requirements
those simulations verify. `trace --run --level L2` explicitly joins the
current L1 links to the observed, sealed RTL execution records for `$ITF`.
It records the result without rerunning simulations; `trace --show` displays
the Model and RTL outcomes next to the corresponding Testplan objectives.

```mermaid
flowchart LR
  TP[DEMO-TP-003] --> S[smoke]
  TP --> G[gearbox_order]
  TP --> T[tx_loopback]
  TP --> A[async_clocks]
  S --> R[Sealed RTL run records]
  G --> R
  T --> R
  A --> R
  R --> L[Trace L2 for selected interface]
  L --> Q[Qualification L2]
```

Open `spec/testplan.yaml` and follow `DEMO-TP-003`. All four allocated
scenarios must have observed, current PASS records with positive executed
checks; if even one is `NOT_RUN`, `FAILED`, `TIMEOUT`, `STALE` or `INVALID`,
the allocation is not covered. Trace also checks that every authored scenario
has a current passing execution, even if it is not linked to a Testplan item.

The report can be recorded while issues remain; its Evidence can be CLEAN
without all allocations being covered. Resolve the issue, rerun only the
necessary tests, then explicitly regenerate Trace L2. The original L1 report
and attestation are not rewritten. No new workspace selection is needed.
Trace inherits the current runtime scope. Select the L2 scope once through
Config or Trace, and inspect it with `fx config --show --options` when needed.

`coverage
--run` merges the native instrumented databases; `--validate` checks the saved
aggregate, and `--show` reads it. Coverage merges real databases from the instrumented scenario executions.
Inspect uncovered points and relate them to the intended scenarios. Current L2
requires measured current coverage for the full scenario inventory; no numeric
threshold is specified by the policy. A coverage percentage is not a proof of
functional completeness.

<a name="9-formally-verify-csr-accessibility-and-top-connectivity"></a>

## 🛡️ 9. Formally verify CSR accessibility and top connectivity

The register maps and generated interface/filelist are already in place. For
L2, you do not need to author any assertion or harness: FlexSoC generates
CSR properties from the accepted HJSON and verifies the generated register
core, bus wrapper and actual top.

```bash
fx formal --setup
cat "$RUN/dv/rtl/formal/formal.json"
# Review the default configuration; no fixture configuration is copied.
fx formal --validate
fx formal -h
fx formal --run --scope csr
fx formal --summary --scope csr --require-eligible
fx formal --show --scope csr
```

`formal --setup` creates `formal.json` and the formal-only source directories.
This file is a required accepted input in the present implementation, but it
is generated automatically and requires no hand editing for the ordinary CSR
flow. It is not another IP specification. The default configuration is:

```json
{
  "schema_version": 1,
  "depth": 32,
  "timeout_s": 120,
  "response_cycles": 12,
  "ip_top": null,
  "ip_targets": {}
}
```

| Field | Role |
| --- | --- |
| `schema_version` | Version of the configuration format |
| `depth` | Default finite search/induction budget, not the length of an unbounded proof |
| `timeout_s` | Per-job solver time budget |
| `response_cycles` | CSR response deadline in modeled cycles |
| `ip_top` | Optional authored IP proof top; null selects the normal generated top |
| `ip_targets` | Optional grouping of authored IP properties; empty means no explicit partition |

`--validate` accepts that configuration and any authored HDL; `--run` invokes
actual SBY prove and cover jobs; `--summary --require-eligible` checks current
CSR acceptance and returns nonzero if it is not satisfied. `--show` displays
per-property results and native artifact references.

```mermaid
flowchart TD
  H[Accepted CSR HJSON] --> T[CSR property and harness templates]
  F[Accepted RTL filelist] --> J[Formal source assembly]
  T --> J
  C[formal.json: default budgets] --> J
  J --> S[sources.f and job.sby]
  S --> Y[Yosys read_slang and SBY]
  Y --> P[Proof and cover results]
  P --> E[Evidence and CSR acceptance]
```

The internal `src/flexsoc/templates/dv/rtl/formal/sources.f.j2` renders a
Slang command file called `sources.f` for each proof attempt. It lists ordered
absolute HDL paths and include directories with Slang-compatible quoting.
The SBY script uses `read_slang --top ... -F ../../sources.f`. This is not the
functional `flist/rtl.f` and not an authored workspace input; it combines the
actual RTL closure and the appropriate generated or authored proof collateral.

FlexSoC records it with the native job for reproducibility. Never copy or edit
it in a tutorial. The small template avoids injecting quoted file paths into
the Yosys script parser; it is not a second filelist stage.

For Multi, the selected interface has five targets (prove + cover for each):

| Target | Actual check |
| --- | --- |
| `csr_core_adc` / `csr_core_dsp` | Register decode, reset/access semantics, fields, hardware connections and storage transitions |
| `csr_adc` / `csr_dsp` | Correct legal bus request and response, address/direction/data transport, no duplicated access, bounded response |
| `csr_top` | Actual generated top's bus, clock/reset and CSR-to-core connectivity, successful access reachability |

A symbolic master executes legal aligned full-word accesses, with one
outstanding transaction and immediate acceptance of the response. The default
response deadline is 12 cycles. This is a useful access contract, not full bus
protocol certification, partial-write verification or arbitrary concurrent
master behavior.

RegGen metadata supplies the expected field semantics;
FORMAL checks the real RTL, not a duplicate functional DUT. SBY executes
SMT/Bitwuzla (ABC PDR for AXI-Lite transport prove); cover witnesses demonstrate
reachability. BMC without a counterexample is not an unbounded proof.

Inspect one property and its source/native trace in `--show` and in
`dv/rtl/formal/results/`. A required `UNKNOWN`, `TIMEOUT`, `FAILED`, missing
obligation or stale Evidence cannot satisfy the CSR eligibility gate.
Compare the time and budget columns to find an expensive proof rather than
blindly raising depth or timeout. See the [FORMAL guide](../reference/07_formal_verification.md)
for the precise supported register policies and limitations.

> **Checkpoint:** Explain why a successful CSR access proof plus functional
> RTL simulation is different from proving the entire timing recovery design.

<a name="10-evaluate-qualification-and-publish-a-scoped-l2-release"></a>

## 🛡️ 10. Evaluate qualification and publish a scoped L2 release

> **🔎 Engineering checkpoint.** Check the selected interface and current required Evidence. A release must not include unverified transports.

Qualification consumes recorded results; it never runs the missing producers.
First inspect evidence and close CDC/RDC using the genuine review process.
`evidence --summary` reports accepted and recorded artifacts, their integrity
and freshness; it lists only discovered records and seals, not future stages.
CLEAN Evidence does not imply a technical PASS. The two
review gates and the FORMAL eligibility check below are read-only exit-code
checks. `qualify --run` evaluates all mandatory gates and records the decision;
`--show` displays the result and reported blockers.

```bash
fx evidence --summary
fx cdc --summary --require-closed
fx rdc --summary --require-closed
fx formal --summary --scope csr --require-eligible
fx trace --summary --level L2
fx qualify --run --level L2 --itf "$ITF"
fx qualify --show --level L2 --itf "$ITF"
```

The expected final status is `QUALIFIED` only when **every** L2 gate passes.
Read the actual checks and issues, including L1, accepted CSR and RTL,
Graph/Filelist, SDC, Lint, CDC/RDC closure, FORMAL CSR, RTL tests/Trace and
measured coverage.

Current policy is `flexsoc-l2-v4`. For example, even with FORMAL `ELIGIBLE`, CDC/RDC `REVIEW/OPEN`
blocks L2. Do not assume Multi is qualified before running these gates.
No report is to be edited to pass the gate.

Only after a successful L2 attestation, save and reload:

```bash
fx package --save --level L2 --itf "$ITF" --library "$LIB"
RELEASE="$LIB/demo/1.0.0"
RESTORED="${RUN}_l2_reloaded"
fx package --load "$RELEASE" --ws "$RESTORED" --level L2 --itf "$ITF"
cd "$RESTORED"
fx config --itf "$ITF"
fx qualify --show --level L1 --itf "$ITF"
fx qualify --show --level L2 --itf "$ITF"
fx lint --run --tool slang --itf "$ITF"
fx rtest --run --test smoke --coverage --itf "$ITF"
fx rtest --show --test smoke --itf "$ITF"
fx coverage --run --itf "$ITF"
cd "$RUN"
fx qualify --show --level L2 --itf "$ITF"
```

`package --save` consumes the selected qualified run and writes a directory
release. `--load` verifies it, creates a **different** workspace without changing shell context; its one `--ws` supplies that new destination. The explicit directory changes switch to the restored and then original workspace. Inspect `$RELEASE/.fx/manifest.json` and the referenced attestation.
Package verifies archived bytes and records external dependency fingerprints;
it is not a self-contained toolchain. A matching toolchain and dependency closure should restore current
`QUALIFIED` L1 and L2. A `HISTORICAL` Load is not current qualification: inspect
the reported incompatibility before continuing. New executions in the restored
workspace can make its attestation stale; the original run and sealed release
remain unchanged. Save refuses replacement by default. The SoC team receives a scoped, traceable IP with an
explicit integration contract, not a certificate of physical signoff.

<a name="11-extend-to-another-interface-or-change-the-design"></a>

## 📡 11. Extend to another interface, or change the design

Repeat the interface-specific steps for `tlul` and `axi_lite` (using the same
common authored sources, not copying them again). Repeat any required reviews
for the actual generated tops; do not reuse report-local IDs across interfaces.
Run Trace L2 separately for each interface after its RTL tests.

The shared L1 evidence can be evaluated for the new scope, but explicitly
qualify L1 for `--itf all` before L2/all. Qualify and package `--itf all` only
when all three interface-specific sets and the common evidence are current.

For automated reproduction after the manual review, run the existing native tests:

```bash
cd "$REPO"
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/test_dsp_reference_workflows.py -k multi
```

When a source changes, use read-only `--summary` / `--show` and `fx evidence
--summary` to locate stale dependencies; validate changed authored sources
and explicitly regenerate the affected outputs in dependency order. Use a new
release version/destination for a new publication. See the [stage reference](../reference/01_lifecycle_and_evidence.md),
[qualification policy](../reference/12_trace_qualification_release_and_reporting.md#qualification) and [package contract](../reference/12_trace_qualification_release_and_reporting.md#package).

### Optional: author an IP property

The ordinary CSR path above intentionally does not copy any fixture FORMAL
sources. If you later want to try an IP-specific proof, inspect one example,
then copy its checker and bind into the scaffolded directories as an editing
exercise. Do this in a separate experiment or after completing the CSR release;
changing accepted FORMAL inputs makes previous results stale.

```bash
cp "$FIXTURE/dv/rtl/formal/vip/demo_gearbox_assert_fpv.sv" "$RUN/dv/rtl/formal/vip/"
cp "$FIXTURE/dv/rtl/formal/tb/demo_gearbox_bind_fpv.sv" "$RUN/dv/rtl/formal/tb/"
fx formal --validate
# Optional experiment, not part of the L2 sequence:
fx formal --run --scope ip
```

Read `WordStable_A`: an outstanding packed word must remain stable under
backpressure. The bind attaches the checker to the real Gearbox; the property
is not inserted in functional RTL. With default `ip_targets` the target is
`ip`; the integrated multi-clock proof may time out. Do not label it proven
without a conclusive native result. Restore or finish the authored changes,
validate and regenerate CSR Evidence before attempting L2 again.

The Multi fixture `formal.json` describes four optional integrated IP targets.
The runner copies it when using that fixture. The manual CSR-only flow uses
the generated defaults; no custom proof configuration is required here.

### Final engineering handover

Before calling the IP qualified, be able to answer: What specification and
parameters were tested? Which bus and clock/reset contracts were verified?
Which evidence is current and which obligations remain outside scope? Where
are the actual results, reviewed findings and package manifest? The point
of FlexSoC is to make those answers reproducible, not just to print PASS.


<a name="12-replay-the-verified-interpolation-vector-through-the-asic-boundaries"></a>

## 📡 12. Replay the verified interpolation vector through the ASIC boundaries

> **🔎 Engineering checkpoint.** Track the exact vector, netlist and analysis context at each abstraction boundary.

Use the [Single ASIC continuation](02_single_clock_dsp.md#asic-continuation-from-one-verified-vector-to-l4)
with a separate current Multi TL-UL workspace, not a Single `demo/1.0.0` run.
Repeat the interface-specific RTL prerequisites if the initial lab used
RegIface, including RTL Tests for the selected workload. Verify the current
workspace selection and create private release destinations before following
that chapter. Select `TEST=interpolation` instead of `impulse_response`.

```bash
cd "$RUN"
LAB=$(mktemp -d "$REPO/workspace/multi-asic-release.XXXXXX")
```

The Python Model Test exports twelve signed I/Q records and three independent
expected symbols at seed 1. The RTL scenario performs clocked transfers and
retains its hardware-specific checks. Verify the sealed vector identity.

Inspect all TX (7 ns), ADC (10 ns) and DSP (4 ns) clocks and SDC before SYN.
Use the same explicit SYN, STA, GLS, EQY, power and Fusion commands from the
Single chapter, with the Multi workspace and selected test.

A positive slack
at one endpoint does not imply multi-domain closure. Do not silently relax
clocks or declare crossings false. Only continue to IMPL and L4 after reviewing
actual mapped results. Keep distinct release libraries and report all remaining
physical and engineering obligations. Native closure is not assumed.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. What happens to sample-indexed state when a transfer is stalled?
2. Why is a two-flop synchronizer unsuitable for an arbitrary multi-bit I/Q payload?
3. How does a changed transport or selected interpolation workload change the evidence scope?

[↑ Return to the tutorial index](readme.md)
