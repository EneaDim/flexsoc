# 🔀 RTL CDC — Clock domain crossing checks

CDC identifies observed inter-clock RTL dependencies and screens their
structural protection. It is independent of [RDC](../rdc/readme.md), which checks reset
crossings even within one clock domain.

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
CLI -> CdcAPI -> LocalExecutor -> CdcTask -> CdcResult -> CLI rendering
                                     |
                         persisted Graph / settings
                                     |
                          structural.py -> cdc/checks.py
```

The public API is `CdcAPI().execute(CdcRequest(...))`. The API submits exactly one Task. `CdcTask` consumes
Graph's existing Slang AST and index, then invokes the explicit rules in
`tasks/dv/rtl/cdc/checks.py`. `tasks/dv/rtl/crossing/structural.py` owns shared
connectivity facts and evidence operations. CDC does not invoke Slang, Yosys,
RDC or another producer. There is no aggregate crossing command.

The shared Evidence writer fingerprints the consumed AST, Graph index,
filelist, filelist manifest and workspace `.flexsoc/settings.json`. Graph
inspection also checks its live RTL/include closure. Changing a consumed
input, source or settings invalidates freshness. The input snapshot and
Graph status are checked again before publishing results. CDC and RDC have
separate evidence keys and separate reports for every interface. Changing
CDC-only intent invalidates CDC, not RDC. See the [Graph guide](../../../design/rtl/graph/analysis.md)
for the upstream lifecycle.

The clock intent is supplied by `clock_domains` and optional
`clock_relationships` in workspace settings. For example, a relationship
entry is `{"clocks": ["clk_a_i", "clk_b_i"], "relation": "asynchronous"}`.
Both names must be declared clock inputs; `synchronous` is the other supported
relation. Unspecified relations are not assumed asynchronous or synchronous;
periods alone do not establish a relationship. Only declare a relation that
matches the real design intent. A settings change requires explicit Config
acceptance and regeneration of stale upstream artifacts before rerunning.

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
| `--run` | Current Graph and settings; optional CDC intent | Generate the stage reports and record Evidence |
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
fx cdc --run --itf reg_iface
fx cdc --validate --itf reg_iface
fx cdc --summary --itf reg_iface
fx cdc --show --itf reg_iface
fx cdc --debug CDC-004 --itf reg_iface
fx cdc --debug CDC-X001 --itf reg_iface
fx cdc --show --itf reg_iface --json
fx cdc --summary --itf reg_iface
fx cdc --summary --require-closed --itf reg_iface
```

If Graph needs regeneration, use `fx graph --run --itf reg_iface` after
restoring its prerequisites. Generated files under the workspace are:

```text
dv/rtl/cdc/<interface>/summary.json
dv/rtl/cdc/<interface>/cdc.rpt
dv/rtl/cdc/<interface>/reviews.json  # only after explicit review decisions
```

The Evidence stage key is `dv/rtl/cdc/<interface>`, stored under
`.flexsoc/evidence/` as `evidence.json` and `evidence.sha256`. The result schema is
`flexsoc.cdc.slang.v10`. The optional authored `intent.tcl` is described below.

The numbered rule catalog is defined in `cdc/checks.py`; the shared AST facts
and review ledger live in `tasks/dv/rtl/crossing/`. Rules 008/009/010 reuse
qualified mailbox/Gray structural observations from rule 004. Only an exact
protected path (or a single receiving word with no separate multi-source
coherency issue) is marked PASS; rule 010 additionally requires qualified
mailbox control. The original protocol, reset and timing obligations remain
in 004/014/015. Partial coverage is not promoted to complete.

## Reading the result

Three independent dimensions must be read together:

| Dimension | Meaning |
| --- | --- |
| Technical status | Outcome of the supported analysis, not the process exit status |
| Freshness | Whether recorded inputs and outputs still match current artifacts and upstream Graph |
| Integrity | Whether the shared Evidence record and seal can be verified |

`CLEAN / VERIFIED` establishes current, intact evidence, not technical safety.
A recorded technical `FAIL` can have clean, verified evidence. A changed input
or output makes evidence stale; a damaged record or seal is corrupt. An
altered summary is not trusted as a historical result. Earlier result schemas
are stale; rerun the analysis against a current Graph.

| Technical/check status | Interpretation |
| --- | --- |
| `PASS` | Supported comparison succeeded within its declared scope |
| `FAIL` | A supported structural contradiction was identified |
| `REVIEW` | A finding, unproven protection or incomplete analysis requires attention |
| `NOT_RUN` | No analysis or optional operation was executed |
| `N/A` | Optional CDC static-intent check explicitly has no applicable declarations |

Coverage is separate: `PARTIAL` is not full verification; `OBLIGATION_ONLY`
identifies an unproved behavioral property (RDC sequencing); `NOT_RUN` and
`NOT_APPLICABLE` describe the optional intent operation. A coverage asterisk in the
terminal indicates a restricted JSON `coverage_scope` (including `PARTIAL*`
for local comparisons). It does not by itself imply PASS. A zero
finding count does not imply full coverage. The overall result cannot be PASS
while completeness is unestablished.

Sequential elements are observed RTL register signals, not physical flop
counts. Observed crossings are extracted dependencies; they are not unique
violations. Multiple checks can report the same crossing. Coverage diagnostics
identify extraction limitations, not automatically CDC/RDC violations. A larger
wrapper may add diagnostics without adding core crossings.

### Crossing assessment

The summary reports `assessment_counts` (PASS, FAIL, REVIEW) over **observed
crossings**, separately from the rule status and coverage. The three counts
always sum to `crossing_count`. `CDC-004` retains every observed crossing
with `assessment`, `assessment_reason`, `assessment_scope`,
`assessment_obligation`, `obligation_status` and `assessment_coverage`; `status` in the rule observation remains the rule's
screening status. No crossing is suppressed by an assessment.

The terminal separates three dimensions: crossing structural assessment,
verification obligations (`OPEN` or `CORRECTION_REQUIRED`), and analysis
coverage. Every observed crossing has `assessment_coverage: OBSERVED_PATH_ONLY`.
A structural PASS still has an open behavioral or physical obligation. The
rule inventory shows `observation_status` (including `NO_FINDING` for a
coverage-only REVIEW), independently of the conservative JSON rule `status`.
`NO_FINDING` does not mean PASS. Selected check views show the crossing ID,
assessment, protection, obligation state, coverage and compact Source RTL /
Destination RTL columns. Every finding also has an RTL references column;
`--debug ID` expands the original source paths, ranges and protection
witnesses. JSON preserves complete source coordinates.

| Crossing assessment | Practical interpretation |
| --- | --- |
| PASS | Observed direct scalar chain, registered unit-step Gray sequence with a compatible direct vector chain, or correlated toggle mailbox topology. Local structural scope only. |
| FAIL | A definite structural CDC-005/006 violation for this endpoint pair. |
| REVIEW | Protection is not established, or only a vector/protocol candidate, timed path or reset-compatibility issue has been observed. |

A local PASS does not establish pulse width, clock intent, reset sequencing,
metastability MTBF or physical implementation. A zero-crossing inventory
means zero **observed** crossings, not a fully analyzed design. Unresolved
coverage still prevents a design-wide PASS. For example, an IP with one
recognized scalar chain and two FIFO pointer candidates reports one local
PASS and two REVIEW, not three safe crossings. Inspect the complete list with
`fx cdc --debug CDC-004 --itf axi_lite`. For RDC see the
[RDC guide](../rdc/readme.md#reading-the-result).

`--run` and `--summary` show domains, counts and check results. `--validate`
shows evidence and upstream status without repeating the check inventory.
`--show` displays up to three observations per check plus grouped limitations;
`--debug ID` displays all observations for one rule. Use the crossing
IDs printed in CDC-004 to select a single crossing. The debug selector chooses one rule, finding or crossing. `--json` returns the complete recorded result
with a separate `review` overlay. No inspection rewrites technical outputs
or Evidence; use `--isolated` to suppress saved CLI preference updates.

### RTL source traceability and REVIEW triage

Every observed crossing has a deterministic report-local ID (`CDC-X001`, etc.)
ordered by hierarchical endpoints and process positions. IDs are navigation
handles, not durable identifiers across RTL changes. `--debug ID`
shows endpoints, domains, assessment, reason, one observed dependency witness,
associated source positions and direct receiving-stage witnesses, when available.
It also previews related check findings; use `--debug ID` for their full
references. Unknown IDs are errors. An old-schema result is stale and must be
regenerated with `--run` before any decisions can be recorded.

Every finding (all eighteen rules) carries a report-local `finding_id` and `rtl_trace`: `kind`, `path`,
`protection_paths`, `locations`, `unlocated_signals`, and an explanatory `note`.
Locations retain the original Slang file, start/end lines, columns, hierarchical
signal and role: register assignment, process body/start, write guard,
combinational assignment, port declaration/binding, instance site or clock/reset
event. A missing or cross-file end coordinate is not guessed. The terminal
preview uses short file names; detailed output groups references by original
file and line range, preserving hierarchy. JSON retains complete coordinates. Resolve original relative paths from the project root used for
Graph. No source text is reparsed or read by the CLI.

`OBSERVED_DEPENDENCY_WITNESS` is one route through the extracted dependency
frontier (including possible data/control and conservative whole-signal edges),
not an exhaustive, sensitized bit path. Associated positions can include other
writes, reset branches, declarations and protection logic; they are not a claim
that every statement participates in a specific launch. `ASSOCIATED_LOCATIONS`
is used for grouped or non-path findings. `UNAVAILABLE` and `unlocated_signals`
explicitly report gaps. Intent/configuration findings also reference the relevant
configuration artifact; a missing RTL signal cannot have a source location.
`crossing_ids` associates findings with observed crossing pairs/groups when
known, and `related_checks` is the reverse index for a crossing. Checks with
zero findings have no artificial locations.

`review_counts` groups observed crossing REVIEWs by their primary reason:
`FIFO_PROTOCOL`, `GRAY_TRANSITIONS`, `HANDSHAKE_PROTOCOL`,
`PRE_SYNCHRONIZER_LOGIC`, `PROTECTION_NOT_ESTABLISHED`, `RESET_COMPATIBILITY`,
`CLOCK_TIMING_INTENT` or a remaining `PROTOCOL_OBLIGATION`. The categories are
triage labels, not additional check results; their counts sum to REVIEW in the
crossing assessment. A check with REVIEW and no findings is separately marked
`COVERAGE_ONLY`. A zero-crossing design may still have such checks. Inspect
unrecognized protection first, then the actual protocol obligations. Do not
promote candidates or coverage gaps to PASS just to reduce the count.

### Engineering review closure

The three dimensions have independent decision targets:

| Dimension | Open targets | Closure after manual acceptance |
| --- | --- | --- |
| `assessment` | Observed crossing REVIEWs and other unresolved rule findings | `PASS_REVIEWED` |
| `obligations` | Remaining protocol, reset, timing and integration obligations, including those on structural PASS crossings | `PASS_REVIEWED` |
| `coverage` | Partial/obligation-only/not-run check coverage, observed-path coverage and the `ANALYSIS` extraction-diagnostic inventory | `PASS_REVIEWED` |

Acceptance records an engineering decision against a specific technical snapshot.
It does not execute verification, remove a finding, make incomplete coverage
`COMPLETE`, or change `technical_status`. `PASS_REVIEWED` in the closure
matrix is displayed as PASS with basis REVIEWED, distinct from automatic PASS
or a dimension with no applicable targets. `OPEN` means at least one decision
is still required. `FAIL` blocks closure and cannot be accepted. A skipped
optional check may have its coverage exclusion reviewed, not its execution
fabricated. A missing, stale or corrupt technical result cannot be approved.
These are CDC/RDC analysis-coverage decisions, not simulation coverage waivers.

Use `--show` for the inventory and `--debug RULE`, `--debug FINDING` or
`--debug CROSSING` for exact source references, decision targets and history.
`--docs` needs no workspace and `--docs --debug RULE` selects one rule.

```bash
fx cdc --docs
fx cdc --docs --debug CDC-009
fx cdc --debug CDC-009 --itf reg_iface
fx cdc --debug CDC-009-F001 --itf reg_iface
fx cdc --accept CDC-009-F001 -m "$reason" --itf reg_iface
fx cdc --accept CDC-009 -m "$reason" --reviewer "$reviewer" --reference "$reference" --itf reg_iface
fx cdc --accept coverage:CDC-016 -m "$reason" --itf reg_iface
fx cdc --accept all -m "$reason" --itf reg_iface
fx cdc --revoke CDC-009-F001 -m "$reason" --itf reg_iface
fx cdc --summary --require-closed --itf reg_iface
```

IDs above illustrate syntax only; consult the current report before deciding.
A rule selects its findings and rule coverage; a finding selects its own
review dimensions; a crossing ID selects only that crossing's targets, not
other grouped findings that reference it. `all` selects all eligible targets
of this interface, not all interfaces or the shared `--all` view filter.
An optional `assessment:`, `obligations:` or `coverage:` prefix restricts the
same selector to one dimension. `coverage:ANALYSIS` selects the extraction
limits. Separate messages may be recorded for separate finding IDs.
The report-local identifiers are bound to a sealed snapshot, not transferable
across RTL revisions. No old review CLI aliases are retained.

Both acceptance and revocation require a nonempty `-m/--message`. The local
account is used as the default reviewer; it is not an authenticated engineering
identity. If omitted, the ledger explicitly records that no external reference
was supplied. Provide `--reviewer` and `--reference` when required by the
review process. Every bulk justification must support all selected targets.
No eligible targets or invalid metadata returns a nonzero exit code without
changing the ledger. A bulk acceptance may record eligible targets even in a
result containing FAIL; the FAIL remains blocked and closure cannot pass.
`--summary --require-closed` exits 0 only for `PASS` or `PASS_REVIEWED`.
Ordinary `--run` and `--validate` retain their existing exit-code contracts.
The workflow never automatically accepts a review.

Decisions are stored in `reviews.json`, with their UTC timestamp, metadata,
selected target IDs, original observation/source references and the hash
inventory of the exact `summary.json` and sealed technical Evidence record.
The independent Evidence stage key is `dv/rtl/cdc/<interface>/reviews`.
The technical report and summary are never rewritten by a decision. A changed
input, Graph, intent or recorded result invalidates the active decisions;
a new analysis with different sealed bytes needs new decisions. An identical
sealed snapshot may retain its decisions. Revocation appends a new event and
preserves history. A changed or unsealed ledger is invalid and not overwritten;
restore the intact ledger and its seal from a trusted copy. The JSON CLI/API
result exposes `review.status`, `dimensions`, `counts`, `targets`, `history`,
`snapshot`, and `ledger_state` separately from `details`. The summary shows a
closure matrix and per-check closure; selected views retain source ranges and
review metadata. Full technical evidence remains available even after closure.

RDC uses exactly the same operations with independent reports and ledger;
see the [RDC review examples](../rdc/readme.md#engineering-review-closure).

## Structural extraction shared with RDC

The AST reader uses elaborated symbol identities, active generate scopes,
instance ports, assignments, edge events and simple reset guards. It traces
register-to-register dependencies and transparent aliases, including scalar
inversion. Supported integral typedefs, nested packed records and bounded
fixed arrays of integral elements are normalized in memory using Slang type
identities. Static members/elements, packed selections, concatenations and
width-preserving bindings preserve lane dependencies for supported layouts
up to 256 bits. Dynamic selections widen conservatively. Exact selected
clock/reset events and disjoint static driver lanes can resolve without
intermediate wires; mixed/overlapping/unknown drivers remain ambiguous.
Constant-false branches are excluded. Resolved elaborated `Parameter` and
`EnumValue` references with fitting two-state values can supply constant reset
assignments even when the reference itself has no `constant` field. A single
plain blocking assignment in an `always_comb` block can be transparent;
conditional, multi-statement, computed or conflicting drivers cannot qualify
as direct wiring. Function calls retain argument and
conservative external-read dependencies. Unsupported calls, procedural
control flow, sequential blocking writes, unions, wider layouts and other
opaque constructs remain gaps. Latches retain possible data and enable
paths, not a transparency/timing model. Memory semantics and arbitrary
function side effects are not proven. There is no Yosys fallback.

## Check catalog

| ID | Implemented screening | Reference / scope |
| --- | --- | --- |
| CDC-001 | Edge event and normalized clock domain inventory | Domain completeness |
| CDC-002 | Missing relations and explicit timed clock relationships | Clock intent / STA obligation |
| CDC-003 | Unresolved or undeclared clock origins | Clock domain completeness |
| CDC-004 | Inter-clock sequential data dependencies | Annex A.5, Fig. 49 (partial) |
| CDC-005 | Candidate second synchronization stage absent | Fig. 49 (partial) |
| CDC-006 | Candidate first-stage consumer and output/event taps | Structural extension |
| CDC-007 | Non-direct receiving-domain paths after crossing | Structural extension |
| CDC-008 | Non-scalar or unknown-width crossings | Fig. 50 (partial; no control proof) |
| CDC-009 | Multiple independent lanes or launch signals at a receiver | Multibit coherency screening |
| CDC-010 | Per-write receiving control paths and synchronization candidates | Fig. 50 (partial) |
| CDC-011 | Receiving-lane reconvergence and common-launch reassembly | Structural extension |
| CDC-012 | Observed combinational dependencies before receiving stages | Structural extension |
| CDC-013 | Non-transparent combinational clock drivers with mux/gate fan-in inventory | Annex A.6, Fig. 52 (partial) |
| CDC-014 | Bidirectional synchronized control and toggle/delayed-XOR pulse candidates | Structural extension; protocol obligation |
| CDC-015 | Registered width-preserving XOR / right-shift Gray candidates, including a restricted automatic function form | Gray transition obligation |
| CDC-016 | Reciprocal equal-width direct Gray chains and observed pointer-indexed dual-clock array storage | FIFO structural candidate; no protocol proof |
| CDC-017 | Optional literal static data-input / clock references | Section 4.3.7, Annex C Fig. 9; verification obligation, no suppression |
| CDC-018 | Config / Graph boundary clock and stream consistency | Partial boundary screening; no standard collateral parser |

### Protection and failure criteria

| CDC-004 protection observation | Meaning |
| --- | --- |
| `DIRECT_CHAIN` | Direct receiving stages observed |
| `RESET_UNRESOLVED` | Direct stages observed; reset compatibility unresolved |
| `RESET_MISMATCH` | Direct stages observed with different resets |
| `BUNDLED_DATA_CANDIDATE` | Synchronized control associated with capture |
| `PRELOGIC_CHAIN` | Direct receiving stages after combinational launch logic; unresolved glitch/stability obligation |
| `MAILBOX_TOPOLOGY` | Correlated full payload writes and toggle/acknowledge guards with direct control chains |
| `FIFO_POINTER_CHAIN` | Registered unit-step Gray progression and compatible direct receiving stages |
| `FIFO_POINTER_CANDIDATE` | Reciprocal direct pointer chain and storage association, encoding not established |
| `FIFO_STORAGE_CANDIDATE` | Data path through observed pointer-indexed dual-clock storage |
| `TIMED_PATH` | Declared timing relationship; STA obligation |
| `NOT_ESTABLISHED` | No supported protection recognized; investigate the endpoint and coverage |

None establishes complete protocol or physical safety. CDC-001/003 may pass for the
observed register clock events; CDC-002 can pass the local observed-pair
comparison. An explicitly asynchronous direct scalar transfer with no second
stage and no diagnosed extraction gaps fails CDC-005. A similarly established
first-stage functional tap fails CDC-006. Unknown intent or incomplete
extraction retains REVIEW. Direct topology is separate from reset compatibility.
Further unconditional stages with matching clock/reset domains extend the
recognized chain; multiple/mixed drivers cannot qualify a stage. Declared
simple synchronous reset does not obscure direct release-stage topology.

### Data, control and protocol candidates

- **CDC-008–010:** independent bit synchronization does not establish word
  coherency. Capture controls must be common to every observed write consuming
  the crossing data. A guard on a different write does not establish protection.
- **CDC-011/012:** receiving-lane reconvergence and common-launch reassembly
  remain distinct from separate lanes with different launch identities. Unknown
  writes conservatively affect all observed lanes. Combinational dependencies
  are observations, not proof of glitch behavior.
- **CDC-013:** clock mux/gate shapes, boundary event inputs, other controls,
  sequential drivers and affected receivers are reported; no synchronous
  relationship or glitch freedom is inferred from such logic.
- **CDC-014:** mailbox candidates require observed synchronized control of
  capture and return control on a source update. The narrower qualified mailbox
  topology requires a single full non-reset write on each data/control register,
  direct payload capture, matched guards, request toggle only while request
  equals synchronized acknowledge, capture/acknowledge only on mismatch,
  direct control chains with compatible local resets and matched toggle
  initialization. Liveness, bundled-data timing and reset recovery are open.
  A toggle source, observed
  synchronized stage, direct delayed copy and XOR decoder form a pulse
  candidate. Stability, event spacing, loss/duplication and reset alignment
  remain obligations.
- **CDC-015:** exact width-preserving XOR/right-shift encoding or a restricted
  straight-line automatic single-input function with optional local increment
  can qualify as a Gray candidate. A bounded two-state evaluator additionally
  recognizes pure straight-line functions over 2–8 unsigned bits by checking
  every code word, zero initialization, bijectivity and one-bit cyclic
  progression. A local sequence assessment also requires matched unit-step
  binary/Gray updates and known zero resets. Unsupported expressions, signed
  conversions, external state, and wider noncanonical functions remain
  unqualified. Names alone are not evidence. Direct Gray
  chains do not require a separate capture-enable screen; one-bit progression
  and skew remain obligations.
- **CDC-016:** `RECIPROCAL_GRAY_ONLY` identifies reciprocal equal-width direct
  Gray chains; `DUAL_CLOCK_STORAGE_CANDIDATE` additionally requires observed
  dynamic write and a registered receiver of the same unpacked array, including
  a combinational indexed read traced to that receiver. Address dependencies
  must correspond to pointer registers in opposite clock domains. A complex
  encoder with a unique data-only local pointer dependency may qualify for
  the storage candidate, but `encoding_recognized: false` explicitly states
  that its encoding was not recognized; it must not be reported as Gray.
  Neither candidate proves full/empty, ordering, encoding progression or
  all memory/read variants. The associated pointer and storage crossings
  remain REVIEW.

All 17 unconditional rules remain PARTIAL. The 18th rule, CDC-017, is the
optional static-intent operation. Unsupported protocols, arbitrary source
correlation, undeclared external launch intent, full clock switching modes and
complete memory semantics remain outside the established subset.

## Optional static input intent

When needed, author `dv/rtl/cdc/<interface>/intent.tcl` inside the run directory.
The literal subset of the Accellera 1.0 examples supported by the reader is:

```tcl
accellera_cdc::set_module -name demo
accellera_cdc::set_port -name sample_i -direction input -cdc_static clk_i
```

The module must be the elaborated top. The input must be an existing data port;
clocks must be declared boundary clock inputs. Multiple clocks may be written as
`{clk_a clk_b}`. Whole-line comments and backslash-newline continuations are
accepted; `-type data` is optional immediately after `-direction input`.
Commands and options outside this subset, substitutions, duplicate declarations
and incorrect modules are rejected, not evaluated or silently ignored. This is
not a general Tcl interpreter, full standard collateral parser or an approval
mechanism for waivers. A valid declaration produces a behavioral verification
obligation; no structural crossing is suppressed. Invalid port or clock
references produce a technical FAIL. The file is optional, never generated or
edited by CDC, and recorded as a consumed input on explicit `--run`.

## Accellera-oriented test mapping

These original repository probes are analogues of selected failure modes,
not the official vendor suite or a complete Annex C qualification. Run the
real-tool probes with `--require-eda`.

| Reference | Observable rule / qualification | Test entry point |
| --- | --- | --- |
| Annex A Fig. 49, Annex C Table 12 | CDC-004/005; direct scalar transfer vs two stages | `tests/integration/dv/rtl/cdc/test_real_crossing_qualification.py::test_accellera_structural_failure_modes` (one_stage, two_stage) |
| Annex A Fig. 50, Annex C Table 12 | CDC-009/010; double-registering a vector does not establish coherent capture | same function (bus_two_stage) |
| Annex A Fig. 52, Annex C Table 12 | CDC-013; combinational clock driver | same function (clock_logic) |
| Section 4.3.7 / Fig. 9 | CDC-017; literal pseudo-static reference validation and residual obligation | `tests/unit/dv/rtl/cdc/test_packed_paths.py` and `tests/integration/dv/rtl/rdc/test_real_graph.py` |
| FlexSoC structural extensions | CDC-005–007, 014–016; direct chains, taps, handshake, Gray/FIFO candidates and pulse decoder | `tests/integration/dv/rtl/cdc/test_real_crossing_qualification.py`, `test_real_packed_ast.py` |
| FlexSoC extraction extensions | Composite connectivity and external function reads | `test_real_struct_fields_and_array_elements`, `test_real_toggle_pulse_and_function_read` in the same qualification module |

Additional focused tests (in `tests/integration/dv/rtl/cdc/test_real_crossing_qualification.py`
unless otherwise noted):

| Check / scope | Positive and negative probe | Entry point |
| --- | --- | --- |
| CDC-005/006/007 | Direct chain, additional stages, incompatible reset, missing stage, tap and intervening logic | `test_real_synchronizer_topology`, `test_real_synchronous_reset_synchronizer` |
| CDC-010/014, Fig. 50 | Actual payload capture controlled by synchronized request, additional write without that control | `test_real_capture_control_is_per_write` |
| CDC-011 | Separate receive lanes and common-launch reassembly | `test_real_reassembly_of_synchronized_paths` |
| CDC-013, Fig. 52 | Gate, mux and latch-fed gate; no glitch-free assertion | `test_real_combinational_clock_driver_inventory` |
| CDC-015/016 | Reciprocal Gray paths with and without matching array-address dependence | `test_real_fifo_storage_address_relationship`, `test_real_gray_pointer_candidate` |

`test_real_gray_pointer_candidate` is in `test_real_packed_ast.py`.

## Qualification and regression

Run from the repository root in the existing Python environment. The focused
suite requires real pinned Slang for elaboration, and the fixture workflow
also requires the installed `fx` executable and existing RegGen dependencies.
No fake executables or mocked successful elaboration are used. Unit tests
exercise authored structural inputs; they do not replace real-tool probes.

```bash
source .venv/bin/activate
python -m pytest -v -rs tests/unit/dv/rtl/cdc tests/unit/dv/rtl/rdc
python -m pytest -v -s -rs tests/integration/dv/rtl/cdc tests/integration/dv/rtl/rdc --require-eda
python -m pytest -v -s -rs tests/e2e/ip/l2/structural/test_structural_workflow.py --require-eda
```

To qualify one fixture and preserve the reports for inspection:

```bash
run_logs="$(mktemp -d /tmp/flexsoc-crossings.XXXXXX)"
set -o pipefail
python -m pytest -v -s -rs \
    'tests/e2e/ip/l2/structural/test_structural_workflow.py::test_structural_workflow[multi]' \
    --require-eda --basetemp "$run_logs/runs" \
    2>&1 | tee "$run_logs/workflow.log"
```

Use `single` or `ethernet` for the other profiles. The test creates a fresh
workspace and runs Config, CSR RTL, RTL top, Filelist, Graph, SDC, Slang Lint,
CDC and RDC for all three interfaces. Existing authored clock periods are
preserved; 10 ns is only a fixture fallback. Model tests, testbench generation,
functional RTL simulation and coverage are not executed.

The E2E test requires completed Lint (not warning-free Lint), a full set of
18 check records per stage, at least one observed sequential element, clean
and verified Evidence and correct run exit codes. A technical FAIL is allowed
as an observed design result. It also checks Graph bytes and modification
times, preserved report bytes and equality of core-to-core crossing signatures
across interfaces (hierarchical endpoints, domains and CDC protection).
It prints summaries and captures the detailed views. It does not check all
wrapper-only paths for equality or prove every observed protection. Passing
this test qualifies the exercised workflow, not every rule or RTL design.

For technical triage, retain the actual `summary.json` files, text reports,
Graph artifacts, settings and relevant RTL, not just the terminal log.
Check the focused integration tests without skips before accepting a rule;
`--require-eda` makes missing required EDA coverage a test failure.

## Boundary launch intent

Declare `input_clock_domains` in Config for externally launched data ports
not covered by stream associations (see [Config](../../../config/readme.md)).
CDC-018 compares declared launch and observed receiving clocks, and reports
observed input capture without launch intent. A receiving-clock frontier
cannot establish the external launch domain. These boundary observations
are not inserted into the internal register-to-register crossing count.

## Triage example: multi-clock FIFO-based design

A report with several clock domains, identical core crossing signatures across
wrappers, `NOT_ESTABLISHED` protection and zero FIFO candidates is a successful
workflow but an open technical investigation. Inspect CDC-002 for missing
relationships, CDC-004/005/006/007 for topology, CDC-008–010 for data/control,
and CDC-015/016 for Gray/FIFO candidates. Correlate exact endpoints and source
locations with the actual FIFO and synchronizer implementation. Do not waive
findings because of an instance name or modify RTL solely to reduce counts.
A coordinated reset-epoch assumption also needs RDC review.

### Local handshake and Gray assessment

CDC-014 records a structural PASS for a qualified toggle/ACK mailbox with
correlated source and capture guards. CDC-015 records a structural PASS only
when both unit-step registered Gray updates and a qualified receiving chain
are observed. Other handshake/encoding candidates retain REVIEW. These local
findings retain explicit protocol, initialization/reset and implementation
obligations; a PASS finding is not protocol or physical signoff. Regenerate
CDC reports after a change of the report schema before making review decisions.

### Report storage

`summary.json` retains complete technical findings and source coordinates.
The text report is a compact rule/finding index; use `--debug ID` or JSON for
full RTL traces. New explicit review decisions store a sealed schema-2 ledger
with a shared trace table, preserving every historical observation losslessly.
Schema-1 ledgers remain readable and are not rewritten during inspection.
This changes storage, not crossing classification or review eligibility.

### Shared engine ownership

CDC consumes the common `Design` decoded from the verified Slang AST. Shared
finding construction and `CrossingRecord` publication are independent of the
CDC rule algorithms. The FlexSoC text report identifies the top, interface and
observed structural scope; use `--show` for recorded results and current review
closure, `--debug` for an individual check or finding. Neither view runs Slang.
