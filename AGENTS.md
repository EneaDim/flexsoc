# FlexSoC — Coding Agent Contract

This is the **permanent, stage-independent contract** for work on FlexSoC.
It defines **how to plan, design, implement, test, document, and deliver** a
change, not which stage is currently under development. Do not record patch
numbers, temporary failures, stage-completion claims, or personal workspace
paths here. Those belong in the current task plan, stage documentation, and
release notes.

The active checkout, approved stage design, and actual tool interfaces are the
sources of truth for implemented behavior. Never invent commands, file paths,
features, or test results.

## 1. Engineering principles

- **Simple, modular, readable, object-oriented Python.** One responsibility per
  component; one obvious execution path for each user action.
- **No overengineering, overkill, or overcoding.** Do not add wrapper chains,
  decorative classes, trivial one-line helpers, generic lifecycle frameworks,
  factories, registries, per-stage Executors, redundant manifests, speculative
  HPC infrastructure, or parallel implementations.
- **Deep refactoring is allowed.** Redesign a stage from its approved contract
  rather than copying the existing implementation. Remove real complexity,
  not just move lines into other modules. Keep active consumers working during
  migration; remove obsolete code only after its callers are migrated.
- **No new legacy.** Do not create compatibility adapters or fallback paths for
  obsolete behavior. Never treat archived code as the design specification.
- **Stage autonomy first.** Depend only on technical inputs actually consumed.
  Missing optional upstream stages or traceability links do not block a
  standalone operation unless an explicit policy requires them.
- **No hidden work.** A command does not silently set up, validate, execute,
  install, download, repair, migrate, or clean another part of the workflow.
- Develop independent IP flows unless the user explicitly requests system/SoC
  orchestration.

### Active code and historical material

Inspect only the active files needed for the change. By default **do not read,
copy, import, or execute** `tests/old_tests/`, `docs/old/`, `old_backend`, archived
implementations, or historical patches. Investigate them only on explicit user
request or when a concrete active-call-site migration requires it; explain why.
Do not delete historical material or active functionality without confirming
its replacement and the user's approval.

## 2. Mandatory plan before implementation

**One stage at a time, reviewed vertically from CLI to Result.** Before changing
production code, prepare a **single concise stage plan** and discuss material
design decisions with the user. For a new stage or deep redesign, obtain design
agreement before implementation. Do not begin by translating old classes into
new classes with the same responsibilities.

The plan **must cover all of these areas**, even when the conclusion is
"no change required":

| Plan area | Questions to answer |
|---|---|
| **Stage design** | Purpose, ownership, operations, inputs, outputs, required and optional dependencies, authored versus generated files |
| **CLI** | Public commands and flags, conflicting options, `-h` sections, terminal/JSON rendering, exit-code semantics |
| **API** | Request and Result types, public call, exactly one Executor invocation, errors |
| **Executor** | Existing execution path and boundaries; no stage-specific logic or new layer unless justified |
| **Task** | Methods, operation dispatcher, technical producers, Evidence checks, persistence, readable control flow |
| **Evidence / Traceability** | Which owned inputs or outputs are accepted, when hashes are checked, downstream freshness, optional links |
| **Unit tests** | New and regression cases for each supported action, errors, state changes, read-only guarantees |
| **Integration tests** | Real public CLI/API/Executor/Task/Result path, actual file effects and tool prerequisites |
| **E2E extension** | Where the stage fits in existing progressive flows, real commands and executables, observable acceptance criteria |
| **Documentation** | Stage guide, architecture/lifecycle guide if affected, help examples, test documentation |
| **Release** | Exact baseline, scope of changes, patch verification, WSL commands, commit and rollback |

For the stage, write a compact operation matrix: **action → required inputs →
side effects → Result → Evidence → errors → tests**. Explicitly mark actions
that are not applicable. Plan tests from the **approved behavior**, not from
private implementation details or historical assertions.

**Execution order:**

1. Inspect the supplied baseline and current active stage.
2. Agree on stage behavior, ownership, and public interface.
3. Plan Unit, Integration, and E2E coverage, including real-tool prerequisites.
4. Implement and simplify **Task / Request / Result**, then API / Executor
   integration, then CLI / rendering, without mixing ownership.
5. Add and run relevant tests; extend progressive E2E without fabricating tool
   outcomes. Investigate failures rather than weakening assertions.
6. Update help and living documentation in the same change.
7. Replay the incremental patch on a clean baseline, verify hashes and
   rollback, then deliver complete WSL instructions.

Do not declare the stage done on the strength of Unit tests alone when its
contract requires an external producer or full workflow verification.

## 3. Required high-level architecture

**CLI → API → Executor → Task → Result → CLI rendering**

The normal call is:

`CLI → StageAPI.execute(request) → LocalExecutor.execute(StageTask(request)) → StageTask.run() → StageResult → CLI.render()`

This is an architectural description, **not** a requirement to add wrapper
methods with these exact names. Match the active public API and use the
shortest clear call chain.

| Component | Owns | Never put here |
|---|---|---|
| **CLI** (`interfaces/cli/`) | Click arguments, option validation, `-h`, calling the API once, errors/exit codes, Rich/JSON rendering | Technical algorithms, SHA-256, subprocesses, producers, persistence |
| **API** (`api/`) | Typed public entry point, Request forwarding, one Executor invocation, Result return | Reimplementation of Task actions, renderer, additional facades |
| **Executor** (`executors/`) | Execute the requested Task once; currently local, future execution policy when actually needed | Knowledge of individual stages, implicit upstream calls |
| **Task** (`tasks/`) | Owned inputs, validation, real producer, Result construction and persistence | CLI rendering, invoking an Executor, running other stages silently |
| **Result** | Actual outcome, paths, diagnostics, technical data, Evidence state when applicable | Hidden work, fabricated PASS, UI markup |
| **Evidence** | Generic SHA-256, seals, accepted file sets, Integrity/Freshness | Stage parsers, domain-specific decisions, producer calls |
| **Traceability** | Links among available specifications, test plans, tests, and results | Fabricated links or blocking unrelated standalone Tasks |

**Keep the boundaries visible in the code.** Do not insert a second dispatcher,
manager, adapter, or service between adjacent layers merely for consistency.
The API must not bypass the Executor; the Task must not call it.

## 4. Stage file design: Request, Result, Task

Prefer a coherent **Request → Result → Task** definition for each concrete
stage. These are real responsibilities, not permission to invent extra types.

- **Request**: typed values identifying the intended action, configured paths,
  options, and required inputs. No I/O or tool execution in its constructor.
- **Result**: structured, truthful output and operation outcome. Expose a
  stable dictionary representation only when consumed by API/CLI/JSON. Keep
  operation status, technical status, Freshness and Integrity distinct.
- **Task**: one concrete owner of the stage's behavior and side effects.

### Task lifecycle and method organization

Organize the concrete Task so that the supported actions are easy to find:

1. `setup()` — create only the stage's editable templates when applicable.
2. `validate()` — explicitly accept owned authored files **or**, for a
   generated-output stage, accept produced files after `--run`.
3. `run()` — **short dispatcher invoked by the Executor**, not the technical
   implementation of CLI `--run`.
4. `summary()` — read current Result/Evidence without side effects.
5. `show()` — read detailed Result/Evidence without side effects.
6. Additional **named technical producers**, such as `generate_graph()` or
   `execute_tests()`, only when the stage has a real producer.

Use this order when it improves reading the file; do not add unsupported
methods, empty stubs, or forwarding-only wrappers to satisfy a template.
The name `run()` at the Task layer means dispatch, while CLI `--run` means
**request the stage's explicit producer**. Make that distinction visible in
help, code, and tests.

**Keep technical operations linear.** A developer should be able to open a
producer method and understand, top to bottom: prerequisites and Evidence
check → one tool invocation → diagnostics and outputs → truthful Result and
provenance. A few lines of direct logic are better than a one- or two-line
helper that only forwards the same arguments. Extract a method **only** for
substantial reuse, an independent technical responsibility, or to make a
complex step independently understandable.

### Code readability: docstrings and comments

- **Every class, function, and method in newly written or refactored Python
  code must begin with a meaningful English triple-quoted docstring** (the
  first statement in a function body). Include private methods and callbacks.
- A one-sentence docstring is enough for a trivial method. Explain inputs,
  side effects, invariants, or errors when the behavior is nontrivial.
- In long Task methods, add **short English comments at logical phase
  boundaries** so the lifecycle is apparent without jumping through helpers.
- Use English for all new code comments and docstrings, including CLI/API,
  Executor, and tests. Comments explain intent and non-obvious constraints,
  not every assignment or obvious condition.
- Apply the same readability standard to the relevant CLI and API. Do not
  split files into more modules just to make individual files appear smaller.

## 5. Operation and Evidence contracts

**Setup → user edit → Validate → Run → Show / Summary** is a conceptual
sequence; only expose operations meaningful for the actual stage.

| Operation | Exact ownership and side effects |
|---|---|
| `--setup` | Copy owned, complete authored templates; preserve edits; evidence ok accepting inputs. |
| User edit | External change to authored files; never silently accepted. |
| `--validate` for authored inputs | Verify the stage-owned files and explicitly register accepted SHA-256 via generic Evidence; no producer. |
| `--run` | Check necessary accepted inputs once, run **only** the requested real tool once, persist technical Result/diagnostics/provenance; do not call `validate()` implicitly. |
| `--validate` for generated outputs | After explicit `--run`, accept generated artifacts/logs through Evidence; the earlier run remains `GENERATED` until acceptance. |
| `--summary`, `--show`, `--list`, `--json` | Read only existing Results, Integrity and Freshness; no repairs, new fingerprints, producers, or generated logs. |

A stage with no authored files needs no `setup`. A stage with no technical
producer needs no CLI `--run`. A successful generation can have technical
status `GENERATED` and **exit code 0** without implying validated or correct
artifacts; failed tool execution must remain a failure. Do not turn file
hash matches into proof of functional correctness.

Keep three dimensions independent:

- **Result** — technical and operation status (`GENERATED`, `PASS`, `FAIL`,
  `NOT_RUN`, etc.).
- **Freshness** — whether inputs and dependent results are current (`CLEAN`,
  `STALE`, etc.).
- **Integrity** — whether accepted artifacts and record seals match
  (`VERIFIED`, `CORRUPT`, etc.).

Evidence is generic and shared by all stages. A Task calls Evidence rather
than reimplementing `hashlib`, seals, or file-acceptance bookkeeping. A
validated edit may make an old downstream Result `STALE`; validation must
never rerun the downstream tool. Traceability connects available
**CDS → TDS → Requirements → Testplan → Model Tests / RTL Tests** and later
results. Missing optional links are visible gaps, not invented failures.

Reject unsafe paths, altered seals, malformed records and missing inputs
explicitly. No automatic repair, migration, or acceptance in a reader.

## 6. CLI design, help, and UX

Use the established **Click + Rich** stack and the existing shared rendering
mechanisms. Design the CLI as an understandable object-oriented component
**where a class carries actual responsibility or state**; do not introduce a
static-method-only class or an extra command wrapper merely to claim OOP.

The CLI handler should reveal four steps in this order:

1. Resolve the requested action and reject conflicting flags.
2. Build one typed Request using the provided workspace/project context.
3. Invoke the public API **once** and receive a Result.
4. Render that Result and set an accurate exit code.

All tool execution, domain validation and persistence belong below CLI.
`--json` is a rendering option, not an additional Task action. Console views
must be consistent with JSON and must not change Results. Explicit valid CLI
option overrides may update separate run-local operational preferences, never
hardware Config/Evidence. Actions and destructive flags are not persisted;
scripts and regression tests isolate preferences. HTML reporting is an explicit
producer consuming existing recorded artifacts.

### FlexSoC visual language

Use the established FlexSoC accent colors, without duplicating style logic:

- **Orange `#FF9B3D`**: command identity, main titles and section emphasis.
- **Light blue `#64C9FF`**: option headings, paths and useful references.
- **Semantic colors** for verified success, genuine failure, warnings and
  `STALE`/`NOT_RUN`; never use color as the only information channel.
- Rich tables with stable labels, readable widths and meaningful ordering.
  Plain or JSON output must remain usable without color.

### Every public `-h` must be complete

Keep a predictable help layout, when relevant to the command:

1. **USAGE** — exact invocation and arguments.
2. **WORKFLOW** — supported operations in their real order and meaning.
3. **QUICK START** — runnable examples with explicit required context.
4. **FILES / RESULTS** — authored inputs, generated outputs, record/log paths.
5. **LIMITATIONS / PREREQUISITES** — real tools, pins, required inputs and
   currently unavailable capabilities.
6. **OPTIONS** — grouped by action, workspace, output and diagnostic options.

Do not advertise nonexistent flags, pretend tool output is validated, or hide
an external prerequisite. Check `fx <stage> -h`, error messages, command
success/failure, `--summary`, `--show`, and `--json` whenever a stage changes.

## 7. API and Executor design

- **API:** keep a small typed public entry point. Construct/forward the
  Request, invoke the Executor once, return the Task's Result. No parsing,
  rendering, tool-specific checks or duplicate business logic.
- **Executor:** preserve one real execution boundary. The local Executor
  invokes the Task exactly once; it must not know the stage or run other
  Tasks. Do not implement remote/grid/HPC machinery until requested.
- Prefer an existing explicit dependency injection point if needed for
  testability or future execution policy, not a new hierarchy of interfaces.
- Errors must retain diagnostic meaning across layers; do not convert a
  tool failure into a successful operation merely to make the CLI green.

## 8. Tests: real tools, meaningful behavior

Every changed stage needs a documented **test plan before implementation**.
Keep tests in clear domain-owned directories, e.g.:

```text
tests/
  unit/<stage>/             # direct Task/Result and contract behavior
  integration/<stage>/      # real CLI -> API -> Executor -> Task -> Result
  integration/levels/      # cross-stage progressive qualification where applicable
  e2e/                     # real progressive workflows with the actual toolchain
  fixtures/                # explicit versioned inputs when necessary
```

Do not invent directories merely to match this illustration; align the active
checkout. Test names describe behavior, **not patch numbers or private helper
names**. Use `tmp_path` and isolated workspaces, simple fixtures, and clear
Given/When/Then structure when it helps.

### Unit tests

- Exercise the real code for every supported action and relevant negative
  state: missing input, malformed edit, unaccepted changes, `STALE`,
  `CORRUPT`, tool failure, record integrity and read-only views.
- Public stage tests invoke the real root CLI, API, Executor, Task and Result.
  Use only the necessary explicit stage prerequisites. Pure component tests
  exercise isolated algorithms and policy truth tables, not native success.
- If a unit-level operation itself invokes an external executable, use the
  **real executable**; do not mock subprocesses or fabricate its output.

### Integration tests

- Exercise the actual public CLI through API, Executor, Task and Result.
- Use the **real producer** when the operation includes one (RegGen, Slang,
  Python test runner, GCC, Octave or another tool as applicable).
- Assert exit codes, JSON, file content, tool logs, provenance and
  read-only behavior (hashes/mtimes unchanged after views).
- Do not simulate a working tool or bypass its pinned version.

### End-to-end tests

- **Extend the existing progressive E2E flows** rather than adding a new E2E
  suite for every patch. Exercise the full sequence of real `fx` commands and
  real external tools, with isolated test workspaces.
- A producer is run only at its explicit step, and its acceptance occurs only
  at the explicit validation step, if supported.
- Keep the distinction between a technically successful command and a
  complete qualification result. Preserve native tool diagnostics on failure.
- Execute real E2E when the required toolchain is available and the agreed
  scope permits it; otherwise mark the check `NOT_RUN` or `SKIPPED` and give
  the user exact WSL commands. Do not report an unexecuted flow as PASS.

**No fake native executables, simulated EDA success, or doctored assertions.**
Public stage and lifecycle tests never replace the production chain or tool
results. Isolated component policy tests may supply controlled boundary inputs
only to verify the policy itself; they are not native acceptance tests.
Environment isolation is allowed. A missing dependency may justify a documented skip. An installed tool
that fails is a real FAIL and must be investigated, not skipped afterward.

Run the newly added **stage-relevant Unit and Integration tests** first,
then the agreed relevant regression scope. Document E2E changes and their
execution status separately. Measure slow tests before increasing timeouts.
Do not copy archived tests to define the new behavior.

## 9. Documentation: updated in the same iteration

Maintain one living source for each type of information:

| Document | Purpose |
|---|---|
| `AGENTS.md` | Stable development and refactoring contract, without stage status |
| `docs/architecture/readme.md` | Actual layers, ownership and implementation boundaries |
| `docs/architecture/lifecycle.md` | User-visible actions and state transitions |
| `docs/<domain>/<stage>/readme.md` | Real workflow, quick start, files, tools, Results, Evidence, errors and examples |
| `tests/readme.md` (if present) | Test levels, prerequisites, commands and limitations |
| Root `README.md` | Brief overview and links; not a duplicate manual |

Before a change, plan which of these needs updating. After implementation,
verify that the help examples, commands, stage documentation and tests agree.
Document only features actually implemented; label planned functionality
explicitly. Avoid new master documents or duplicate descriptions per patch.
Keep code documentation and developer-facing examples in clear English.

## 10. Logs, failures, and reporting

Keep these separate:

- **CLI invocation log:** invoked command, time, status and diagnostic pointer.
- **Native tool log:** real producer stdout/stderr, tool exit code and attempt.
- **Structured Result and Evidence:** actual technical state, artifact paths,
  accepted snapshots and record integrity.

A log is not a Result, and output files do not prove a PASS. Never rerun a
tool just to reconstruct its log. Do not create new files during read-only
operations. Preserve failed attempts and actionable diagnostics. Bound external
processes with appropriate timeouts; no hidden install/download/network work.

Every verification report states the **actual commands executed** and keeps
`PASS`, `FAIL`, `SKIPPED`, `TIMEOUT` and `NOT_RUN` separate. Do not equate an
unavailable tool with successful verification.

## 11. Baseline, incremental patch, and WSL handoff

For code changes using the user's ZIP/patch workflow:

1. Extract the supplied **current** baseline ZIP into the agent workspace;
   record which exact revision and files are being modified. Do not assume
   previous patches have been applied unless verified.
2. Work only in that copy. Never edit or clean the user's local WSL checkout
   or personal IP workspaces.
3. Add/execute the agreed stage-relevant tests, update docs/help, and inspect
   the actual diff. Avoid touching unrelated stages.
4. Build a single incremental ZIP containing `changes.patch`,
   `MANIFEST.json`, `verify.py`, `SHA256SUMS`, and `README.md`.
5. Apply the patch on a **second clean copy** of the identical baseline;
   verify before/after hashes, `git apply --check --whitespace=error`, relevant
   tests, reverse apply and re-application where applicable.
6. Supply complete WSL commands using the user's actual repository and
   download paths for extraction, checksum, verification, application, tests,
   `git add`, staged-diff review, commit, and rollback.
7. On any `before` hash mismatch or failed applicability check, **stop**.
   Never force, reset, overwrite user edits or claim both workspaces match.

A patch may include production code, relevant tests, docs and help, as agreed
for that iteration. Do not add unrelated tests or ship a separate repository
snapshot as a replacement for an incremental patch.

## 12. Definition of Done and hard prohibitions

A stage iteration is complete only when:

- The **approved plan** covers CLI, API, Executor, Task, Result, Evidence,
  help, Unit, Integration, E2E extension and documentation.
- Each changed layer has a **single clear responsibility** and the shortest
  sensible call path; unnecessary wrappers and dead code are removed safely.
- All supported actions and failures are covered by meaningful stage tests.
- No producer, validation, file acceptance or upstream stage runs implicitly.
- Public help, JSON, summary/show, error codes and documentation reflect the
  actual implementation.
- Real-tool checks have truthful outcomes; unexecuted E2E remain explicitly
  unverified.
- The incremental patch has been verified against its exact baseline,
  including SHA-256 and rollback.

**Never:** add wrapper-of-wrapper chains; create new legacy or duplicate
backends; fake tools or PASS results; weaken tests to hide a defect; bypass
pins; let read-only commands write; silently migrate files; run another
stage without a user request; introduce speculative SoC/HPC frameworks; or
clean personal workspaces.

**The objective is not fewer lines at any cost. It is a shorter, clearer,
fully testable execution path for each real user operation.**

Authored reference RTL follows [the project SystemVerilog design rules](docs/design/rtl/coding_style.md).

Keep verification properties out of authored functional RTL. Place OpenTitan-style
checkers and explicit bindings under `dv/rtl/formal/`; do not include them in
the functional filelist or simulation. A future FORMAL producer owns proof
execution and Evidence. Static structural parameter guards remain design checks.

Keep shared terminal rendering in `interfaces/cli/output.py`. Executors expose
real process observations without importing CLI, Rich or terminal policy.
