<a name="trace-qualification-release-and-reporting"></a>

# 📦 Trace, qualification, release and reporting

[📚 Documentation](../readme.md) · [📖 Reference](readme.md)

*Trace · Qualification · Package · Reporting*

**🎯 At a glance.** Connect authored requirements to observed results, evaluate a scoped policy, and transfer an attested engineering snapshot.

**🎓 Learning objectives.** Distinguish observed coverage from a declared allocation; read scope, freshness and integrity independently; understand the L1–L5 maturity model and the executable L1–L4 policy.

## 🧭 In this chapter

- [📦 Trace](#trace)
  - [L1 — after Model Tests](#l1--after-model-tests)
  - [L2 — after RTL Tests](#l2--after-rtl-tests)
  - [Qualification boundary](#qualification-boundary)
  - [Invariants](#invariants)
- [🛡️ Qualification](#qualification)
  - [1. Workflow](#1-workflow)
  - [2. Required L1 gates](#2-required-l1-gates)
  - [3. Required L2 gates](#3-required-l2-gates)
  - [L3 — synthesized netlist and selected workload](#l3--synthesized-netlist-and-selected-workload)
  - [L4 — implemented netlist and selected workload](#l4--implemented-netlist-and-selected-workload)
  - [4. Where qualification is stored](#4-where-qualification-is-stored)
  - [5. How to read --summary and --show](#5-how-to-read---summary-and---show)
  - [6. Recover from a changed model after package load](#6-recover-from-a-changed-model-after-package-load)
- [📦 Package](#package)
  - [Explicit historical conversion](#explicit-historical-conversion)
  - [Scoped releases](#scoped-releases)
  - [Functional save / load / edit / requalification walkthrough](#functional-save--load--edit--requalification-walkthrough)
  - [ASIC releases](#asic-releases)
- [🛡️ Qualification levels](#qualification-levels)
  - [L3 — synthesis and post-synthesis signoff](#l3--synthesis-and-post-synthesis-signoff)
  - [L4 — implementation and post-implementation signoff](#l4--implementation-and-post-implementation-signoff)
  - [L5 — physical signoff](#l5--physical-signoff)
- [💻 Public selection and output contract](#public-selection-and-output-contract)
- [📊 Reporting](#reporting)
- [📦 Release review checklist](#release-review-checklist)
- [🏗️ RTL packaging contract](#rtl-packaging-contract)
  - [Logical workspace layout](#logical-workspace-layout)
  - [Physical release storage](#physical-release-storage)
  - [Historical metadata paths](#historical-metadata-paths)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **Trace** | Link requirement allocations to recorded Model/RTL observations. |
| **Qualification** | Evaluate required Evidence for the explicit level and scope. |
| **Package** | Save or restore a verified qualified snapshot. |
| **Report** | Inspect recorded results without silently running producers. |

> [!IMPORTANT]
> Each operation has its own inputs, result and acceptance boundary. Follow the actual lifecycle and inspect Evidence; the map does not imply automatic execution or qualification.

```mermaid
flowchart LR
    S[Accepted specification] --> T[Trace]
    V[Observed test results] --> T
    T --> Q[Scoped qualification]
    E[Required stage Evidence] --> Q
    Q --> P[Compact release]
    P --> L[Verified restore]
    E --> R[Offline dashboard]
    Q --> R
```

Trace links real observations; Qualification evaluates the mandatory policy;
Package transfers an exact attested snapshot; Reporting displays existing
observations. The seal is not a signature and does not prove correctness.
See [Lifecycle and Evidence](01_lifecycle_and_evidence.md).

<a name="trace"></a>

## 📦 Trace

Trace links authored allocations to **observed** test outcomes. It never runs
Model Tests, RTL simulation, formal proofs or qualification, and does not
modify specifications. A declared test is not a passing execution.

```mermaid
flowchart TD
  CDS[CDS] --> TDS[TDS] --> REQ[Requirements] --> TP[Testplan]
  TP --> MT[Model Tests]
  TP --> RT[RTL Tests per interface]
  MT --> L1[Trace L1]
  TP --> L1
  L1 --> Q1[Qualification L1]
  TP --> L2[Trace L2 per interface]
  MT --> L2
  RT --> L2
  L2 --> Q2[Qualification L2]
  Q1 --> Q2
```

### L1 — after Model Tests

```bash
fx mtest --run
fx trace --run --level L1
fx trace --summary --level L1
fx trace --show --level L1
fx qualify --run --level L1
```

L1 is common to all transports. Trace defaults to L1 and uses the selected
interface only for L2. The level is explicit per invocation, never a Config
preference. Use `fx trace --show --level L1` to inspect L1.
Trace reads each available Spec document independently and the current sealed
Model Tests execution. It records `.fx/trace/summary.json` and Evidence
under `.fx/evidence/trace/`. The sealed report retains the complete authored
allocation inventory for audit and qualification.

The CLI summary and show
views (Rich, plain and JSON) select only L1 rows, with no RTL test column or
RTL allocation fields in the JSON rows. `testplan_items` and `model_required`
count L1 items; `model_covered` counts those with current passing Model cases.
The Testplan may omit `tests` entirely: no RTL sources, testbench, RTL execution
or physical interface is required for L1. Future allocations may be authored
later. Global Spec diagnostics and unmapped executed Model cases are still
checked against the complete authored inventory, not just displayed rows.

Missing documents and unresolved references are reported as gaps; available
links and test outcomes remain visible. Missing execution is NOT_RUN, obsolete
execution is STALE and invalid execution is INVALID. Only explicit current
PASS cases count as covered. An absent saved Trace is NOT_RUN during inspection.

### L2 — after RTL Tests

After completing the authored `rtest` scenarios for the selected interface:

```bash
fx trace --run --level L2 --itf reg_iface
fx trace --summary --level L2 --itf reg_iface
fx trace --show --level L2 --itf reg_iface
fx trace --show --level L2 --itf reg_iface --json
```

L2 needs one physical interface (`reg_iface`, `tlul`, or `axi_lite`), explicit
or remembered. It reads authored allocations and Model observations independently
of any saved L1 Trace, as well as the RTL scenario inventory, scenario
and testbench acceptance Evidence, and sealed per-scenario execution records.
A PASS requires the correct interface/scenario identity, current accepted
sources, successful execution, positive `checks_executed` and zero
`checks_failed`. Missing or unverified allocations are not counted as coverage.
The public views include L2 rows and L1 rows with explicit RTL allocations;
L1-only rows without RTL allocations and L3–L5 rows are outside this view.
`testplan_items` counts those displayed allocations, `model_required` counts
the displayed rows with Model cases, and `model_covered` counts their current
passing observations. Zero Model allocations is not a coverage claim.
The `rtl_required` and `rtl_covered` counts retain the qualification scope
specified below. The underlying audit inventory, global diagnostics, all
observed RTL scenario outcomes and unmapped scenario checks remain unchanged.
L2 Trace can record partial observations without a Model execution or a prior
L1 Trace; missing results are diagnostics, not a reason to run another stage.

| Observation | RTL result |
| --- | --- |
| No accepted/current execution available because it has not been recorded | NOT_RUN |
| Current successful execution with actual checks | PASS |
| Recorded simulation failure | FAILED |
| Recorded simulation timeout | TIMEOUT |
| Source/input Evidence no longer current | STALE |
| Corrupt/unsealed result, wrong identity, or invalid/zero check counts | INVALID |

`--run` records even incomplete or failed link observations for diagnosis.
`CLEAN` means the recorded snapshot is current, **not** that all tests passed.
`--summary` reports required RTL allocations covered, scenario states and
issues; `--show` adds requirement-level links and observed Model/RTL outcomes.
Both views are read-only and can detect new documents, sources, scenarios or
execution records that were absent when the report was generated. They do not
execute tests. Stale or invalid reports have zero **current** covered allocations;
their historical rows remain available for diagnosis.
After a new execution or an input change, explicitly rerun Trace L2.

| Level | Report under RUN | Evidence under RUN/.fx/evidence |
| --- | --- | --- |
| L1 | `.fx/trace/summary.json` | `trace/` |
| L2 | `.fx/trace/L2/<interface>/summary.json` | `trace_l2/<interface>/` |

Separate records keep new RTL evidence from changing the L1 attestation.
Both levels record the full visible recursive Spec inventory (including opaque
customer documents) and upstream artifact closure. TDS `CDS refs:` may use
customer paths with optional author-supplied fragments; only file existence
and fingerprints are checked, not document semantics. The closure includes
the applicable Evidence records and seals. L2 also records its own
RTL observations, not the L1 report. Legacy Trace reports can be STALE under
the revised observation contract; refresh them explicitly. For an
all-interface release, explicitly run Trace L2 for each of the three buses.
`--itf all` is a qualification scope, not a Trace producer scope.

### Qualification boundary

Qualification L1 still requires passing L1 model allocations. Qualification
L2 requires a current, verified Trace L2 for each selected interface, all
actual authored scenarios passing, every functional L2 allocation with passing RTL scenarios, and passing RTL
results for any L1 items that declare RTL tests.
L1-only items with no RTL allocation and items allocated to L3–L5 are not
invented RTL obligations. Unmapped executed RTL scenarios remain visible;
qualification still requires the whole authored scenario inventory to pass.
An L2 Testplan item may explicitly declare `qualification_gates`, a non-empty
list of supported interface-scoped gate identifiers: `graph`, `sdc`,
`lint`, `cdc`, `rdc`, `formal`, `functional`, `coverage`, and `dft`. DFT is
opt-in; other gates remain mandatory. Unknown or duplicate
identifiers and allocations outside L2 are rejected. An item without RTL tests
and without such an allocation still blocks functional Trace. When both are
present the RTL tests remain mandatory. Trace reports gate-allocated rows as
`DEFERRED_TO_QUALIFICATION`, outside the RTL-only coverage numerator and
(when no RTL tests are declared) denominator. No producer or acceptance is
invoked. Qualification evaluates the existing gates independently and records
an additional outcome for each allocated item (`PASS`, `PASS_REVIEWED`, or
`FAIL`). Neither a self-reference to Qualification nor arbitrary gate names
are permitted. See [Qualification](#qualification).

### Invariants

| Observation | Required consequence |
| --- | --- |
| Missing optional artifact | Report a gap; retain available independent observations |
| Obsolete upstream execution | No current coverage from that execution |
| Unknown testcase outcome | Never PASS |
| Recorded report is altered or invalid | No current coverage; report integrity separately |
| New dependency appears | Saved observation is STALE until explicitly refreshed |
| Current incomplete report | May be CLEAN but does not imply qualification |

See the [Traceability agent profile](../../agents/core/trace/profile.md).

`Trace` correlates recorded Model and RTL results and authored allocations;
TraceTask alone publishes a new trace report. Qualification consumes the
existing trace and checks its seal, not a hidden Trace producer.

<a name="qualification"></a>

## 🛡️ Qualification

Qualification checks existing results and attests a **specific snapshot**.
The [qualification levels](#qualification-levels) define the L1–L5 engineering boundaries;
this guide specifies the implemented L1–L4 IP policies.

It does not run tests, generate Trace, save a package, or perform any hidden
prerequisite stage. L1 and L2 support `--itf reg_iface|tlul|axi_lite|all` (default: `all`). L1 checks common functional evidence; the selected interface defines release scope, not an additional model execution.

### 1. Workflow

```bash
fx mtest --run
fx trace --run --level L1
fx qualify --level L1 --run
fx qualify --summary --level L1
fx qualify --show --level L1
fx qualify --show --level L1 --json
```

Run `fx spec --validate`, `fx model --validate` and `fx mtest --validate`
when authored inputs have changed. `fx qualify --run` never implicitly accepts
them. `--summary` and `--show` inspect the stored decision without writing. An absent
decision is NOT_RUN; malformed or unsealed qualified decisions are INVALID.
`--run` evaluates mandatory gates and returns nonzero for FAILED while retaining
a diagnostic report. Missing optional stages during development are not global errors.

### 2. Required L1 gates

| Gate | Requirement |
|---|---|
| Config | Accepted, CLEAN, VERIFIED settings |
| Spec | Four authored documents, accepted and current |
| Model | Reference-model inputs accepted and current |
| Model Tests acceptance | Current accepted test/scenario revision |
| Model Tests execution | Recorded, CLEAN, VERIFIED run with actual PASS cases |
| Trace | Recorded, CLEAN, VERIFIED report from current inputs/results |
| L1 coverage | Every L1-allocated Testplan item mapped to passing cases; no unplanned requirements or unmapped executed cases |

L2–L5 allocations are not asserted as L1 PASS. Missing links, missing results,
failed/not-run required cases, stale fingerprints, and invalid seals prevent a
new qualified decision.

L1 publication includes only the closure of the required
accepted/recorded Evidence and their records/seals, not unrelated files in the
specification or model directories. A failed evaluation produces a diagnostic report;
it must not be described as a valid qualified release.

### 3. Required L2 gates

```bash
fx qualify --run --level L1 --itf axi_lite
# Run and accept the required RTL verification stages explicitly first.
fx trace --run --level L2 --itf axi_lite
fx trace --show --level L2 --itf axi_lite
fx formal --run --scope csr --itf axi_lite
fx formal --summary --scope csr --itf axi_lite --require-eligible
fx qualify --run --level L2 --itf axi_lite
fx qualify --show --level L2 --itf axi_lite
fx package --save --level L2 --itf axi_lite
```

| Gate | Requirement |
|---|---|
| L1 | Current attestation for the exact same interface selection |
| RTL / CSR | Accepted core and applicable CSR inputs; current RTL and Python CSR generation |
| RTL Top / Filelist / Graph | Current sealed closure for every selected interface |
| SDC | Accepted current structural constraints and execution without errors; not STA signoff |
| Lint | Successful current Slang execution; warning priority counts remain visible |
| CDC / RDC | Current verified analysis and engineering closure PASS or PASS_REVIEWED |
| FORMAL | Current ELIGIBLE CSR register-core, transport and top-connectivity proof/cover inventory, with pinned provenance |
| RTL Tests / Trace | Current sealed Trace L2 per selected interface, all authored scenarios pass with actual positive check counts; every functional L2 allocation has passing RTL tests; L1 items with RTL allocations also pass; explicit native gate allocations are evaluated separately |
| Coverage | Current verified measured coverage across the entire authored scenario inventory; no numerical threshold is invented |

Authored functional IP properties are optional; their proof outcomes are not
L2 gates or release results. The accepted formal sources remain part of the
proof snapshot. An IP without CSR banks has no eligible CSR inventory and
requires a separately defined qualification policy. The L2 policy identifier
is `flexsoc-l2-v4`; previous L2 decisions require explicit requalification.

L1 policy and all other L2 gates are unchanged. For the new policy, explicitly
record Trace L2 after the RTL executions for each selected interface. Existing
current CSR FORMAL Evidence remains reusable because this change does not
modify the FORMAL backend or Task; regenerate it only if its own inputs,
source inventory, tools or proof implementation changed.

Unselected interfaces are outside scope. An all-interface release requires all
three (three independent Trace L2 reports); a single-interface release does not consume other interface results.
No automatic approvals, proof executions or waiver decisions occur during
qualification. Missing allocations block L2. Explicit `qualification_gates`
from sealed L2 Trace are resolved after the existing gates have been evaluated;
all gates except DFT remain mandatory for every selected interface regardless
of allocation. When an L2 item explicitly allocates `dft`, the existing DFT
result must be current, sealed and review-closed for that interface, with an
explicit shift-mode SDC bound to an observed primary clock partition. This
only qualifies the pre-scan RTL screening scope; it is not evidence of scan
insertion, capture-mode correctness, ATPG or fault coverage.

Per-Testplan outcomes preserve `PASS_REVIEWED` and cannot turn
an open or failed gate into PASS. The allocation contract is covered by the
Trace source dependencies and qualification policy fingerprint. This policy does not certify physical timing, full standards
compliance, or compliance of unrelated tools such as waveform viewers.

### L3 — synthesized netlist and selected workload

L3 is independent of L1/L2 and uses the existing post-SYN ASIC Evidence. A PPA
trial can be qualified directly after completing its workload signoff, without
re-running synthesis or copying a netlist into a different workspace.

```bash
fx qualify --run --level L3 --itf tlul --test smoke
fx qualify --show --level L3 --itf tlul --test smoke
```

The second command explicitly selects the same qualification scope. Level is
never inherited; interface and workload can be remembered in interactive mode. L3 requires one interface
(not `all`). Its decision and SHA-256 seal live at
`RUN/.fx/qualification/L3/<interface>/<workload>/qualification.json`
and `qualification.sha256`. The L3 workload selector does not change L1/L2
attestation locations. L3/L4 Trace is not implemented: explicitly
select L1 or L2 before using their level-scoped commands.

| Gate | Requirement |
|---|---|
| Synthesis inputs | Current Filelist, accepted SDC, accepted PDK and SYN settings; exact consumed Config/RTL closure |
| SYN | GENERATED, sealed nonempty mapped netlist |
| STA | PASS across declared corners; setup PASS and pre-CTS hold PASS or ADVISORY |
| Power Estimate | GENERATED, primary-input activity assumptions |
| GLS | PASS, selected workload, positive input/check/JUnit counts and zero failures |
| Power Analysis | GENERATED from the selected gate VCD; report annotation coverage and instance model review |
| Fusion | GENERATED using the same workload Power Analysis and STA |
| EQY | Optional if no execution record exists; an existing proof must be current, complete and PASS |

All mandatory stage records and consumed dependency inventories must be CLEAN
and VERIFIED. L3 reports the selected workload and does not establish L1/L2,
full equivalence, calibrated/worst-case power, routed timing or physical signoff.
Sparse activity annotation and signed instance-power review remain limitations,
not invented numerical acceptance thresholds.

Missing EQY is NOT_RUN (optional),
not PASS. A later EQY execution changes the qualification snapshot. Corrupt,
stale or unsuccessful existing EQY records block a new decision rather than
silently turning into an exemption.

`--run` evaluates existing records only; `--show` verifies the sealed decision
without running EDA. Changing a bound input, tool, producer, result or policy
invalidates the current decision. A policy-source change to the shared
qualification module also makes previous L2 attestations stale under the
existing L2 fingerprint contract. Re-attest L2 explicitly if necessary.

### L4 — implemented netlist and selected workload

L4 uses the same scoped ASIC policy as L3 but consumes the implemented
netlist and `post_impl` analysis records. It requires the complete current
SYN and IMPL dependency closure, the sixteen native checkpoint targets and
sealed nonempty routed netlist, SDC, SPEF, ODB and GDS. The canonical gate
netlist must match the final routed netlist.

Routing DRC and global overflow
must be explicitly measured zero; missing values are not zero. All declared
STA corners must pass both setup and hold (pre-CTS advisory is not allowed).
Power Estimate, GLS, Power Analysis, Fusion and optional EQY must refer to the
same implementation. Power and zero-delay simulation retain their limitations.

```bash
# After independent post-IMPL analyses:
fx qualify --run --level L4 --itf tlul --test smoke
fx qualify --show --level L4 --itf tlul --test smoke
```

This produces `RUN/.fx/qualification/L4/tlul/smoke/qualification.json`
and its seal. It does not require or imply an L1, L2 or L3 attestation. EQY
is optional only if the selected post-IMPL proof is absent, not if its
record is failed, stale or corrupt.

Native routing warnings such as antenna
repair failures remain explicit; L4 is not L5 foundry DRC/LVS/antenna signoff.
L4 Trace is not implemented. Use [Package](#package) to save a current scoped L4 attestation.

### 4. Where qualification is stored

```text
RUN/.fx/qualification/L1/
  qualification.json
  qualification.sha256
```

For a single interface the path is `RUN/.fx/qualification/L1/<interface>/qualification.json` (and its seal). L2 uses the same layout under `L2/`. Independent scopes have independent attestations.

The schema-2 JSON stores interface scope, external dependency fingerprints (L2/L3/L4), and the policy, decision, gate checks, issues, and file hashes
for the qualified snapshot. Only L1 input and gate Evidence (Config, Spec,
Model, Model Tests, Trace) is included; independent RTL and SDC Evidence
does not invalidate L1 or enter an L1 package.

Its SHA-256 seal protects the
report against accidental change; it is **not a digital identity signature
or external certification**. Qualification does not create a ZIP or directory
package.

### 5. How to read --summary and --show

| Decision | Meaning | Next step |
|---|---|---|
| `QUALIFIED` | All selected gates passed and the current snapshot matches the sealed attestation | Save or inspect the release |
| `FAILED` | The last gate evaluation failed; specific gate failures are stored | Fix the issues, rerun the affected stages and Qualify |
| `STALE` | A previously qualified snapshot no longer matches workspace files | Inspect modified sources, accept, rerun tests/Trace and Qualify |
| `INVALID` | Stored qualified attestation failed integrity/validity verification | Investigate the report and seal; do not trust or save it |

`--summary` displays the current decision and level. `--show` displays each
last-evaluated gate and explains any stale or invalid snapshot; `--json`
contains the same fields (`status`, `level`, `checks`, `issues`, `report`).
For example, after editing an imported model:

```text
FlexSoC Qualification
Qualification      STALE
Level              L1
Current snapshot   STALE
Issue              qualified source snapshot is STALE
```

These are **read-only diagnostics**, not a new qualification decision. The
stored report/seal stay byte-for-byte unchanged. A successfully formatted
read-only view exits normally, even when it describes `STALE` or `INVALID`;
`fx qualify --run` still returns nonzero when selected gates fail. A missing or
unreadable qualification report remains an invocation error.

### 6. Recover from a changed model after package load

```bash
fx model --summary       # STALE after editing
fx qualify --show         # STALE; original sealed report is unchanged
fx model --validate
fx mtest --validate
fx mtest --run
fx trace --run --level L1
fx qualify --level L1 --run
fx qualify --show         # QUALIFIED if every L1 gate passes
```

A qualified directory release is created separately with `fx package --save`.
See [Package](#package) and [Stage Reference](01_lifecycle_and_evidence.md).

L2 source identities are resolved against the selected workspace and project
roots before hash verification. The original workspace is provenance, not a
fallback location. A new path alone does not require rerunning RTL producers.

Formal results retain the producer fingerprint; if it changes, inspection must
reconstruct the same sealed harness, ordered source list, SBY job and obligation
inventory before reusing the proof. Other dependency and executable hashes remain
mandatory. `--run` seals a new decision only when every gate passes. It does not
execute proof engines, regenerate RTL, or rewrite old native results.

Current policy checks the current Trace observation contract. Existing sealed
releases may retain historical integrity even if a revised Trace inventory or
policy implementation prevents a current attestation. Refresh only the required
current observations and qualification explicitly; do not waive mandatory gates.
See the [Qualification agent profile](../../agents/core/qualify/profile.md).

#### Policy and attestation ownership

`L1Policy`, `L2Policy` and `AsicPolicy` evaluate recorded gates and inventories, without
executing producers. `Qualification` verifies the stored decision and its
snapshot; only QualifyTask publishes a new decision and seal. Package reads
the verified attestation directly. A changed policy source fingerprint can
make an existing L2 attestation stale; regenerate an explicit qualification
only after the required recorded inputs are current. Historical package
integrity is independent of current qualification eligibility.

`fx signoff --show` treats absent EQY as optional, without inferring qualification.
`fx report --view` shows existing L3/L4 decisions for each selected workload,
including the recorded limitations. A PPA trial remains its own workspace:
qualify it directly after completing signoff. No result or L2 attestation is
transferred from the source IP. The saved exploration remains historical.

<a name="package"></a>

## 📦 Package

Package transfers an existing L1-, L2-, L3- or L4-qualified run. It neither executes
producers nor requalifies the design. New releases use one standard-library
ZIP/Deflate payload; no package manager or external archive tool is required.

```bash
# The current run must already be qualified.
fx package --save --level L1 --library ./hw/ips

# Restore every qualified artifact into a fresh development workspace.
fx package --load ./hw/ips/demo/1.0.0 --ws ./workspace/runs/demo_imported
export FLEXSOC_WS="$PWD/workspace/runs/demo_imported"
```

A schema-3 release has one logical inventory and two physical storage areas:

```text
hw/ips/demo/1.0.0/
  .fx/settings.json
  .fx/manifest.json
  .fx/evidence/...
  .fx/trace/...
  .fx/qualification/...
  .fx/payload.zip
```

All qualified files outside `.fx/` are stored in the payload, except
license/notice files, which remain directly accessible at their logical paths.
This includes Specification, Model, RTL, generated CSR, Filelist, Graph/AST,
functional tests, lint, crossing analysis, coverage and native proof results.
The ZIP member names are the original canonical run-relative paths.

The
manifest records the SHA-256 of every logical file, plus the storage format,
archive path and archive SHA-256. There is no second inventory inside the ZIP.
Archive ordering, timestamps and mode bits are independent of workspace mtime;
qualification continues to identify the original logical bytes.

Package Save checks the current qualification snapshot, creates the compact
representation in an isolated sibling, verifies every logical digest and
publishes it only after successful verification. An existing release is
preserved by default; `--force` replaces only a verified release of identical
identity and scope.

Load checks all manifest members, rejects corrupt archives,
unsafe/duplicate paths, symlinks, missing or unlisted artifacts, and verifies
restored file digests. It inspects current qualification in staging before
publishing a new workspace without changing shell context. A loaded workspace
contains regular files at their original paths, not `payload.zip`; the original
manifest is retained as release provenance, not as a workspace storage contract.

The `Release` component owns manifest verification and materialization.
`PackageTask` owns Save, Load and Compact; SoC Import uses the same component
without invoking another Task. SoC verifies the entire archived inventory in
bounded blocks and restores only the selected source closure, Graph/AST,
model, CSR/driver and provenance files needed for integration. It never writes
unselected verification outputs or modifies the source release. External
repository dependencies still require exact recorded fingerprints.

### Explicit historical conversion

Schema-2 releases remain readable. Convert them to schema 3 in a **distinct**
library without changing the original qualification, scope or logical hashes:

```bash
COMPACT="$PWD/workspace/compact_library"
for ip in ethernet gpio rv_timer uart; do
    fx package --compact "hw/ips/$ip/1.0.0" --library "$COMPACT"
done

# The compact library works directly with both consumers.
fx package --load "$COMPACT/uart/1.0.0" --ws ./workspace/runs/uart_restored
# From an accepted SoC workspace with authored composition:
fx soc --import --library "$COMPACT"
```

Compact accepts only a schema-2 source and an explicit destination library;
it never inherits workspace scope or replaces an existing release. `COMPACTED`
reports storage conversion, not new qualification (`HISTORICAL`).

Verify the
converted library before explicitly replacing any checked-in release directory.
Do not compact unmanifested libraries, primitives or vendor sources. A
manifested release retains the external fingerprints but does not embed an
EDA installation. Historical release records are not rewritten.

The restored run may be edited, but its original qualification stops applying
when qualified files change. `fx qualify --show` reports `STALE` with the
reason; inspection never modifies the attestation or implicitly requalifies.

### Scoped releases

```bash
fx qualify --run --level L1 --itf axi_lite
fx package --save --level L1 --itf axi_lite --library ./workspace/l1_library
fx qualify --run --level L2 --itf axi_lite
fx package --save --level L2 --itf axi_lite
fx package --load ./hw/ips/demo/1.0.0 --ws ./workspace/runs/imported
```

Every release uses `hw/ips/<name>/<version>`, regardless of scope. The default
save scope remains L1/all. Keep intermediate L1 packages in a separate library
when publishing L2 under the same version. Existing releases are never
implicitly replaced; even `--force` requires identical level and interface
scope and a verified existing package.
Both manifest schemas record the level, selected interfaces, attestation
path, exact local file digests and external dependency fingerprints. Load
infers the scope from the manifest; explicitly supplied level/interface must
match. L2 includes the corresponding L1 attestation, common RTL and selected
interface results, review records, required CSR formal Evidence and coverage.
Optional authored IP proof results are outside the L2 release snapshot (the
accepted formal sources themselves remain included).

Independent
unselected interface results are excluded. External vendor sources, tools and
policy files are fingerprinted, not bundled; this is not a self-contained
EDA installation. Load verifies the archived bytes and the staged copy, then checks the current
attestation before publishing the workspace without running tools or writing Evidence. `QUALIFIED` requires all
current gates; `HISTORICAL` means the archive is valid but current qualification
has not been established. A changed workspace path alone is not a technical
failure. The sealed source closure identifies the original workspace and
repository; consumers resolve these against the selected roots and verify SHA-256.
Historical logs and native results remain unchanged.

For an unchanged hardware design, refreshing the generated C view is independent:

```bash
fx package --load ./hw/ips/uart/1.0.0 --ws ./workspace/runs/uart_sw
fx csr --sw --force
fx evidence --summary
fx qualify --run --level L2 --itf all
fx package --save --level L2 --itf all --library ./workspace/ip_library
```

Qualification still requires actual current tool identities, intact proof results,
unchanged technical inputs and all review/trace/coverage gates. A changed Formal
producer requires an exact reconstruction of its sealed native proof plan; a
changed job, missing tool or incomplete dependency must not pass. This does not
rerun SBY.

An old attestation may need a new explicit qualification because its
inventory or producer identity changed. Do not waive failed gates. A new RTL
simulation requires a current TB scaffold; regenerate and validate the TB only
when needed to replace a Makefile that embeds old execution paths.

For a new development cycle after loading, edit the imported run, accept the
changed Model inputs, rerun Model Tests and Trace, and qualify again before
saving a new release. An old qualification is not valid after editing.

### Functional save / load / edit / requalification walkthrough

Run from the repository root with a fresh destination and Python/pytest available.
Export the source run in the calling shell, and switch explicitly to the restored run after Package Load. The load destination is independent of remembered publication scope. The example assumes complete authored specifications, model and test scenarios; edit and validate those inputs before qualification.

```bash
export FLEXSOC_WS="$PWD/workspace/runs/package_demo"
fx config --init --name demo --version 1.0.0
fx config --validate
fx spec --setup
# Author CDS, TDS, requirements and testplan before accepting them.
fx spec --validate
fx model --setup --lang python
# Author the reference model.
fx model --validate
fx mtest --setup
# Author scenarios that verify the testplan.
fx mtest --validate
fx mtest --run
fx trace --run --level L1
fx qualify --level L1 --run
fx qualify --show --level L1
fx package --save --level L1 --library ./workspace/ip_library

fx package --load ./workspace/ip_library/demo/1.0.0 \
  --ws ./workspace/runs/package_demo_loaded
export FLEXSOC_WS="$PWD/workspace/runs/package_demo_loaded"
fx config --summary
fx model --summary
fx mtest --show
fx qualify --show --level L1

printf '\n# Edited after load.\n' >> ./workspace/runs/package_demo_loaded/design/model/demo_model.py
fx model --summary
# The previous qualification is now displayed as STALE; do not save it.
fx qualify --show --level L1
fx model --validate
fx mtest --validate
fx mtest --run
fx trace --run --level L1
fx qualify --level L1 --run
fx qualify --show --level L1
fx package --save --level L1 --library ./workspace/ip_library_updated
```

The qualified Spec inventory includes customer files and technical attachments
regardless of their format. They are restored byte-for-byte on Load.

The original library release remains unchanged. Requalifying the loaded run
produces a new attestation for the edited model. The second library path avoids
silently replacing an existing release with the same name and version; for
production release management, choose an appropriate new version instead.

See the [Package agent profile](../../agents/core/package/profile.md).

Package composes with the read-only `Qualification` attestation verifier and
`Release` storage component. It does not construct QualifyTask or evaluate a
new qualification on behalf of the caller. Save requires the current scoped
attestation; Load continues to distinguish historical integrity from current
qualification.

### ASIC releases

L3 and L4 save exactly one qualified interface and workload. The manifest
records the workload and includes the sealed ASIC qualification inventory.
L4 includes the verified physical artifacts; neither level implies L2 or
foundry signoff. SoC Import still requires an L2 release. Use distinct
libraries when preserving different levels or workloads of the same version.

```bash
fx qualify --run --level L4 --itf tlul --test smoke
fx package --save --level L4 --itf tlul --test smoke --library ./workspace/l4_library
```

Load checks the recorded scope and inspects qualification again. If paths or
external dependencies cannot be re-established, the restored result is
HISTORICAL, not newly qualified.

<a name="qualification-levels"></a>

## 🛡️ Qualification levels

Qualification is a scoped engineering attestation, not a count of completed
commands. A level identifies the engineering abstraction and the evidence
required for the claim. An attestation records the selected configuration,
interface scope, current gates and immutable input/output inventory. The
[qualification policy](#qualification) defines the implemented L1–L4 gates.

| Level | Abstraction | Engineering claim |
| --- | --- | --- |
| L1 | Functional contract | Accepted specifications, model and observed requirement coverage |
| L2 | RTL | Accepted RTL, structural and functional verification, coverage and required formal obligations |
| L3 | Synthesized netlist | Synthesis and post-synthesis signoff |
| L4 | Implemented design | Physical implementation and post-implementation signoff |
| L5 | Final physical database | Technology-specific physical signoff |

L1–L4 scoped IP qualification policies are implemented. L5 describes an
engineering boundary, not an executable qualification contract.
System qualification requires a separate explicit scope and policy; IP
attestations are inputs to that policy, not substitutes for it.

### L3 — synthesis and post-synthesis signoff

The synthesized design is the analysis boundary. The scoped L3 policy
binds the netlist to its accepted RTL, synthesis settings, constraints,
technology libraries, operating conditions and actual tool versions. Logic
synthesis, technology mapping and equivalence must be distinguished from timing
and power analysis. The post-synthesis signoff scope includes:

- Static timing analysis (STA) with declared timing modes and corners, clock
  definitions, path exceptions and setup/hold constraints.
- Power estimation based on declared or propagated switching activity
  probabilities and toggle rates. Separate static/leakage and dynamic power
  where the technology model supports it; record assumptions and coverage.
- Power analysis driven by simulation VCD activity: record the simulated
  workload, observation interval, signal mapping and unmatched activity. A VCD
  represents a workload sample, not proof of worst-case activity.
- Correlated timing/power analysis on the same logical paths or mapped cells.
  Retain common identities, modes, corners, workload and provenance; do not
  combine unrelated results or double-count shared cells as total path power.

EQY is optional when no execution exists; missing EQY does not establish formal
equivalence. Functional equivalence and gate-level simulation obligations must identify
which netlist, assumptions and verification scope they cover. Pre-layout
parasitic estimates and power models must not be presented as routed results.

### L4 — implementation and post-implementation signoff

The implemented design is the analysis boundary: floorplanning, placement,
clock-tree synthesis, routing and the resulting netlist/physical database.
Post-implementation signoff repeats STA, probability-based switching activity
and power estimation, VCD-based power analysis and correlated timing/power
analysis on the implemented paths.

It uses the applicable extracted parasitics,
clock tree, technology libraries, constraints and operating corners. Activity
mapping and equivalence across implementation transformations must be explicit.
Post-synthesis estimates remain useful for comparison but cannot substitute for
post-implementation analysis. The repeated analyses belong to L4, not a second
post-synthesis gate.

### L5 — physical signoff

The final physical design is the analysis boundary. Physical verification must
use the selected technology's rule decks, final layout/extraction and applicable
release criteria (for example DRC, LVS, antenna, density and reliability checks
where required). The final signoff scope, responsible reviewer and unresolved
limitations must be explicit. Passing STA or power analysis at L4 does not
establish physical signoff at L5.

> [!NOTE]
> L5 describes the final physical-signoff engineering boundary. The public Qualification command below evaluates L1–L4. Do not infer L5 acceptance from a routed layout, a seal or a passing L4 decision.

<a name="public-selection-and-output-contract"></a>

## 💻 Public selection and output contract

Trace supports `--run`, `--summary`, `--show`, `--level L1|L2`, `--itf` (one
physical interface for L2), and `--ws`. Qualification supports the same actions
with `--level L1|L2|L3|L4`, `--itf all|reg_iface|tlul|axi_lite` and `--test`
for the ASIC workload. Both support `--json`, `--isolated`, `--all`, `--rich`,
`--plain`, `--log` and `--help`. A failed qualification run exits nonzero; a
read action can inspect a failed or missing record without running producers.

Package requires exactly one of `--save`, `--load PATH`, `--compact PATH`.
`--library` is valid only for save/compact; compact requires a distinct
library and cannot take `--ws`, `--level`, `--itf` or `--test`. `--force` is
save-only and explicitly permits replacing a verified release; avoid it for
independent qualification scopes. Load uses only explicit expectations and
never inherits the save scope or changes the calling shell's workspace.
Package supports `--json`, `--isolated`, `--all`, `--rich`, `--plain`, `--log`
and `--help`. No `--run` producer action belongs to Package; use --save.

<a name="reporting"></a>

## 📊 Reporting

`fx report` builds a dashboard from existing public reader results. It does
not execute EDA, accept artifacts or evaluate a new qualification. Its default
`--report` action generates HTML/JSON; `--view` additionally requests browser
opening. An unavailable reader is reported as UNAVAILABLE with nonzero exit;
missing results remain visible and are not converted into PASS.

| Option | Meaning |
| --- | --- |
| `--ws PATH` | Workspace input. |
| `--project-root PATH` | Repository root for readers. |
| `--itf` | reg_iface, tlul, axi_lite or axi; default reg_iface. |
| `--stage` | post_syn or post_impl; default post_syn. |
| `--test NAME` | Repeat to include multiple workload snapshots; default smoke. |
| `--exploration PATH` | Existing PPA JSON or report directory; historical snapshot, not newly verified Evidence. |
| `--output PATH` | New independent report directory. |
| `--isolated` | Ignore remembered preferences. |
| `--help` | Display supported options. |

```bash
fx report --report --itf tlul --stage post_syn --test smoke --output /tmp/ip-review --isolated
```

Inspect `index.html`, `report.json` and linked child reports. Existing
qualification attestations are inspected for L1/all, L2/all, L2/selected
interface and L3/L4 per workload. The vectors page distinguishes a current
passing exact Model vector replay (including seed and sealed closure) from
a same-named passing but unbound test.

Missing, stale, failed and unverifiable
records remain distinct. The PPA snapshot is not promoted to the active design.
The report writes only the selected new output; it is not itself a new
Evidence record. See the [reporting architecture](../development/04_reporting.md)
for shared presentation contracts and individual stage reports.

<a name="release-review-checklist"></a>

## 📦 Release review checklist

Review exact scope, all required current gates, original native diagnostics,
selected parameters and workload, release manifest and restored hashes. Use
separate release libraries for different levels or workload scopes with the
same IP/version.

An intact historical restore is not a current qualification.
Do not patch sealed records to hide stale inputs: reaccept inputs and rerun
only the affected explicit producers. L5 and system-level qualification are
not implemented policies.


<a name="rtl-packaging-contract"></a>

## 🏗️ RTL packaging contract

An IP version is one qualified release, not a separate release for each bus.
The manifest identifies the exact logical files and the qualified interface
scope. Alternative top-level RTL views must not be compiled together.

### Logical workspace layout

```text
spec/                         # Authored specification and requirements
design/
  model/                      # Reference model
  rtl/
    csr/                      # Authored register map and generated collateral
    core/                     # Shared authored functional RTL
    interfaces/<itf>/         # Selected top, filelist, graph and constraints
dv/                           # Model and RTL verification sources and results
.fx/                     # Config, Evidence, Trace and Qualification
```

Only files included in the qualification inventory are published. The CSR
register map describes offsets, fields and register semantics; the SoC
composition owns absolute address mapping. The shared core is not duplicated
for different register transports. Each interface has its own generated top,
source closure and verification results. External dependencies are tracked
by their fingerprints rather than silently copied into every IP.

### Physical release storage

New releases keep the manifest, qualification metadata and distribution
notices directly accessible. The remaining logical files are stored in one
lossless ZIP payload. Package Load reconstructs the logical workspace; SoC
Import verifies the release and restores only the selected integration
closure. Historical directory releases remain readable. See the
[Package guide](#package) for save, load and explicit conversion,
and the [SoC guide](13_soc_integration.md) for composition and import.

### Historical metadata paths

Releases created from new workspaces use `.fx/`. Existing sealed releases retain their original
`.flexsoc/` paths and are verified without rewriting their inventories or
seals. Explicit load/compact and SoC import preserve those original bytes.
Use an explicit workspace path to inspect a restored historical release.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why does declaring a test in a testplan not establish a passing requirement?
2. How can an intact sealed result become stale?
3. Why must the selected interface and workload be recorded in an ASIC release?
4. Which physical checks belong to L5 rather than the L4 analysis boundary?

[↑ Return to the chapter index](readme.md)
