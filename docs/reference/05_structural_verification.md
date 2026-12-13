<a name="structural-verification-lint-cdc-and-rdc"></a>

# 🔀 Structural verification: Lint, CDC and RDC

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Structural verification · L2*

**🎯 At a glance.** Identify source diagnostics and structural clock/reset crossing risks, then make an explicit engineering review decision.

**🎓 Learning objectives.** Interpret Lint, CDC and RDC findings with the actual design structure and clock/reset intent. Distinguish a recognized protection pattern from protocol correctness.

The structural checks consume the selected elaboration. Lint reports native
analyzer diagnostics; CDC screens clock-domain crossings; RDC screens reset-
domain crossings, including independent resets within one clock domain.
These are independent operations, not interchangeable interpretations of a
single result. Read [RTL design](04_rtl_design.md) first for source closure,
Graph and clock/reset intent.

## 🧭 In this chapter

- [🧠 1. Engineering background](#1-engineering-background)
- [📥 2. Analysis architecture and common prerequisites](#2-analysis-architecture-and-common-prerequisites)
- [🩺 3. Lint: native analyzer diagnostics](#3-lint-native-analyzer-diagnostics)
- [🔀 4. Shared CDC/RDC structural extraction](#4-shared-cdcrdc-structural-extraction)
- [🔀 5. CDC: clock-domain crossings](#5-cdc-clock-domain-crossings)
- [🔀 6. RDC: reset-domain crossings](#6-rdc-reset-domain-crossings)
- [📊 7. Results, source tracing and review closure](#7-results-source-tracing-and-review-closure)
- [⚠️ 8. Practical triage and limitations](#8-practical-triage-and-limitations)
- [🔗 9. Technical references](#9-technical-references)

---

<a name="1-engineering-background"></a>

## 🧠 1. Engineering background

A sequential element samples data in an aperture around its active clock
edge. An asynchronous input can violate setup or hold and produce
metastability; digital RTL simulation does not characterize the resulting
analog behavior.

A direct receiving synchronizer chain gives the first stage
time to resolve, reducing the probability of propagation. It does not
establish a numerical mean time between failures without cell, frequency,
activity and physical timing data. Short events can still be lost.

Synchronizing each bit of a vector independently does not preserve the
word's coherency. Use an appropriate handshake, stable bundled-data contract
or asynchronous FIFO, and verify ordering, capacity, reset and event spacing.

```mermaid
flowchart LR
    A[Source register: clock A] --> S1[First receiving stage: clock B]
    S1 --> S2[Second receiving stage: clock B]
    S2 --> C[Destination logic]
    S1 -. Unsafe functional tap .-> H[Potential hazard]
```

A reset can asynchronously change a register output even when its destination
uses the same clock. Reset assertion and release are distinct: asynchronous
assertion with local synchronized release is a common design choice, but
requires recovery/removal timing and correct clock/reset intent. Independent
reset domains may require traffic quiescence, isolation, acknowledgement or
ordered restart. Reset port names and shared clock frequency do not establish
these guarantees.

```mermaid
flowchart LR
    A[Source register: reset A] --> B[Receiver: reset B]
    C[Common clock] --> A
    C --> B
    RA[Reset A assertion] --> A
    RB[Independent reset B] --> B
    A -. Asynchronous data change .-> B
```

<a name="2-analysis-architecture-and-common-prerequisites"></a>

## 📥 2. Analysis architecture and common prerequisites

```mermaid
flowchart TD
    C[Config and RTL] --> F[Current Filelist]
    F --> L[Independent native linters]
    F --> G[Current Graph]
    G --> X[Shared structural extraction]
    C --> X
    X --> CDC[CDC rules]
    X --> RDC[RDC rules]
    CDC --> CR[CDC technical record]
    RDC --> RR[RDC technical record]
    CR --> CL[CDC review ledger]
    RR --> RL[RDC review ledger]
    L --> Q[L2 qualification policy]
    CL --> Q
    RL --> Q
```

From the repository root select the workspace with `FLEXSOC_WS` and one
interface with `fx config --itf tlul`. First generate the appropriate top,
then Filelist and Graph explicitly. Lint requires a current Filelist but not
Graph; CDC and RDC require the current Graph, which verifies Filelist and live
source/include closure. SDC is not a direct prerequisite of CDC/RDC. None of
these analyses implicitly executes an upstream stage or repairs its records.

```bash
fx flist --validate
fx graph --validate
fx lint --run --tool all
fx lint --validate
fx cdc --run
fx cdc --validate
fx rdc --run
fx rdc --validate
```

An explicit run can produce a technical FAIL; do not use a failing command's
exit status alone to decide whether an intact report exists. Diagnose it
before attempting qualification. Source or Config changes may require new
Filelist and Graph production, not just another crossing run.

<a name="3-lint-native-analyzer-diagnostics"></a>

## 🩺 3. Lint: native analyzer diagnostics

<a name="lint"></a>

The `LintTask` owns execution and normalized diagnostics. It does not infer a
functional scoreboard from warnings or write Graph artifacts. Each analyzer
runs independently and retains its own output set.

| `--tool` | Native operation | Native data |
| --- | --- | --- |
| `slang` (run default) | Single-unit elaboration, selected top, `-DSYNTHESIS`, `-Weverything`, `--error-limit=0` | `diagnostics.json` |
| `verilator` | `--lint-only --sv -DSYNTHESIS -Wno-fatal -Wall`, selected top | `diagnostics.sarif` |
| `verible-syntax` | Parse each resolved source independently | `results.json` and per-file logs |
| `verible-lint` | File-scoped `--ruleset=all` | `results.json` and per-file logs |
| `all` | Execute or inspect the four analyzers | Independent records |

Slang and Verilator use the selected source closure; Verible is file-scoped,
not a substitute for elaboration. The native invocations use a 300-second
process timeout (see producer for command-specific handling). A tool may
successfully produce warnings; a Verible lint exit code 1 with parsed findings
is valid analysis, not a simulator failure.

A compiler failure, timeout,
missing tool or missing/malformed diagnostics must not be interpreted as
warning-free RTL. The normalized analysis status `PASS` means analysis
completed, not that every diagnostic is acceptable for L2.

### CLI reference

| Option | Effect |
| --- | --- |
| `--run` | Execute selected native analyzer(s) |
| `--validate` | Check recorded tool evidence and live source freshness, then renew the current seal; stale or historical results require a run |
| `--summary` | Read saved tool counts (default read action) |
| `--show` | Read full diagnostics with file and source coordinates |
| `--tool` | One analyzer or `all` |
| `--itf` | `reg_iface`, `tlul`, `axi_lite`, `axi`, or `all` |
| `--priority` | `P0`, `P1`, `P2`, `P3`, comma-separated choices or `all`; view filter |
| `--owner` | `ip`, `common`, `all`; view filter |
| `--report` | Offline HTML from existing results |
| `--view` | Generate HTML and request opening |
| `--report-output PATH` | Independent report output directory |
| `--project-root PATH` | Repository containing source dependencies |

The shared flags `--ws`, `--json`, `--plain`, `--rich`, `--isolated`, `--all`,
`--log`, `-h` / `--help` follow the [workspace contract](../03_workspace.md).
`--all` ignores saved view scope; it is not an alias for `--tool all` on run.
Filters are for reading, not suppressing production diagnostics. HTML
reports do not run the tools; use `--show` for owner/priority inspection.

```bash
fx lint --run --tool slang
fx lint --run --tool verilator
fx lint --run --tool verible-syntax
fx lint --run --tool verible-lint
fx lint --validate --tool all
fx lint --show --tool all --priority P0,P1 --owner ip
fx lint --view
```

### Priority policy and ownership

The tracked policy is `src/flexsoc/tasks/design/rtl/lint/priority-map.json`.
It contains `default` and `tools`, with `P0`–`P3` lists for Slang, Verilator
and Verible lint. Error/fatal severity always maps to P0; unlisted
non-errors use the policy default (P2). Native severity and code are
preserved. Duplicate/noncanonical codes or invalid groups are rejected.

Changing a priority is a repository policy decision, not a waiver of an
observed diagnostic. The catalog is inspected independently of the workspace:

```bash
fx lint catalog --tool slang
fx lint catalog --tool verilator --priority P1
fx lint catalog --tool verible-lint --json
```

Catalog options are `--tool` (default `all`), `--priority` (one priority or
`all`, default `all`), `--json`, `--plain`, `-h` / `--help`. Syntax parsing has
no separate named style-rule catalog. A tracked code may be historical; the
inventory does not prove which warnings the locked binary can emit.

Each diagnostic records tool, native code and severity, priority, owner,
message and source coordinates. Workspace-authored sources are generally `ip`;
shared dependency paths and external/vendor sources are `common`. The latter
classification does not automatically make a warning safe. Findings from
separate analyzers are retained, even for the same source line.

### Files and interpretation

```text
 dv/rtl/lint/<itf>/<tool>/
 ├── summary.json
 ├── tool.log
 ├── diagnostics.json | diagnostics.sarif | results.json
 └── <source-hash>.log                  Verible per-file logs
```

Each tool has its own `dv/rtl/lint/<itf>/<tool>` Evidence key. A run of one
analyzer does not replace the others; missing tools are NOT_RUN until
executed. Inspect the complete recorded set for the qualification policy.
A clean seal is distinct from warnings and technical execution success.

For a width diagnostic inspect the actual expression widths and signed
extension; for a missing module check Filelist and vendored inputs. Do not
change warnings globally just to obtain green summaries.

<a name="4-shared-cdcrdc-structural-extraction"></a>

## 🔀 4. Shared CDC/RDC structural extraction

The reader consumes lossless Slang `ast.json.gz` (or historical `ast.json`), compact `graph.json`, `rtl.f`, its
manifest and `.fx/settings.json`. The producer verifies the snapshot
again before publication. CDC also consumes its optional authored intent
file; changing it does not invalidate RDC. Each scope has independent
technical and review records. Current schema identities are
`flexsoc.cdc.slang.v11` and `flexsoc.rdc.slang.v10`.

The shared engine follows elaborated registers, event controls, instance
ports, aliases, assignment dependencies and static lane identities. It
normalizes supported integral typedefs, nested packed records and bounded
fixed arrays (up to 256-bit supported layouts), static slices, members,
concatenations and width-preserving bindings. Dynamic selections widen
conservatively; unknown, mixed or overlapping drivers remain ambiguous.

Constant-false branches are excluded. Fitting resolved enum/parameter values
can represent reset constants. A simple unconditional combinational
assignment may be transparent; conditional or computed logic is not treated
as a wire. Function calls retain argument and conservative external-read
relationships.

Unsupported procedural control, wider/opaque layouts,
sequential blocking writes, memories and function effects can leave coverage
gaps. Latches contribute possible data and enable dependencies, not a timing
model. There is no Yosys fallback or native simulation in these Tasks.

### Common crossing CLI reference

| Option | Effect for `cdc` and `rdc` |
| --- | --- |
| `--run` | Execute independent structural rules on the saved Graph |
| `--validate` | Check and renew current recorded Evidence; does not execute the analysis or accept modified results |
| `--summary` | Read counts and engineering closure (default) |
| `--show` | Read rule inventory and bounded finding previews |
| `--debug ID` | Read one rule, finding, crossing or review target |
| `--docs` | Rule descriptions without workspace; combine with `--debug RULE` |
| `--accept ID` / `--revoke ID` | Explicit decisions on eligible current targets |
| `-m`, `--message TEXT` | Mandatory nonempty rationale for a decision |
| `--reviewer TEXT` | Reviewer metadata; default local account |
| `--reference TEXT` | Supporting verification reference; optional |
| `--require-closed` / `--no-require-closed` | With summary, enforce reviewed closure or disable that exit gate |
| `--itf` | One `reg_iface`, `tlul`, `axi_lite`, `axi` |
| `--project-root PATH` | Repository root for Graph dependency verification |
| `--report`, `--view`, `--report-output PATH` | Existing-result HTML generation, optional opening/output destination |

The shared `--ws`, `--json`, `--isolated`, `--all`, `--rich`, `--plain`, `--log`,
`-h` and `--help` flags have the [common CLI semantics](../03_workspace.md).
Select one action. No setup, authoring of an extraction script or tool
invocation is required. `--run` returns nonzero on technical FAIL or invalid
execution; a completed REVIEW returns zero. `--validate` checks availability
and freshness, then renews the unchanged seal; it can succeed for a recorded technical FAIL. A read-only
inspection is not a waiver. `--docs` describes rule purposes, not closure.

<a name="5-cdc-clock-domain-crossings"></a>

## 🔀 5. CDC: clock-domain crossings

> [!NOTE]
> A recognized crossing pattern is a structural observation. It is not a proof of analog metastability behavior, pulse capture or asynchronous protocol correctness.

<a name="cdc"></a>

### Clock intent and structural classification

`clock_domains` identifies clocks and resets; `clock_relationships` declares
pairs as synchronous or asynchronous. CDC does not default unspecified pairs
to asynchronous: they are reviewable, unlike the provisional grouping policy
in generated SDC. Opposite edges of the same normalized clock and explicitly
synchronous paths need timing review rather than an asynchronous-chain
claim. Config `input_clock_domains` and verification stream bindings express
external launch intent for data ports. A receiving register clock is not
proof of the external source clock; CDC-018 reports mismatches and missing
intent separately from internal register-to-register crossing counts.

```mermaid
sequenceDiagram
    participant A as Source clock domain
    participant B as Destination clock domain
    Note over A: Hold payload stable while request is outstanding
    A->>B: Synchronize request toggle
    Note over B: Capture payload after qualified control
    B-->>A: Synchronize acknowledge toggle
    Note over A: Permit next payload only after acknowledgement
```

This mailbox sketch describes the design obligation, not a proven protocol.
The rule engine distinguishes observed scalar receiving chains, candidate
bundled-data control, registered Gray paths, FIFO storage and timed paths.
An established direct asynchronous scalar transfer without sufficient stages
fails CDC-005; a proven unsafe first-stage functional tap fails CDC-006.

Incomplete extraction or unknown intent remains REVIEW rather than a guessed
failure or success. Direct-chain depth and reset compatibility are separate.
Multiple or mixed drivers do not qualify a direct stage.

### Rule catalog

| Rule | Check | Scope and interpretation |
| --- | --- | --- |
| CDC-001 | Clock domain identification | Resolve sequential clock events and normalized domains; review incomplete or unresolved events. |
| CDC-002 | Clock relationship validation | Compare observed distinct-clock pairs with declared relationships; review unspecified pairs. Timed paths still require STA. |
| CDC-003 | Unknown clock domain | Compare normalized origins with declared boundary clocks; review unknown or undeclared origins. |
| CDC-004 | Inter-clock dependency and protection screening | Inventory inter-clock register dependencies, classify receiving topology; fail established chain violations, review remaining protocol and physical obligations. |
| CDC-005 | Candidate synchronizer depth | Inspect direct receiving stages for adequate depth; report missing or insufficient candidate chains. |
| CDC-006 | First-stage consumer screening | Inspect first-stage consumers; fail an established unsafe tap of a receiving synchronizer. |
| CDC-007 | Non-direct candidate stage path screening | Inspect non-direct interstage dependencies; review logic or unresolved stage paths. |
| CDC-008 | Multi-bit crossing screening | Inventory multi-bit and unknown-width transfers; recognize qualified direct Gray or mailbox topology without claiming protocol proof. |
| CDC-009 | Multi-bit synchronization coherency | Inspect split launch groups and multiple-source receiving vectors; review coherence unless the entire group has qualified structural protection. |
| CDC-010 | Synchronized capture control screening | Inspect guards/selectors for synchronized capture controls; matched mailbox guards establish the observed topology, not timing. |
| CDC-011 | Candidate synchronized path reconvergence | Inspect reconvergence of synchronized paths; review independent paths whose temporal coherence is not established. |
| CDC-012 | Combinational dependency before receiving stage | Inspect combinational dependencies before receiving stages; review glitch and stability risks. |
| CDC-013 | Combinational clock driver screening | Inspect combinational clock drivers; review possible clock glitches, not physical glitch signoff. |
| CDC-014 | Handshake and toggle-pulse candidates | PASS for matched structural toggle/ACK guards; review unqualified handshakes and toggle/XOR candidates. Protocol liveness, event spacing, timing and reset recovery remain obligations. |
| CDC-015 | Registered Gray encoding candidate | PASS for recognized unit-step updates and qualified receiving chain; otherwise review. Initial alignment, reset transitions and physical skew remain obligations. |
| CDC-016 | Gray pointer chains and dual-clock storage candidates | Inspect reciprocal pointer chains and dual-clock storage associations; review FIFO ordering, full/empty and data validity. |
| CDC-017 | Static signal intent | Compare authored static intent against observed inputs; missing intent is NOT_RUN, empty intent is not applicable; invalid declarations fail. |
| CDC-018 | IP boundary clock/stream intent consistency | Compare boundary clock and stream declarations against saved Graph port facts; review unresolved or mismatched intent, not inferred external launch clocks. |

### Protection labels and remaining obligations

| CDC-004 protection | Interpretation |
| --- | --- |
| `DIRECT_CHAIN` | Direct receiving stages observed |
| `RESET_UNRESOLVED` / `RESET_MISMATCH` | Chain observed, reset compatibility unresolved or different |
| `PRELOGIC_CHAIN` | Receiving chain after combinational launch logic; stability/glitch obligation |
| `BUNDLED_DATA_CANDIDATE` | Synchronized control associated with capture; protocol unproven |
| `MAILBOX_TOPOLOGY` | Correlated payload and request/acknowledge guards with direct chains |
| `FIFO_POINTER_CHAIN` | Recognized registered Gray progression and compatible chain |
| `FIFO_POINTER_CANDIDATE` | Reciprocal direct chain and storage association, encoding not established |
| `FIFO_STORAGE_CANDIDATE` | Observed pointer-indexed dual-clock data path |
| `TIMED_PATH` | Timing relationship; STA obligation |
| `NOT_ESTABLISHED` | No supported protection recognized |

Review every write that consumes the crossing payload, not a guard attached
to a different register or write. The qualified mailbox topology requires
matched toggle initialization, local resets, direct chains, single full
non-reset writes and request/acknowledge guards. A delayed-XOR toggle pulse
candidate still requires spacing, no loss/duplication and reset alignment.

Independent receive lanes and reconvergence require coherence analysis;
separate bit synchronizers are not a bus protocol.

Gray recognition includes exact width-preserving XOR/right-shift encoding
and restricted straight-line automatic functions; a bounded evaluator can
check unsigned functions of 2–8 bits for bijectivity, zero initialization and
cyclic one-bit progression. Matched unit-step binary/Gray updates and reset
values are required for sequence assessment. Initial alignment, physical skew
and reset transitions remain obligations.

Reciprocal equal-width direct
pointer chains alone do not prove a FIFO. A storage candidate also needs
observed pointer-indexed writes and a registered receiver of the same array
with matching opposite-domain address dependencies. `encoding_recognized:
false` must not be interpreted as Gray. Full/empty correctness, ordering,
capacity and memory/read variants remain unproven.

### Optional static input intent

`dv/rtl/cdc/<itf>/intent.tcl` may declare static input intent for CDC-017. This
is a literal restricted parser, not general Tcl or an assertion evaluator:

```tcl
accellera_cdc::set_module -name demo
accellera_cdc::set_port -name sample_i -direction input -cdc_static clk_i
```

Use the actual elaborated top, existing data input and declared clock inputs.
Multiple clocks can use `{clk_a clk_b}`. Whole-line comments and backslash
continuations are accepted; optional `-type data` follows `-direction input`.
Unknown commands/options, substitutions, duplicate declarations and wrong
module names are rejected.

Missing intent is NOT_RUN, empty applicable intent
is N/A, invalid references fail. A valid declaration creates a behavioral
obligation, never suppresses a crossing. The user owns the file; CDC does not
create or edit it.

<a name="6-rdc-reset-domain-crossings"></a>

## 🔀 6. RDC: reset-domain crossings

<a name="rdc"></a>

RDC uses the same structural design snapshot with independent rules. Config
`reset_groups` expresses coordinated external reset epochs, not physical
identity of distinct reset pins. Such observed paths are marked
`COORDINATED_EPOCH` and still require quiesce/assert/release/restart review.
Reset distribution topology is distinct from crossing data between domains.

```mermaid
sequenceDiagram
    participant E as Reset coordinator
    participant A as Domain A
    participant B as Domain B
    E->>A: Quiesce source traffic
    E->>B: Block or drain receiving traffic
    E->>A: Assert reset
    E->>B: Assert coordinated reset
    E->>A: Release through local clock logic
    E->>B: Release through local clock logic
    Note over A,B: Verify restart conditions before new transfers
```

This is an illustrative coordinated reset protocol; FlexSoC does not infer
or synthesize it from `reset_groups`. Verify the actual architecture.

| Reset classification | Meaning |
| --- | --- |
| `asynchronous` | Resolved asynchronous reset event |
| `synchronous` | Resolved declared or independently observed reset in supported synchronous constant branch |
| `no_observed_reset` | No reset found in supported extraction, not proof of intentionally resetless RTL |
| `unresolved` | Incomplete reset or event classification |

Synchronous reset recognition requires a complete single-clock process and
a declared boundary reset or resolved internal reset with consistent polarity.
Supported forms include a simple first branch and unconditional final
constant override with nonblocking target writes. Ordinary enables are not
resets. A selected internal reset lane keeps its own identity. Exact scalar
aliases/inversions of a generated gate can share that gate's origin and
polarity; different gates with identical fan-in remain distinct. The
`generated_reset_assertions` inventory relates local release chains to a
common assertion without merging their downstream domains.

### Rule catalog

| Rule | Check | Scope and interpretation |
| --- | --- | --- |
| RDC-001 | Reset event and domain identification | Identify asynchronous reset events, including exact scalar aliases of an observed generated gate; review unresolved event identities. |
| RDC-002 | Reset polarity consistency | Compare observed reset edges with declared active polarity; fail inconsistent declared polarity. |
| RDC-003 | Unknown reset domain | Identify unresolved or undeclared reset origins; recognize generated gates with resolved declared boundary fan-in. Assertion safety remains in RDC-012/013. |
| RDC-004 | Boundary reset type screening | Inspect boundary inputs used as asynchronous resets; FAIL for a declared clock driving reset, REVIEW for undeclared reset inputs. |
| RDC-005 | Direct asynchronous reset release screening | Inspect direct asynchronous reset use; review external release synchronization. |
| RDC-006 | Reset driven by incompatible clock domain | Inspect registered reset drivers against receiving clock domains; flag incompatible or unresolved drivers. |
| RDC-007 | Candidate reset synchronizer structure | Recognize direct reset synchronizer structures and receiver associations; PASS for a qualified observed chain, with release and implementation obligations retained. |
| RDC-008 | Candidate reset synchronizer intermediate fanout | Inspect intermediate reset-chain fanout; flag unsafe or unestablished consumers. |
| RDC-009 | Independent reset-domain crossing | Inventory independent reset-domain dependencies; distinguish recognized reset distribution from data transfer; review isolation or sequencing. |
| RDC-010 | Async-reset to resetless crossing | Inventory async-reset to resetless dependencies; review resetless capture safety. |
| RDC-011 | Multiple reset-domain data reconvergence | Inspect data reconvergence from multiple reset domains; review unresolved coherence. |
| RDC-012 | Combinational reset driver screening | Inspect combinational reset drivers; review glitch and assertion integrity assumptions. |
| RDC-013 | Reset propagation consistency | Inspect generated reset propagation and receiving domains; PASS for a qualified local chain covering every observed receiver, review unestablished roots. |
| RDC-014 | Reset assertion/release sequencing obligation | Group independent data paths by source/destination reset domain; review assertion/release ordering. |
| RDC-015 | RDC isolation and data gating candidates | Inspect guards of writes consuming the actual source; review temporal isolation through assertion and release. |
| RDC-016 | RDC control clock/reset consistency | Compare receiving control clock/reset domains and boundary controls; review incompatible or unknown intent. |
| RDC-017 | Direct reset blocking polarity screening | Inspect direct source-reset blocking polarity for every observed source-data write; PASS when all such writes are blocked, with temporal safety still reviewed by RDC-015. |
| RDC-018 | IP boundary reset-domain consistency | Compare boundary reset declarations and observed Graph reset facts; review unresolved or inconsistent intent. |

RDC-002 can fail inconsistent declared polarity; RDC-004 fails a known clock
used as reset. RDC-006 can fail a direct sequential reset driver in a declared
asynchronous domain with established extraction. Unknown relations remain
REVIEW. RDC-005/007/008 identify constant-assertion, constant-release scalar
or packed chains, matching receiver clock/polarity and intermediate-stage
taps.

External release synchronization may be outside the IP; absence of an
internal chain is not automatic proof of a defect. RDC-009/010 track
asynchronous source reset changes, including destinations with no observed
reset; synchronous destination reset is not a general isolation mechanism.

RDC-011 tracks reconvergence at receiving lanes. RDC-012/013 report gate/mux
fan-in and normalized reset distribution without physical glitch signoff.
RDC-014 is an ordering obligation, not a temporal proof; RDC-015–017 inspect
only the controls of writes consuming the actual crossing source. A matched
blocking polarity is a local observation, not proof of isolation through all
assertion/release sequences. RDC-018 compares declared boundary information,
not a complete standard collateral exchange format.

<a name="7-results-source-tracing-and-review-closure"></a>

## 📊 7. Results, source tracing and review closure

<a name="engineering-review-closure"></a>

Each scope writes `dv/rtl/<cdc-or-rdc>/<itf>/summary.json` and `<scope>.rpt`.
The corresponding Evidence key is `dv/rtl/<scope>/<itf>`; `reviews.json` and
an independent `/reviews` seal exist after explicit review decisions. The JSON
retains all findings, coverage limits and source coordinates; the text report
is a compact index. Read technical status, freshness and integrity together.
A recorded FAIL may be CLEAN/VERIFIED; the integrity of evidence does not
make its technical conclusion positive.

### Shared references in large reports

The on-disk summary, `--json` output and offline review use the lossless
`flexsoc.crossing.references.v1` encoding when shared data is present.
Coordinates, ordered location sets, complete traces and control inventories
are stored once in `references`; finding and review rows refer to their
entries by index. Location sets may contain inclusive consecutive index
ranges. The technical rule schema and all observations remain unchanged.
The Python Result API retains the decoded structure; a JSON consumer can use:

```python
import json
from flexsoc.tasks.dv.rtl.crossing.encoding import unpack_document

with open("summary.json", encoding="utf-8") as stream:
    details = unpack_document(json.load(stream))
```

For CLI JSON, decode the complete result before accessing `details` or
`review`. For an offline `report.json`, decode its `result` object. The HTML
trace explorer resolves an individual trace on demand. Older inline summaries
and review ledger versions 1 and 2 remain readable without migration; new
ledger writes use version 3. No stored decisions are changed by inspection.
Re-running an analysis creates a new sealed snapshot, so prior decisions
remain historical if its digest changes. Use `--debug FINDING_ID` for full
source detail rather than expanding every trace in a large design.

| Dimension | Meaning |
| --- | --- |
| Technical rule status | PASS within scope, FAIL established contradiction, REVIEW unproven or incomplete; optional NOT_RUN/N/A |
| Crossing assessment | PASS/FAIL/REVIEW counts over observed crossing pairs, distinct from rule finding counts |
| Obligations | OPEN or CORRECTION_REQUIRED; even local structural PASS has behavioral or physical obligations |
| Coverage | PARTIAL, OBLIGATION_ONLY, NOT_RUN, NOT_APPLICABLE or scoped completeness; no observed finding is not completeness |
| Engineering closure | Decisions over eligible assessment, obligation and coverage targets; preserves technical result |

A register count is observed RTL sequential signals, not mapped flop count.
Multiple rules can refer to one crossing; `assessment_counts` totals the
observed crossings, not unique violations. `observation_status=NO_FINDING`
can coexist with a conservative REVIEW rule status. `OBSERVED_PATH_ONLY`
never claims exhaustive coverage. `OBSERVED_DEPENDENCY_WITNESS` is an
extracted route, not a sensitized exhaustive bit path; `ASSOCIATED_LOCATIONS`
is a grouped/nonpath trace, and unavailable locations are recorded explicitly.
Use `--debug` to inspect source/destination paths, protection witnesses,
`crossing_ids`, related checks and unlocated signals. CDC review categories
such as FIFO protocol, Gray transitions, handshake protocol, reset
compatibility and clock timing intent are triage labels, not new rule results.

```mermaid
flowchart TD
    R[Current sealed technical result] --> T{Established technical FAIL?}
    T -->|Yes| FIX[Correct RTL or invalid intent and rerun affected stages]
    T -->|No| V[Inspect review targets and source witnesses]
    V --> A[Assessment decisions]
    V --> O[Verification obligation decisions]
    V --> C[Coverage decisions]
    A --> L[Independent sealed ledger]
    O --> L
    C --> L
    L --> G{All eligible targets closed?}
    G -->|Yes| P[PASS or PASS_REVIEWED closure]
    G -->|No| U[OPEN]
    R -. Inputs or snapshot change .-> S[STALE decisions]
```

Review dimensions are `assessment`, `obligations`, `coverage`. Acceptance
records an engineering decision bound to exact technical snapshot hashes,
not a new technical analysis. FAIL cannot be accepted, missing/stale/corrupt
technical results cannot be approved, and incomplete coverage is not promoted
to COMPLETE. Select one rule, finding, crossing or review target ID; a rule
selects its eligible findings and rule coverage; a finding selects its own
dimensions; a crossing ID selects that crossing's targets. Prefix a selector
with `assessment:`, `obligations:` or `coverage:` to restrict the dimension;
`coverage:ANALYSIS` selects extraction limitations. `all` selects all eligible
targets of this interface only, not all interfaces. Never use a blanket
justification unless it genuinely covers every selected target. A bulk
acceptance may record eligible targets even in a failing result; technical
FAIL remains a blocker.

```bash
fx cdc --docs --debug CDC-009
fx cdc --show
fx rdc --show
# Choose an actual target from the current report, not a guessed finding ID.
read -r -p 'Stage (cdc or rdc): ' stage
read -r -p 'Exact review selector: ' target
read -r -p 'Engineering reason: ' reason
if [[ "$stage" == cdc || "$stage" == rdc ]]; then
    fx "$stage" --debug "$target"
    fx "$stage" --accept "$target" --message "$reason"
fi
```

A defensible reason identifies the observed topology, verified environment
contract, supporting tests or timing review and residual obligations. Supply
`--reviewer` and `--reference` as required by the engineering process; local
account metadata is not authenticated approval. `--revoke ID -m ...` reopens
an accepted decision and retains history. Decisions include UTC timestamp,
reason, source observations and the technical summary/record/seal hashes.
A changed snapshot invalidates active decisions; identical sealed snapshots
can retain their decisions. Corrupt ledger contents are not silently replaced.
The JSON `review` object exposes status, dimensions, counts, targets, history,
snapshot and ledger state independently of technical `details`.

```bash
fx cdc --summary --require-closed
fx rdc --summary --require-closed
fx cdc --view
fx rdc --view
```

The closure gate returns zero only for PASS or PASS_REVIEWED. These are
scoped structural engineering decisions, not simulation coverage waivers,
formal proof or physical CDC/RDC signoff. Inspect all required interfaces.

<a name="8-practical-triage-and-limitations"></a>

## ⚠️ 8. Practical triage and limitations

For a multi-clock FIFO, start with clock/reset intent, then CDC-004–007
protection, CDC-008–012 coherency and per-write control, and CDC-014–016
protocol candidates. Inspect Gray and pointer-address association rather
than accepting a signal name as evidence.

Verify reset alignment, traffic
restart and full/empty behavior with functional and formal scenarios; specify
physical timing constraints for the final technology. For independent resets,
inspect RDC-005/007/008 grouped receivers, then RDC-009/010 crossing
identities, RDC-014–017 actual gating and reset order. A coordinated epoch
must be verified, not assumed because Config names a group.

Neither a successful native lint run nor structural review closure proves
absence of metastability, glitch freedom, functional correctness or timing
closure. The check IDs are FlexSoC identifiers, not Accellera normative rule
IDs. The structural engine supports a subset of elaborated constructs, not
full Tcl collateral, IP-XACT or standard exchange/signoff. Native regression
of the selected designs is needed to validate actual integration; controlled
unit probes cannot replace that evidence.

<a name="9-technical-references"></a>

## 🔗 9. Technical references

- [Slang command-line reference](https://www.sv-lang.com/command-line-ref.html)
- [Verilator 5.050 guide source](https://github.com/verilator/verilator/blob/v5.050/docs/guide/exe_verilator.rst)
- [Verible lint rule reference](https://chipsalliance.github.io/verible/lint.html)
- [Accellera CDC/RDC standard 1.0 release](https://accellera.org/news/press-releases/427-accellera-approves-clock-and-reset-domain-crossing-standard-1-0-for-release): IP abstraction and integration collateral context. FlexSoC structural checks are not a claim of standards conformance.

The native versions are determined by the repository toolchain lock; live
upstream rule catalogs may describe later versions.

---

## 🎓 Check your understanding

1. Can a two-stage synchronizer guarantee that every asynchronous pulse is captured?
2. Which obligations remain even if a structural crossing is classified as protected?

**➡️ Continue:** [Next reference chapter](06_functional_verification.md).
