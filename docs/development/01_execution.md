# 🏗️ Execution and object ownership

[📚 Documentation](../readme.md) · [📖 Development guide](readme.md)

*Software architecture · Execution ownership*

**🎯 At a glance.** Understand the CLI → API → Executor → Task → Result boundary and how shared objects preserve explicit stage ownership.

**🎓 Learning objectives.** Follow a request through its context, dependencies, native process and concrete result.

## 🧭 In this chapter

- [🏗️ Execution boundaries](#execution-boundaries)
- [🏗️ Shared domain objects](#shared-domain-objects)
- [🏗️ Public API and presentation](#public-api-and-presentation)
- [🔬 Development and verification](#development-and-verification)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **API and executor** | Submit exactly one typed task; preserve injection and context isolation. |
| **Task and shared objects** | Own stage lifecycle and technical interpretation; reuse existing domain readers. |
| **Result and rendering** | Display observations without launching a producer or accepting Evidence. |

> [!IMPORTANT]
> Preserve the existing engineering contracts and stage ownership. See [AGENTS.md](../../AGENTS.md) for the permanent contributor rules.

The active public path is **CLI → stage API → Executor → Task → Result**.
No Task may dispatch another engineering stage implicitly. Domain readers may
consume verified artifacts without running a producer. The architectural goal
is composition with explicit ownership, not a class for every helper function.

<a name="execution-boundaries"></a>

## 🏗️ Execution boundaries

| Object | Responsibility |
| --- | --- |
| Stage API | `execute(request)` submits exactly one typed Task |
| Executor | Return that Task's concrete result |
| LocalExecutor | Activate one execution context and run the Task |
| ExecutionContext | Scope process dependencies and observation to one invocation |
| ProcessRunner | Native process execution, detached viewers, observed exit codes and durations |
| ExecutionMetrics | Measure and publish invocation-local filesystem and native-process telemetry |
| InternalTask | Own the stage lifecycle and technical interpretation |

CLI observers attach to the same context used by LocalExecutor. The context is
restored on success or exception; direct domain use outside an invocation gets
an isolated runner. Existing Task `run()` signatures are retained, so the
context is accessed through `ExecutionContext.current()` rather than passed
through every native backend parameter.

No global process results or hidden
stage scheduling are introduced. Batches report raw native return codes; the
owning domain determines its technical outcome. Metrics and command logs are
operational telemetry, not acceptance Evidence.

<a name="shared-domain-objects"></a>

## 🏗️ Shared domain objects

`Workspace` resolves a root without creating it or reading Config.
`Configuration` owns the authored settings schema and document I/O;
`ConfigTask` owns explicit setup and acceptance. `RuntimeSettings` independently
persists CLI preferences under a workspace-local lock. `EvidenceStore` owns
canonical inventories, fingerprints and seals. Its format and freshness rules
are unchanged; `EvidenceTask` owns public inventory actions.

Use these objects directly when reading shared technical inputs. Do not construct
ConfigTask or EvidenceTask as a utility. Other domain readers will follow the
same principle as their stages are consolidated. Keep clock/reset intent in
Configuration, structural observations in the Slang-derived Graph, and use the
existing reconciliation for SDC and TB. No new elaboration is implied by these
shared objects.

<a name="public-api-and-presentation"></a>

## 🏗️ Public API and presentation

All active APIs use `execute(request)` and accept an optional Executor at
construction. The CLI command catalogue drives both dispatch and root help.
No aggregate legacy facade remains. Request, Result and Task can share a module
when cohesive; separate domain components only for a real responsibility.

Run, Setup and Validate should present essential status and actionable errors;
Summary aggregates, Show exposes details, and Debug selects a recorded target.
JSON remains an action-specific machine-readable contract. Operation completion,
technical outcome, freshness, integrity and qualification must not be conflated.

### Native progress and logs

All commands use the invocation-local CLI observer. A terminal shows an
indeterminate spinner, actual elapsed time, the producer-supplied phase
when available and the actual native tool. A native log path is displayed
when available, but its contents are never automatically tailed. A completed
child displays its actual exit code, not a technical PASS. Plain and JSON output do not contain animated terminal controls.

For logged producer actions in an existing workspace, the command transcript
is stored under `.fx/logs/`. Captured native output is included in the
transcript; separately written native logs remain in their owning artifact
directory and are referenced by path in the transcript and process metrics.
Read the latest matching transcript without running a Task:

```bash
fx syn --show --itf tlul --log
fx sta --show --stage post_syn --itf tlul --log
fx mtest --log
```

`--log` is a root-level read-only inspection action. Explicit `--ws`, `--itf`,
`--stage` and `--test` select a transcript using its recorded command line;
omitted selectors mean the latest transcript for the command, except the
workload-based ASIC commands where an omitted test means `smoke`.
Open a referenced native log directly with `less` for its full content. This
action does not recreate missing historical transcripts or launch tools.
Commands without a configured workspace have live presentation but no
workspace transcript. Operational logs are not stage acceptance Evidence.


The shared offline HTML palette in `templates/reporting/palette.css.j2` defines
FlexSoC orange for identity, blue for technical accents and semantic green,
yellow and red for outcomes, with dark and light variants. Model and RTL report
templates include it directly. Keep domain-specific data and report layouts,
not duplicated color definitions. Future reporting should reuse these tokens
without inventing metrics or substituting a generic PASS for domain outcomes.

<a name="development-and-verification"></a>

## 🔬 Development and verification

Use English docstrings and meaningful comments on non-obvious invariants.
Preserve native tool exit codes, exact artifacts, Evidence schemas and public
CLI selectors during structural refactoring. Run actual local process tests,
workspace isolation and API dispatch regressions, then real-tool stage tests
under the pinned environment. A missing EDA tool is not a successful regression.

### Technical readers and producers

Tasks own explicit public operations. A consumer of recorded artifacts composes
with the domain object, not with another Task. `ReferenceModel` and
`RegisterBanks` own authored inventories. `Filelist` verifies the source closure
and provides a relocated native filelist; `Graph` inspects the recorded Slang
artifacts against that closure. Neither reader invokes an upstream producer.
`FilelistTask` and `GraphTask` alone own generation and publication. Reuse these
readers from SDC, lint, crossing analysis, testbench, simulation, coverage,
formal and qualification. Do not retain obsolete Task helper aliases.

`ModelScenarios` discovers authored test entry points without importing them.
Native model backends execute Python, C or MATLAB/Octave using the invocation's
ProcessRunner. The Model Tests Task aggregates observed results and owns the
Evidence lifecycle. `FabricGenerator` generates the selected fabric in staging;
SocTask owns input acceptance, final publication and rollback. The common
interface vocabulary distinguishes supported RTL interfaces from the IP
qualification scope.

Read-only `--show` is the detailed view of recorded Task results; `--summary`
is the aggregate view. A workflow may omit redundant informational calls, but
this does not remove either operation from the public CLI. Inspection must not
run a native producer or change the engineering records.

### Verification and qualification ownership

The structural crossing engine separates `Design` and its typed records from
Slang AST decoding (`structural.py`) and shared finding construction
(`findings.py`). CDC and RDC retain independent checks. `CrossingRecord` owns
recorded result inspection and explicit publication; only the selected CDC/RDC
Task requests analysis. `LintBackend` runs native tools, `LintRecords` inspects
recorded priorities, and `LintTask` owns production and Evidence publication.
Views never reclassify diagnostics or execute an analyzer.

`RTLVerification` owns authored scenario inventory and recorded execution
inspection. `Simulator` owns a single native simulation attempt, its build and
observations. `RTLVerificationReport` generates an offline derived report;
only explicit Report writes its own Evidence, never execution Evidence.
`Coverage` reads measured points; CoverageTask owns measurement. The
`FormalVerification` component plans and inspects existing proofs;
FormalTask owns explicit setup, acceptance and native attempts. IP and SoC
share these components. Graph, Filelist and clock/reset intent remain the
shared inputs; no new native elaboration is introduced by the readers.

`Trace` correlates recorded results and authored allocations without publishing;
TraceTask explicitly writes the report. `L1Policy` and `L2Policy` evaluate
existing records and collect their inventories without running producers.
`Qualification` verifies existing attestations; QualifyTask owns decisions and
seals. Package consumes Qualification and Release directly. Source hashes of
changed policy modules can make previous L2 decisions stale; a historical
release remains loadable without inventing a current qualification.

The fixture `IPFlowRunner` owns its command list and workflow-local measurements
and uses ProcessRunner for public `fx` invocations. It is an explicit example
workflow, not another Executor or a hidden dependency scheduler.

Workflow
measurements cover whole CLI calls, while invocation metrics cover native work;
filesystem snapshots at both scopes remain for now. Do not treat either as
engineering Evidence or assume they are free on very large build trees.

### Reporting contract

Use the common FlexSoC palette for offline Model and RTL HTML explorers. Keep
identity, scope, technical outcome, freshness, integrity and the underlying
artifact links distinct. CDC/RDC text reports identify the top and interface,
state the observed structural scope and refer to the current engineering review
rather than implying signoff.

Show is the detailed read-only Result view;
Summary aggregates, and Run executes the requested producer. Derived HTML
reports require an explicit Report action. New stages should follow this
contract without inventing a common data schema for unrelated metrics.

Native progress and command completion expose absolute log and metrics paths
(including PPA trial workspaces). These are operational references, not
portable Evidence identifiers; other artifact references may remain relative.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Where is a native result interpreted?
2. Why must a reader not construct an unrelated Task?
3. Which data is telemetry rather than technical Evidence?

[↑ Return to the chapter index](readme.md)

## Performance engineering and native ownership

Native EDA tools own design transformations and physical calculations. Python
owns orchestration, structural screening, evidence, result normalization and
read-only cross-domain correlation. Do not introduce Python rewrites of native
design artifacts. Synthesis selects reset-preservation cell identities from the native JSON
and applies attributes in Yosys; native selection and EQY regressions are
required before accepting this change in a release.

Measure before optimizing. Record input identity, tool versions, result
cardinality, elapsed time, memory and output bytes. Distinguish tool execution
from Python parsing, analysis and publication; never infer native CPU or memory
from Python timings. Compare complete results, including limitations and review
obligations. Do not weaken integrity or coverage for performance.

For an existing Graph reproducer archive (settings, graph index and native AST),
use the read-only developer benchmark on Linux/WSL:

```bash
python scripts/profile_structural.py "$HOME/flexsoc-rdc-reproducer.zip" --itf axi --scope cdc
python scripts/profile_structural.py "$HOME/flexsoc-rdc-reproducer.zip" --itf axi --scope rdc
```

Each invocation measures a separate Python process. RSS is the cumulative
process high-water mark in KiB, not a phase allocation. This diagnostic calls
structural analysis directly; it does not run Slang, publish Evidence or measure
the entire CLI lifecycle. Use `/usr/bin/time -v fx ...` on a disposable workspace
for the full command, and existing native execution metrics for subprocesses.

### Evidence and qualification

Evidence hashes file contents in bounded blocks. Repeated verification is an
intentional integrity boundary: a same-size edit with restored modification
time must still be detected. Do not cache hashes by filesystem metadata or
remove the pre/post-publication checks. Measure redundant verification on
real lifecycle workloads before proposing changes to this shared contract.
