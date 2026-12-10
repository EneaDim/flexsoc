# 🔄 RTL RDC — Reset domain crossing checks

RDC identifies reset origins, release structures and data dependencies that
may be affected by reset assertion or release. A reset hazard can exist even
between registers using the same clock. RDC is independent of [CDC](../cdc/readme.md).

## Technical reference and scope

Accellera Systems Initiative, *Standard for IP Abstraction for Clock and Reset
Domain Crossing Integration*, version 1.0, March 2026:
[official standard (PDF)](https://accellera.org/images/downloads/standards/cdc/CDC_Standard_v1.0.pdf).
Annex A describes relevant failure modes; informative Annex C, Table 12
(pp. 118–120), relates examples to qualification scenarios. The identifiers in
this guide are FlexSoC rule IDs, not official Accellera rule IDs. The mappings
are references for structural checks, not a normative compliance matrix.

The scope is RTL structural screening. Full Tcl collateral interoperability,
IP-XACT, IP abstraction export, formal execution, STA and physical signoff
are outside this scope. Structural recognition does not prove a protocol,
metastability performance, glitch freedom or timing closure.

## Architecture and inputs

```text
CLI -> RdcAPI -> LocalExecutor -> RdcTask -> RdcResult -> CLI rendering
                                     |
                         persisted Graph / settings
                                     |
                          structural.py -> rdc/checks.py
```

The public API is `RdcAPI().execute(RdcRequest(...))`. It submits one Task. The shared structural reader
consumes Graph's existing AST; RDC-specific rules live in
`tasks/dv/rtl/rdc/checks.py`. RDC does not invoke CDC, Slang, Yosys or another
producer. The [CDC guide](../cdc/readme.md#structural-extraction-shared-with-rdc)
describes common extraction capabilities and limitations.

The shared Evidence writer fingerprints the consumed AST, Graph index,
filelist, filelist manifest and workspace `.flexsoc/settings.json`. Graph
inspection also checks its live RTL/include closure. Changing a consumed
input, source or settings invalidates freshness. The input snapshot and
Graph status are checked again before publishing results. CDC and RDC have
separate evidence keys and separate reports for every interface. Changing
CDC-only intent invalidates CDC, not RDC. See the [Graph guide](../../../design/rtl/graph/analysis.md)
for the upstream lifecycle.

Reset intent comes from workspace `clock_domains` (clock, reset and reset
polarity) and clock relationships where relevant. RDC does not consume CDC's
optional static intent. External reset ordering and arbitrary isolation
semantics are not inferred from signal names or equal clock periods.

## Commands and artifacts

The normal workflow is explicit: generate Filelist and Graph for the chosen
interface, then run CDC or RDC. Lint and SDC are separate stages used in the
qualification workflow; neither is a direct prerequisite of the crossing
Task. If Graph is missing, stale or corrupt, resolve its prerequisites and
regenerate it explicitly. There is no hidden elaboration or repair.

All actions accept `--ws`, `--project-root`, `--itf`, `--json` and the common
`--isolated` option (disable saved CLI preferences). Interfaces are
`reg_iface`, `tlul`, `axi_lite` and `axi` (IP or SoC).
Set `fx config --itf <interface>` once to reuse the selected interface. Select only one action. No setup
or editable extraction script is required.

| Action | Required inputs | Side effects |
| --- | --- | --- |
| `--run` | Current Graph and settings | Generate the stage reports and record Evidence |
| `--validate` | Previously recorded result and current upstream dependencies | Read only |
| `--summary` (default) | Existing result, if any | Read only |
| `--show` | Existing result, if any | Read only |
| `--debug ID` | Recorded rule, finding, crossing or review target | Read only: full detail |
| `--docs` | None; optional `--debug RULE` | Read only: supported rule catalog |
| `--accept ID` / `--revoke ID` | CLEAN, VERIFIED analysis; explicit target and nonempty `-m` | Record or reopen engineering decisions with independent Evidence |
| `--summary --require-closed` | Current result and review Evidence, if required | Read-only closure gate |

`--run` exits 1 on technical FAIL, unavailable/invalid evidence or execution
error. Completed REVIEW exits 0. `--validate` exits 1 for unavailable or
invalid evidence, but can succeed for a recorded technical FAIL. Neither
exit code 0 nor a successful E2E test constitutes signoff. Summary and show
are inspection operations, including for historical results when available.

```bash
fx graph --validate --itf reg_iface
fx rdc --run --itf reg_iface
fx rdc --validate --itf reg_iface
fx rdc --summary --itf reg_iface
fx rdc --show --itf reg_iface
fx rdc --debug RDC-009 --itf reg_iface
fx rdc --debug RDC-X001 --itf reg_iface
fx rdc --show --itf reg_iface --json
fx rdc --summary --itf reg_iface
fx rdc --summary --require-closed --itf reg_iface
```

If Graph needs regeneration, use `fx graph --run --itf reg_iface` after
restoring its prerequisites. Generated files under the workspace are:

```text
dv/rtl/rdc/<interface>/summary.json
dv/rtl/rdc/<interface>/rdc.rpt
dv/rtl/rdc/<interface>/reviews.json  # only after explicit review decisions
```

The Evidence stage key is `dv/rtl/rdc/<interface>`, stored under
`.flexsoc/evidence/` as `evidence.json` and `evidence.sha256`. The result schema is
`flexsoc.rdc.slang.v9`. There are no RDC-specific authored extraction inputs.

The numbered rule catalog is defined in `rdc/checks.py`; shared AST and
review support lives in `tasks/dv/rtl/crossing/`. RDC-007 marks qualified
local release topology PASS while retaining physical/reset obligations.
RDC-013 marks propagation PASS only when all observed receivers match that
qualified local chain. RDC-017 marks the polarity of observed guarded
source-data writes PASS only when all those writes are blocked during reset;
RDC-015 still requires temporal isolation verification. Unresolved assertion
roots, independent reset sequencing and partial coverage remain reviewable.

## Reading the result

The [CDC guide](../cdc/readme.md#reading-the-result) describes the common status,
coverage, exit-code and rendering contract. In particular, a clean, verified
RDC result is not necessarily a safe design; `REVIEW` may represent an
unproved mitigation or a coverage gap. `PARTIAL*` denotes a comparison
restricted to its `coverage_scope`. RDC-014 uses `OBLIGATION_ONLY`, not a
completed behavioral check. The terminal includes reset type counts in
addition to observed reset domains. Crossings, check findings and coverage
diagnostics are separate counts, not unique RTL violations.

`assessment_counts` summarizes each observed RDC-009/010 crossing once.
`DIRECT_RESET_BLOCKING_CANDIDATE`, `CONTROL_CANDIDATE` and `NOT_ESTABLISHED`
describe per-crossing structural evidence. `RESET_DISTRIBUTION` is a distinct
local PASS when a recognized untapped reset-release chain feeds the
receiver's observed synchronous reset guard, without a functional data RHS
use or other observed reset lane. All receivers and IDs are retained and
grouped by reset generator. Every observed independent-reset
hazard remains REVIEW in the current subset: a control candidate is not proof
of safe isolation timing or reset ordering. Rule-level FAILs (for example a
contradictory reset polarity) remain visible and determine overall technical
status independently of the crossing counts. A zero-crossing result does not
establish complete reset coverage.

Use `--debug RDC-009` or `--debug RDC-010` for the crossing
IDs. Select any recorded crossing with `--debug RDC-X001` . The same source trace format
and navigation rules as the [CDC guide](../cdc/readme.md#rtl-source-traceability-and-review-triage)
apply to all eighteen RDC rules, including reset-release groups, propagation,
sequencing, isolation, and boundary intent. Source references include the
associated clock/reset processes, assignments, receiving guards and hierarchical
connections when observed. The dependency witness is conservative, not a proof
of safe reset timing. Unfiltered `--show` previews up to three observations per
rule; detailed views group original file ranges; all coordinates remain in JSON. Missing locations are explicit, not inferred.

`review_counts` separates `PROTECTION_NOT_ESTABLISHED` from
`RESET_ISOLATION_OR_SEQUENCE` for observed crossing REVIEWs. A REVIEW rule with
zero findings is separately marked `COVERAGE_ONLY`; a grouped sequencing
obligation is not another data crossing. The terminal shows `NO_FINDING` for
coverage-only REVIEWs, not PASS, and displays structural assessment, open
verification obligations, coverage and RTL reference columns independently.
The current RDC assessment does not
promote independent-reset hazards to PASS based on a control candidate alone.
Investigate the actual reset, guards, isolation and receiving process using
source locations before deciding whether RTL or verification intent must change.

### Engineering review closure

RDC supports the same explicit engineering decision lifecycle as
[CDC](../cdc/readme.md#engineering-review-closure). The three independently reviewed
dimensions are assessment, obligations and analysis coverage. The observed
RDC technical result, original coverage and source trace are preserved. A
reviewed reset contract or accepted coverage exclusion is not automatic proof
of safe reset ordering. Structural FAIL cannot be accepted.

```bash
fx rdc --docs
fx rdc --docs --debug RDC-015
fx rdc --debug RDC-014 --itf reg_iface
fx rdc --debug RDC-014-F001 --itf reg_iface
fx rdc --accept RDC-014-F001 -m "$reason" --itf reg_iface
fx rdc --accept obligations:RDC-014 -m "$reason" --itf reg_iface
fx rdc --accept all -m "$reason" --itf reg_iface
fx rdc --revoke RDC-014-F001 -m "$reason" --itf reg_iface
fx rdc --summary --require-closed --itf reg_iface
```

The required message must describe the real engineering justification.
The optional reviewer and reference follow the CDC decision contract. The selected interface owns its
`dv/rtl/rdc/<interface>/reviews.json` and separate sealed Evidence stage
`dv/rtl/rdc/<interface>/reviews`. CDC approval cannot affect RDC and approval
of one interface cannot affect another. Source references, original technical
statuses, diagnostic inventory, decision history and stale review states remain
available in JSON and targeted views. `PASS_REVIEWED` indicates explicit
engineering closure, not an increase in measured coverage or signoff. See the
CDC guide for exact selection rules, freshness, and exit-code behavior.

## Authored reset relationships

`reset_groups` in `.flexsoc/settings.json` declares a coordinated external
reset epoch (see [Config](../../../config/readme.md)). Such observed data crossings
are annotated `COORDINATED_EPOCH` and remain REVIEW until the consumer
quiesce, reset assertion, local release and traffic restart contract is
verified. Do not equate distinct reset ports or suppress hazards on the basis
of a group. Generated resets are still analyzed in the RTL. A local
`RESET_DISTRIBUTION` PASS retains assertion/release and physical obligations.
Enum and parameter constants in supported synchronous reset branches are
recognized through elaborated types.

## Reset domain model

| Reset type | Meaning |
| --- | --- |
| `asynchronous` | Resolved asynchronous reset event |
| `synchronous` | Resolved declared or independently observed internal reset used in a synchronous constant branch |
| `no_observed_reset` | No reset observed in the supported extraction |
| `unresolved` | Reset/event classification incomplete |

The JSON `reset_type_counts` and terminal classification table expose these
categories. Synchronous reset recognition requires a complete single-clock
process testing a declared boundary reset or an internal reset already
observed as a resolved asynchronous reset event with the same normalized
polarity. Supported forms are a simple first reset branch or an unconditional
final constant reset override with nonblocking target writes. An ordinary
enable is not inferred to be a reset. Compound or otherwise unrecognized
synchronous reset conditions remain outside the established subset. `no_observed_reset` is an observation, not proof that the RTL is
intentionally resetless. Static selected event lanes resolve through exact,
unique transparent wiring and hierarchical port bindings. A selected internal
reset has its own identity (e.g. `top.u_reset.pipe[0]`), not the external reset
identity. Mixed drivers and nontransparent reset logic remain ambiguous.

## Check catalog

| ID | Implemented screening | Reference / scope |
| --- | --- | --- |
| RDC-001 | Reset event and normalized domain inventory | Domain completeness |
| RDC-002 | Declared reset polarity and simple event/guard consistency, including scalar inversion | Annex A, Figs. 45–47 (partial) |
| RDC-003 | Unresolved or undeclared reset origin | Domain completeness |
| RDC-004 | Known boundary input not declared as reset | Fig. 48 (partial) |
| RDC-005 | Direct asynchronous reset without proven release synchronization | Fig. 51 (partial) |
| RDC-006 | Sequential reset driver clock mismatch or ambiguity | Fig. 44 (partial) |
| RDC-007 | Candidate scalar or packed constant-release reset synchronization chain | Fig. 51 (partial) |
| RDC-008 | Candidate reset synchronizer intermediate-stage consumers | Structural extension |
| RDC-009 | Data dependency across different or unresolved reset domains | Section 5 (partial) |
| RDC-010 | Async-reset launch to destination without observed asynchronous or recognized synchronous reset | Structural extension |
| RDC-011 | Data paths from multiple reset domains reaching the same receiving lane | Structural extension |
| RDC-012 | Non-transparent combinational reset driver and grouped mux/gate fan-in | Annex A.6, Fig. 52 (partial) |
| RDC-013 | Observed reset propagation and normalized origin | Partial structural consistency |
| RDC-014 | Assertion/release ordering | OBLIGATION_ONLY; Section 5 |
| RDC-015 | Simple data gating and direct reset guards | Section 5; candidate only |
| RDC-016 | Per-crossing receiving control clock/reset domains | Section 5.6; partial |
| RDC-017 | Observed direct reset blocking polarity | Section 5.6; partial |
| RDC-018 | Config / Graph boundary reset-domain association | Partial; no standard collateral parser |

### Reset identification and release

RDC-001/003 may pass for observed register reset events; RDC-002 may pass the
comparison of fully resolved observed declared reset polarities independently
of unrelated data gaps. These are scoped PASS results, not full coverage.
RDC-004 fails when a known clock is used as reset. RDC-006 fails for a direct
sequential reset driver in a declared asynchronous clock domain without
diagnosed extraction gaps; unknown relationships retain REVIEW.

RDC-005/007/008 recognize scalar and packed constant-release reset chains.
A full packed asynchronous constant assertion and unconditional
constant-injecting shift must drive the receiving reset with the observed
clock and correct polarity. Intermediate data, event and output consumers
are checked for taps. Release observations group receivers sharing a reset
and clock. An external reset might be synchronized outside the IP; absence
of a recognized internal chain is not necessarily a violation. Recovery/removal
and permitted reset sequences remain obligations.

### Crossing and mitigation

- **RDC-009/010:** asynchronous assertion at the source may cause an
  asynchronous transition at the receiver. A synchronous destination reset
  does not remove this hazard. RDC-010 specifically concerns destinations
  without observed reset, rather than resolved synchronous reset domains.
- **RDC-011:** reconvergence is evaluated at receiving lanes, not automatically
  across the whole vector. Unknown writes conservatively contribute to all
  lanes; application-level correlation across lanes remains unresolved.
- **RDC-012/013:** combinational event paths report mux/gate shapes, reset fan-in,
  controls, sequential drivers and receivers. Propagation observations group
  reset identities; no glitch-free switching is established.
- **RDC-014:** sequencing is `OBLIGATION_ONLY`, not behavioral proof.
- **RDC-015–017:** only controls associated with the actual crossing write
  are considered. Simple direct scalar guard levels are inspected for
  blocking polarity; unrelated writes cannot establish isolation. Temporal
  correctness under all reset sequences remains an obligation.
- **RDC-018:** compares available Config/Graph boundary information, not full
  Accellera reset control collateral.

The 17 structural checks are PARTIAL. Arbitrary reset conditions, external
or compound synchronous reset intent, complex isolation, latch timing and
complete reset ordering remain outside the established structural subset.

## Accellera-oriented test mapping

The repository's original structural probes are analogues of selected
failure modes, not the official vendor suite.

| Reference | FlexSoC observation | Real-tool probe |
| --- | --- | --- |
| Fig. 44 | RDC-006 direct reset driver in an asynchronous clock domain | `test_accellera_reset_failure_modes[cross_clock]` |
| Fig. 45 | RDC-002 declared vs observed reset polarity | `test_accellera_reset_failure_modes[wrong_polarity]` |
| Figs. 46–47 | RDC-002 polarity conflict across clocks / inversion | `test_accellera_reset_failure_modes[mixed_polarity]`, `[inverted]` |
| Fig. 48 | RDC-004 explicit clock input misused as reset | `test_accellera_reset_failure_modes[clock_as_reset]` |
| Figs. 13–17, 25, 51 | RDC-005/007/008 reset release and stage taps | `test_accellera_reset_failure_modes[direct]`, `test_real_reset_shift` |
| Fig. 52 | RDC-012 combinational reset path | `test_accellera_reset_failure_modes[glitch]` |
| Section 5 / Figs. 26–30 | RDC-014–017 sequencing, isolation and control obligations | `tests/unit/dv/rtl/rdc/test_checks.py` (partial structural probes) |
| FlexSoC extension | RDC-009/010 distinguish synchronous from no observed reset | `test_accellera_reset_failure_modes[synchronous]` |

Additional focused tests:

| Reference / check | Focused scenarios | Real-tool entry point |
| --- | --- | --- |
| Fig. 51, RDC-005/007/008 | Correct hierarchical packed release, tap and incorrect release | `test_real_reset_shift` |
| RDC-011 | Independent receiving lanes versus a combined logic cone | `test_real_reset_convergence_per_receiving_lane` |
| Section 5, RDC-014–017 | Direct blocking, wrong polarity, additional unblocked write, control in another domain | `test_real_reset_isolation_controls` |

The real-tool functions are in `tests/integration/dv/rtl/rdc/test_real_reset_shift.py`.
Use `--require-eda`; a skipped probe is not qualified. Unit tests separately
exercise authored structures and negative cases.

## Qualification and regression

```bash
python -m pytest -v -rs tests/unit/dv/rtl/rdc
python -m pytest -v -s -rs tests/integration/dv/rtl/rdc --require-eda
python -m pytest -v -s -rs tests/e2e/ip/l2/structural/test_structural_workflow.py --require-eda
```

Run from the repository root in the existing Python environment. See the
[CDC qualification guide](../cdc/readme.md#qualification-and-regression) for the
shared post-Lint workflow, fixture prerequisites, workspace/log retention
and exact E2E acceptance criteria. The focused real-tool suite must execute
without skips to qualify its reset scenarios. A passing E2E establishes the
workflow contract, not absence of reset hazards.

## Triage example: independently reset domains

Inspect RDC-005/007/008 by reset and receiving clock before examining each
receiver. For RDC-009/010, compare the source and destination reset identity,
clock and the destination's reset classification. For RDC-014–017, inspect
the actual guard of each crossing write and the intended assertion/release
sequence. A reported resetless destination may be intentional or an extraction
limitation; inspect its RTL before deciding. A coordinated reset-epoch design
assumption is not a waiver or proof of isolation. Do not change reset intent
or suppress a finding merely to obtain a PASS.

### Generated assertion identity and local release

RDC normalizes exact scalar aliases and inversions of an observed combinational
reset gate to that gate's identity and polarity. Two different gates with the
same fan-in remain distinct. RDC-003 requires resolved declared boundary
inputs; opaque, ambiguous, cyclic or sequential fan-in remains open. The
`generated_reset_assertions` inventory relates qualified local release chains
to the same observed assertion signal. It does not merge the downstream reset
domains or infer simultaneous release, glitch freedom or recovery/removal.
RDC-012/013/014 and crossing obligations continue to report these limitations.
Regenerate RDC results before making decisions against the new schema.

### Report storage

`summary.json` retains complete technical findings and source coordinates.
The text report is a compact rule/finding index; use `--debug ID` or JSON for
full RTL traces. New explicit review decisions store a sealed schema-2 ledger
with a shared trace table, preserving every historical observation losslessly.
Schema-1 ledgers remain readable and are not rewritten during inspection.
This changes storage, not crossing classification or review eligibility.

### Shared engine ownership

RDC shares the decoded design and finding representation with CDC, not its
rule algorithms. `CrossingRecord` owns report inspection and publication. The
FlexSoC text report identifies the actual top and interface; its structural
assessment is not signoff. `--show` and `--debug` inspect existing results and
review decisions without invoking native analysis.
