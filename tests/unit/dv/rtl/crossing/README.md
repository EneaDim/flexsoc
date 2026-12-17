# CDC/RDC/DFT conformance corpus

The structural analyzers consume the same elaborated design but answer
independent engineering questions. The corpus distinguishes observed
crossing topology, protection assessment, proof obligations and analysis
coverage. A missing crossing in a bounded probe is not a design signoff.

## Run the corpus

From the repository root, using the existing locked project environment:

```sh
python -m pytest -q -rs tests/unit/dv/rtl/crossing tests/unit/dv/rtl/cdc tests/unit/dv/rtl/rdc
python -m pytest -q -rs --require-eda tests/integration/dv/rtl/crossing tests/integration/dv/rtl/cdc tests/integration/dv/rtl/rdc
```

The first command includes component tests with authored semantic inputs,
public CLI contract tests and some tests requiring Slang. The second uses
actual elaboration; Slang is pinned in the toolchain lock (11.0.0 in the
baseline). A skipped test is not a successful native verification. For a
strict combined acceptance run, add `--require-eda` to both test selections.
The existing E2E structural workflow is
`tests/e2e/ip/l2/structural/test_structural_workflow.py`.

## Rule inventory and test map

The authoritative rule descriptions are the `RULES` catalogs in
`cdc/checks.py`, `rdc/checks.py` and `dft/checks.py` under `src/flexsoc/tasks/dv/rtl/`. Use
`fx cdc --docs`, `fx rdc --docs` and `fx dft --docs` to inspect them without a workspace.
The structural verification reference documents 17 CDC, 18 RDC and 6 DFT rules.
CDC-017 is retired without renumbering.
The table below maps families to existing test modules and does not imply
complete coverage of every rule or RTL construct.

| Rules | Component coverage | Native probe modules |
| --- | --- | --- |
| CDC-001–004 | `cdc/test_structural.py`, `cdc/test_event_lanes.py`, `crossing/test_domain_independence.py` | `cdc/test_real_crossing_qualification.py`, `crossing/test_real_domain_independence.py` |
| CDC-005–007, 011–013 | `cdc/test_event_lanes.py`, `cdc/test_structural.py` | `cdc/test_real_crossing_qualification.py` |
| CDC-008–010, 014–016 | `cdc/test_packed_paths.py`, `cdc/test_event_lanes.py` | `cdc/test_real_crossing_qualification.py`, `cdc/test_real_packed_ast.py` |
| CDC-018 | `cdc/test_packed_paths.py` | `rdc/test_real_graph.py` (CDC/RDC lifecycle); `crossing/test_real_graph_hierarchy.py`; E2E structural workflow |
| RDC-001–008, 012–013 | `rdc/test_checks.py` | `rdc/test_real_reset_shift.py` |
| RDC-009–011, 014–017 | `rdc/test_checks.py`, `crossing/test_domain_independence.py` | `rdc/test_real_reset_shift.py`, `crossing/test_real_domain_independence.py` |
| RDC-018 | `rdc/test_checks.py` | `rdc/test_real_graph.py`; E2E structural workflow |

Paths in the table are relative to the unit or integration `dv/rtl` roots.
Shared lane/frontier invariants and bounded-query checks are in
`crossing/test_query_scaling.py`. Review, evidence and public reporting
behavior are covered by `crossing/test_cdc_lifecycle.py`, the CDC/RDC public
contract tests, `cdc/test_review_closure.py` and `cdc/test_crossing_output.py`.

## Clock/reset independence matrix

`test_domain_independence.py` and the matching native probe use a single
launch-to-receiver dependency. The oracle follows from the clock and reset
identity of the two registers, not the current analyzer output.

| Receiver | CDC pair | CDC assessment | RDC pair | RDC assessment |
| --- | --- | --- | --- | --- |
| Same clock, same reset | Absent | N/A | Absent | N/A |
| Asynchronous clock, same reset | Present | FAIL (unprotected) | Absent | N/A |
| Same clock, independent reset | Absent | N/A | Present | REVIEW |
| Asynchronous clock, independent reset | Present | FAIL (unprotected) | Present | REVIEW |
| Asynchronous clock, no reset | Present | FAIL (unprotected) | Present (RDC-010) | REVIEW |
| Unresolved clock and reset (component only) | Present | REVIEW | Present (RDC-009) | REVIEW |

The unknown case must not be relabeled as resetless. The tests also check
that running either analysis does not alter the other analysis's result.
Local assessments do not imply that the overall design is safe.

## Constraint-aware regression requirements

The structural consumers use Graph and project settings with optional SDC.
The following regression requirements remain
applicable to the bounded SDC and DFT extensions described below:

- Preserve the matrix and existing no-SDC behavior. Keep the clock/reset
  relationship independent of the structural protection assessment.
- Cover primary clock names versus physical targets, virtual clocks, exact
  hierarchical selectors, generated clocks, ambiguity and missing bindings.
  Reject unsupported selector semantics rather than treating them as empty.
- Parse a bounded declarative Tcl subset without execution. Distinguish
  recognized STA-only commands from unsupported syntax. In particular the
  existing SDC template emits `set_clock_uncertainty`,
  `set_input_transition` and `set_load` alongside primary clock, clock-group
  and I/O delay declarations. A consumer must report how it handles these.
- Treat contradictory settings and SDC declarations as diagnostics, not
  implicit overrides. External I/O delays are not proof of launch clocks.
- An asynchronous clock group or false path must not suppress an
  unprotected crossing. Case analysis may only prune proven inactive
  branches under a recorded mode; other modes remain unverified.
- Retain explicit reset intent and proof obligations; SDC cannot replace
  reset polarity, sequencing, isolation or protocol guarantees.
- Add positive, negative and unresolved native probes for new behavior.
  DFT now screens pre-scan RTL; post-insertion scan checks require distinct
  applicability and native implementation inputs.

For performance comparison use identical inputs, environment and scope.
The existing `scripts/profile_structural.py` measures parse, extraction,
analysis and encoding on a saved Graph reproducer. Suite wall time and peak
RSS are useful regression context, not native analysis throughput. Record
external tool revisions and exact oracle scope before comparing engines.

## CROSS-02: declarative SDC component

`flexsoc.tasks.dv.rtl.crossing.sdc.resolve_sdc(text, ast, top)` consumes
native Slang AST facts and SDC text without executing Tcl or modifying its
inputs. It returns typed clock, group, I/O delay and STA-only declarations;
errors include the originating logical command line. This is a component
contract, not itself a safety assessment. The optional CLI input is described below.

Supported syntax:

| Command | Accepted subset |
| --- | --- |
| `create_clock` | Positive finite `-period`, optional `-name`, optional two-edge `-waveform` (0 <= rise < fall < period), one explicit port/pin or named virtual clock |
| `create_generated_clock` | Explicit `-name`, one physical `-source`, exactly one positive integer `-divide_by` or `-multiply_by`, optional previously declared physical `-master_clock` and `-invert`, one explicit port/pin target |
| `set_clock_groups` | `-asynchronous`, at least two disjoint explicit `-group` collections |
| `set_input_delay`, `set_output_delay` | One previously declared reference `-clock`, finite numeric delay, optional `-min` or `-max`, direction-compatible top ports |
| `set_clock_uncertainty`, `set_input_transition`, `set_load` | Nonnegative finite value and explicit matching collection, classified STA-only |

Names use exact literal selectors. `get_ports` indexes top-level Port
nodes, `get_pins` indexes child Port nodes using slash-separated instance
paths, `get_cells` indexes actual child Instance nodes (available through
`resolve_objects`, for subsequent exception-audit commands), and
`get_clocks` resolves previously declared clock names. Signal identities
come from `internalSymbol`, not the AST Port address. Active named generate
scopes and unnamed generate-array elements with an observed integer index
are supported. Escaped identifiers, opaque or cached bodies, unsupported
instance-array representations and packed bit selections without actual
observed named ports are not guessed. Collection order is preserved and
zero/multiple matches are rejected. Clock names are not port aliases.

One command per logical line, full-line `#` comments, LF/CRLF, backslash
newline continuation, whitespace-separated words, single-level braced
lists, simple double-quoted literals and one level of explicit selector
substitution are accepted. Tcl variables, scripts, `source`, `exec`,
expressions, semicolon-separated commands, arbitrary nested substitutions,
patterns/filters, `-add`, `-add_delay`, unsupported options, unsupported
commands and contradictory declarations fail explicitly. The supported
subset is deliberately narrower than general Tcl/SDC. Timing numbers retain
the input file's units; no implicit time-unit conversion is performed.

Generated-clock transforms are declarations only. Master/source
correspondence, physical clock roots and relationship conflicts with Config
are addressed in subsequent sections; waveform correctness is not proven. External I/O delays and
asynchronous groups do not prove protection. Unsupported case analysis and
exception directives fail rather than disappearing from coverage; the
bounded case-analysis extension is described below.
The real hierarchical Slang probe is `test_real_sdc.py`; the component
suite also consumes output of the existing SDC template generator. Neither
component success nor a skipped native probe establishes native qualification.

## CROSS-03: optional SDC input lifecycle

CDC and RDC accept `--sdc <workspace-relative-or-absolute-path>` only with
`--run`. The selected file must be a regular, non-symlink `.sdc` inside the
IP workspace. Selecting the existing SDC stage's canonical output requires
its current accepted Evidence; another explicitly authored file is directly
fingerprinted. No automatic acceptance or generation occurs. Read-only
operations follow the recorded input, and input edits make results stale.

The resolver maps declared primary clock names to distinct observed clock
roots. Asynchronous pairs supplement Config only when both clocks resolve;
contradictions and duplicate root declarations are errors. Config is not
modified, and I/O delay references do not become inferred input clock intent.
Unresolved physical clocks produce coverage diagnostics. Generated-clock
binding is extended by CROSS-04 below. `summary.json` records SDC declarations,
bindings, relation decisions and the selected path. An SDC declaration cannot
suppress a crossing or change the structural protection assessment.

Existing SDC production and netlist-based OpenSTA analysis are unchanged.
The native lifecycle probe exercises actual Graph and SDC generation as well
as authored file selection and invalidation. The component tests exercise
selection/acceptance without claiming native Graph production.

## CROSS-04: generated clock binding

The resolver reuses the structural event-root and polarity information. A
generated clock must bind its source to one preceding physical master (or
an explicitly selected master), and its target to an observed register
clock. Transparent aliases corroborate only a 1:1 transform and the
observed inversion. For a register-derived target, the register's own
clock must trace to the declared source. The calculated period is authored
intent, not a proof of division, phase or duty cycle. Unsupported derivations
remain unresolved with diagnostics; register-derived waveforms require
review. Asynchronous groups may refer to resolved generated clocks, but
never to two aliases of one observed root. No automatic synchronous
relationship or protection is inferred.

## CROSS-05: stable mode event roots

`set_case_analysis 0|1 [get_ports ...]` (or an exact pin alias) records a
stable input assumption. Conflicting declarations, including contradictory
values on inverted aliases, fail. Unresolved/non-scalar/non-input targets
and inputs without supported event-mux application generate diagnostics.
Only unique scalar conditional assignments with simple selectors and direct
scalar branches are used to resolve event roots. The original structural
data graph and glitch-review obligations remain unchanged; every mode is
conditional, not proof of safe transitions. Gate disabling, arbitrary data
pruning and sequential constant propagation are intentionally not supported.
Run each authored SDC mode independently; no implicit scan/functional modes
or merged results are created. The native tests exercise clock and reset mux
roots in three modes; they require Slang.

## CROSS-06: timing exception audit

Supported declarations: explicit asynchronous, logical-exclusive and
physical-exclusive groups; clock-to-clock `set_false_path` (optional setup/hold),
`set_max_delay` (including literal datapath-only or ignore-clock-latency intent),
and `set_multicycle_path` (integer value, compatible setup/hold and start/end
flags). Both endpoints must use exact `get_clocks` collections. These are
bounded declarations; supported dialect flags are not a guarantee of native
OpenSTA acceptance. Broad, pin/through, edge-specific, reset-path, wildcard and
unsupported commands fail explicitly. Exclusivity does not replace Config
relationships. The audit indexes existing CDC/RDC crossing pairs, adds source
line references, and records assessment/protection counts independently of
structural findings. A timing cut affecting a timed CDC path creates an
explicit diagnostic; unresolved clock mappings remain review. No-match is
not full timing-path coverage or an engineering waiver. A native RTL case
requires Slang; actual STA path matching remains a native-tool obligation.

## CROSS-07: incomplete sequential event coverage

An incomplete clock/reset event extraction is not evidence of a resetless
launch or a common domain. Keep actual dependencies as unresolved CDC/RDC
review findings, including launches whose event tuple is empty. A complete
resetless source is still distinct from an unknown source reset; only a
known asynchronous source may be classified as RDC-010. Do not qualify
synchronization or reset distribution from incomplete event facts. Clock
binding and exception audits likewise require complete observed events.
Retain common-domain fast paths when all possible launches are complete;
unknown launch events require dependency traversal. The focused component
matrix covers complete, resetless, and incomplete source/receiver cases.
The real multi-edge RTL probe requires Slang and is not qualified by the
component tests alone.

## DFT, shared Graph and qualification

Use the same locked environment and add `tests/unit/dv/rtl/dft` and
`tests/integration/dv/rtl/dft` to the corresponding selections above.
The structural reference describes the bounded six-rule pre-scan catalog,
explicit shift assumptions and `<top>.sdc` contract. All three consumers
use the persisted Graph and the same structural extraction. Accellera is
an engineering reference, not a runtime input. `test_sdc_lifecycle.py`
checks that legacy intent files are ignored; `test_real_graph_hierarchy.py`
checks inter-instance CDC/RDC and DFT clock partitions using real Slang.
`test_query_scaling.py` retains the active structural lane/frontier tests.
The scoped qualification component tests under `tests/unit/core/qualify`
exercise real Evidence and controlled producer observations: optional DFT
allocation must not change unallocated L2 releases, and missing, stale,
failed, open or unsealed shift evidence must block the allocated release.

A component or policy test is not a native RTL execution. Complete the
strict `--require-eda` structural and qualification selections from the
patch README in the pinned environment before declaring native acceptance.
Native STA, OpenCDC/CheckRTL and large-design comparisons require separate
recorded inputs and real tools; scan insertion, ATPG, full hierarchical
abstraction, full SDC semantics and Accellera exchange remain outside this scope.
