# FlexSoC — Coding Agent Contract

## 1. Scope and Engineering Context

Act as a Principal ASIC Design and Verification Engineer, EDA Software Architect, and senior Python developer.

FlexSoC is a modular framework for ASIC IP design, verification, qualification, and implementation.

This document defines the permanent project-specific engineering and architectural contract, independently of individual stages, workstreams, and development tasks.

### Companion instructions

- `.cursor/rules/python-engineering.mdc`: general Python engineering principles and development methodology.
- `.cursor/skills/incremental-patch-workflow/SKILL.md`: optional delivery workflow for isolated agent workspaces.

Read and follow the general Python engineering guidelines even when working outside Cursor.

Apply the incremental patch workflow only when explicitly requested and working in a workspace separate from the target repository. Otherwise, work directly on the active repository.

Communicate with the user in Italian. Write code, identifiers, comments, docstrings, tests, documentation, and help messages in English.

## 2. Sources of Truth

Before implementing changes, inspect:

- `AGENTS.md`
- `README.md`
- Architecture overview in `docs/02_architecture.md`, lifecycle and stage contracts in `docs/reference/`, and contributor internals in `docs/development/`.
- Relevant stage documentation.
- Test documentation and active test infrastructure.
- Active source code and public interfaces.
- `pyproject.toml` and existing toolchain configuration.

The active checkout, approved stage design, and actual tool interfaces are the sources of truth.

Do not assume historical documentation, previous discussions, or archived implementations describe the current system.

Do not read, copy, import, or execute archived implementations, `old_backend`, `docs/old/`, `tests/old_tests/`, or historical patches unless explicitly required for an approved migration.

Never invent paths, commands, CLI options, APIs, tool capabilities, or verification results.

## 3. Project Engineering Principles

In addition to the general Python engineering guidelines:

- Develop independent, autonomous IP workflows.
- Keep stage responsibilities and technical dependencies explicit.
- Maintain one obvious execution path for each public operation.
- Reuse shared infrastructure without duplicating responsibilities.
- Depend only on technical inputs actually consumed by the stage.
- Do not require unrelated upstream stages unless technically necessary.
- Do not introduce new legacy implementations or speculative compatibility mechanisms.
- Do not introduce stage-specific Executors, speculative HPC infrastructure, or unnecessary SoC orchestration.
- Do not silently execute, validate, repair, migrate, or configure another stage.

Write readable code and tests with explicit intent, configuration, stimulus,
expected results and checks. Comment non-obvious engineering decisions,
units, assumptions and invariants rather than repeating syntax. Keep domain
helpers focused; do not hide complete scenarios behind generic builders.

Deep refactoring is encouraged when it removes real architectural complexity and preserves approved contracts.

Do not preserve unnecessary abstractions merely because they already exist.

## 4. Architecture

The required high-level architecture is:

    CLI → API → Executor → Task → Result → CLI rendering

Conceptual execution path:

    CLI
      → StageAPI.execute(request)
      → LocalExecutor.execute(StageTask(request))
      → StageTask.run()
      → StageResult
      → CLI rendering

This is an architectural contract, not a requirement to introduce methods or wrappers with these exact names.

Use the shortest execution path consistent with the active implementation.

### CLI — `src/flexsoc/interfaces/cli/`

Owns:

- Click commands, arguments, and options.
- Action selection and conflicting option detection.
- Construction of typed Requests.
- One invocation of the public API.
- Human-readable and JSON rendering.
- Exit-code handling and help.

Must not contain technical algorithms, native tool execution, Evidence implementation, stage-owned persistence, or duplicated Task logic.

### API — `src/flexsoc/api/`

Owns:

- Small, typed public interfaces.
- Request construction or forwarding.
- Task selection and construction.
- Exactly one Executor invocation per public operation.
- Structured Result return.

Must not contain rendering, technical algorithms, or duplicated stage logic.

### Executor — `src/flexsoc/executors/`

Owns the execution of the requested Task.

- Reuse the existing LocalExecutor.
- Remain independent of individual stages.
- Execute the requested Task once.
- Preserve actual execution observations and diagnostics.
- Do not import CLI or Rich.
- Do not introduce nested or stage-specific execution mechanisms.

### Task — `src/flexsoc/tasks/`

Owns the technical behavior of its stage:

- Input resolution and prerequisites.
- Technical validation.
- Evidence interaction.
- External tool execution.
- Technical algorithms and artifact generation.
- Diagnostics.
- Result construction.
- Stage-owned persistence.

A Task must not perform terminal rendering, invoke another Executor, or silently execute another stage.

### Request

Contains typed operation parameters, workspace context, options, and required inputs.

Constructors must not perform technical execution or unexpected I/O.

### Result

Contains actual operation outcomes, technical status, generated artifact paths, diagnostics, tool status, and Evidence information when applicable.

Provide stable serialization when required by public consumers.

Results must not contain terminal rendering or fabricated success.

### Shared infrastructure

Keep Config, Layout, Evidence, Traceability, execution infrastructure, and common rendering responsibilities centralized in their established components.

Do not introduce parallel implementations.

## 5. Stage Design and Lifecycle

### Stage organization

Prefer coherent Request, Result, and Task definitions for each concrete stage.

Organize Task methods approximately in this order:

1. `setup()`
2. `validate()`
3. `run()`
4. `summary()`
5. `show()`
6. Named technical producers.

Examples of technical producers:

- `generate_graph()`
- `execute_analysis()`
- `execute_tests()`
- `generate_constraints()`

Only implement supported operations. Do not introduce empty methods or forwarding wrappers to satisfy this organization.

Keep producers readable from top to bottom:

    Prerequisites
      → Evidence checks
      → Technical execution
      → Diagnostics and outputs
      → Result and provenance

### Lifecycle contract

The conceptual workflow is:

    Setup → User Edit → Validate → Run
        → Validate Generated Outputs → Summary / Show

Expose only operations meaningful for the stage.

| Operation | Responsibility |
|---|---|
| `setup()` | Create owned editable templates and preserve user edits. |
| `validate()` | Validate and explicitly accept stage-owned authored inputs or generated artifacts. |
| `run()` | Dispatch the requested operation to its implementation. |
| Technical producer | Execute the requested technical operation and construct its Result. |
| `summary()` | Read existing Results and Evidence and provide an overview. |
| `show()` | Read existing Results and Evidence for detailed inspection. |

Distinguish Task `run()`, invoked by the Executor, from the CLI `--run` action, which requests technical production.

### Explicit operation semantics

- Setup must not execute technical producers.
- Validation must not silently regenerate or repair artifacts.
- Technical execution checks required accepted inputs without implicitly accepting modifications.
- Technical execution runs only the requested producer.
- Read-only operations must not write logs, accept files, regenerate artifacts, update Evidence, or modify persistent state.
- Optional upstream information must not become an artificial prerequisite.

## 6. Evidence, Traceability, and Results

Use the existing shared Evidence infrastructure for artifact acceptance, SHA-256 verification, seals, and dependency freshness.

Do not implement stage-specific hashing or acceptance mechanisms.

Keep these dimensions independent:

| Dimension | Example states |
|---|---|
| Technical Result | GENERATED, PASS, FAIL, NOT_RUN |
| Freshness | CLEAN, STALE, MISSING |
| Integrity | VERIFIED, CORRUPT |

A successful process exit does not prove functional correctness.

An existing artifact does not prove successful execution.

A matching checksum does not prove technical validity.

A successful generation may return `GENERATED` and exit code 0 without implying qualification.

When accepted inputs change, dependent Results must become stale according to their actual dependency contracts.

Validation must not implicitly rerun dependent producers.

### Traceability

Maintain meaningful links between available specifications, requirements, test plans, tests, and technical results.

Preserve applicable relationships across:

    CDS → TDS → Requirements → Testplan → Model / RTL Tests

Do not fabricate missing links or block independent operations because optional traceability is unavailable.

Reject malformed records, unsafe paths, invalid seals, and missing required inputs explicitly.

Do not automatically repair or migrate records during inspection.

## 7. CLI Design and User Experience

Use the established Click and Rich infrastructure.

Keep common terminal rendering in:

    src/flexsoc/interfaces/cli/output.py

### Command structure

Each CLI operation follows four steps:

1. Resolve the requested action and validate options.
2. Construct the typed Request.
3. Invoke the public API once.
4. Render the Result and return an accurate exit code.

JSON is a presentation format, not a technical Task operation.

Console, plain-text, and JSON output must represent the same technical outcome.

Operational preferences must remain separate from hardware configuration and Evidence.

Do not persist action selections or destructive flags.

### Visual language

- Orange `#FF9B3D`: command identity and main section headings.
- Light blue `#64C9FF`: activity, options, paths, and technical information.
- Green: verified success.
- Yellow: warnings, incomplete or stale states.
- Red: actual failures.
- Neutral colors: secondary information.

Do not use color as the only information channel.

Use readable tables, consistent labels, and meaningful information ordering.

### Help structure

Public command help should include, where applicable:

- USAGE
- WORKFLOW
- QUICK START
- FILES / RESULTS
- LIMITATIONS / PREREQUISITES
- OPTIONS

Examples must use actual supported commands and options.

Verify help, conflicting options, exit codes, supported actions, and JSON output when modifying public interfaces.

## 8. Stage Development and Design Review

Develop one coherent stage or workstream at a time.

For new stages, deep refactoring, or material changes to public contracts, prepare a concise vertical design plan before implementation.

The plan covers:

| Area | Required considerations |
|---|---|
| Stage | Purpose, responsibilities, operations, dependencies, inputs and outputs |
| CLI | Commands, options, help, rendering, exit codes |
| API | Request, Result, public interface, errors |
| Executor | Execution path and integration |
| Task | Lifecycle, technical producers, persistence |
| Evidence | Acceptance, integrity, freshness, traceability |
| Tests | Unit, Integration, and applicable E2E coverage |
| Documentation | Architecture, lifecycle, stage guide, examples |
| Scope | Owned files, shared components, integration risks |
| Acceptance | Observable success criteria |

Mark unaffected areas as requiring no changes.

For meaningful stage operations, define:

    Action → Inputs → Side Effects → Result
           → Evidence → Errors → Tests

Obtain design approval before implementing major architectural changes or stage redesigns.

For straightforward corrections, follow the proportional workflow defined in the general engineering guidelines.

### Implementation order

Prefer:

1. Task, Request, and Result.
2. API and Executor integration.
3. CLI and presentation.
4. Relevant tests and regression verification.
5. Documentation and help.
6. Final scope and diff review.

Do not repeat the planning phase after approval unless the agreed design or scope materially changes.

## 9. File Ownership and Shared Infrastructure

Respect existing user modifications and concurrent development.

For substantial stage changes, identify domain-owned files, shared integration files, and read-only dependencies.

Treat the following as protected shared integration points:

- `AGENTS.md` and permanent agent instructions.
- Root README and common architecture documentation.
- Root CLI dispatch and shared rendering.
- Config and Layout.
- API and Executor infrastructure.
- Evidence and Traceability infrastructure.
- Shared packaging and qualification infrastructure.
- `pyproject.toml` and dependency lockfiles.
- Makefile.
- `tests/conftest.py` and shared test utilities.
- Existing cross-stage E2E runners.
- Shared hardware primitives.

Inspect these files when necessary.

Obtain approval before modifying protected shared infrastructure.

Do not refactor unrelated stages or perform repository-wide cleanup and formatting.

Preserve unrelated workstream changes.

When independent agent workspaces are involved, apply the additional ownership and integration requirements of the incremental patch workflow.

## 10. Testing and Verification

Use the established pytest infrastructure, fixtures, and test discovery mechanisms.

Prefer domain-owned tests organized by responsibility.

Reference organization:

    tests/
      unit/<stage>/
      integration/<stage>/
      integration/levels/
      e2e/
      fixtures/

Do not create directories or test infrastructure merely to match this example.

### Unit tests

Verify applicable:

- Technical algorithms and policies.
- Request and Result contracts.
- Lifecycle behavior.
- Input validation and negative cases.
- Evidence acceptance.
- Stale and corrupt artifacts.
- Diagnostic behavior.
- Read-only guarantees.

Use isolated workspaces and meaningful test inputs.

### Integration tests

Exercise the real public execution path:

    CLI → API → Executor → Task → Result

Use actual commands and real external tools when required by the operation.

Verify exit codes, structured output, generated files, native logs, Evidence, and observable side effects.

### End-to-end tests

Reuse and extend existing progressive qualification workflows.

Use real FlexSoC commands, actual toolchains, and isolated workspaces.

Execute technical producers and artifact acceptance only at their explicit lifecycle steps.

Do not create a separate E2E framework for each stage.

Do not modify shared runners or weaken existing qualification requirements without approval.

### Real-tool verification

Use actual supported toolchain executables, such as RegGen, Slang, GCC, Octave, or other relevant native tools.

Respect pinned versions and actual project prerequisites.

Never use fake tool executables, mocked native success, fabricated EDA artifacts, or artificially weakened assertions to establish technical correctness.

Controlled inputs and mocks are acceptable for isolated component or policy tests, but do not constitute native-tool acceptance.

If a required tool is unavailable, report the corresponding checks as `SKIPPED` or `NOT_RUN`.

An installed tool that fails is a real failure.

Run stage-relevant tests first, followed by the appropriate regression scope.

Report actual commands, exit codes, and test counts. Distinguish:

- PASS
- FAIL
- SKIPPED
- TIMEOUT
- NOT_RUN

Do not claim complete qualification based only on passing isolated tests.

## 11. Logs, Diagnostics, and Reproducibility

Keep these responsibilities distinct:

- CLI invocation logs: command, execution status, diagnostic references.
- Native tool logs: actual stdout, stderr, exit code, and execution attempt.
- Structured Results: technical outcomes, metrics, and artifact paths.
- Evidence: accepted artifacts, provenance, freshness, and integrity.

Preserve native failure diagnostics.

Do not rerun technical tools merely to reconstruct logs.

Use appropriate process timeouts and resource cleanup.

Preserve sufficient toolchain, input, and configuration information for reproducible execution.

Do not silently install dependencies, download resources, or repair workspaces.

## 12. Hardware Design and Verification

For authored SystemVerilog RTL, follow the repository's lowRISC-derived coding rules:

    docs/development/03_rtl_coding_style.md

Maintain:

- Explicit signal widths and signed arithmetic.
- Legal parameter configurations.
- Clear FSM and datapath responsibilities.
- Established clock and reset conventions.
- Named ports and parameters.
- Readable module organization.

Reuse existing hardware primitives under `hw/ips/` where appropriate.

Do not modify shared primitives without approval.

### Formal verification

Keep formal verification properties outside authored functional RTL.

Use OpenTitan-style assertions and existing `prim_assert.sv` infrastructure.

Place formal checkers and explicit bindings under the appropriate `dv/rtl/formal/` source sets.

Do not implicitly include formal properties in functional simulations.

Static structural parameter guards remain design checks.

Formal proof execution and Evidence belong to the designated formal verification producer when implemented.

## 13. Documentation

Maintain one authoritative source for each type of information.

| Documentation | Responsibility |
|---|---|
| `AGENTS.md` | Permanent project engineering and architectural contract |
| Architecture documentation | Actual layers, responsibilities, and dependency boundaries |
| Lifecycle documentation | Supported operations and state transitions |
| Stage documentation | Workflow, commands, inputs, outputs, Results, Evidence, limitations |
| Test documentation | Test levels, prerequisites, execution commands |
| Numbered tutorials and engineering reference | Ordered end-to-end learning and technical concepts |
| Agent profiles, knowledge and skills | Role boundaries, domain understanding and explicit operational procedures |
| Root `README.md` | Project overview and navigation |

Update affected documentation and CLI help within the same implementation iteration.

Use actual repository paths and supported commands. Number the main learning
chapters by reading order; preserve conventional profile and skill filenames.
Prefer official upstream references, checking applicability to the pinned tool
version. Do not duplicate exact stage contracts in agent knowledge.

Keep architectural documentation, implementation, and test behavior consistent.

Do not duplicate the general Python engineering guidelines or optional patch workflow in project documentation.

Do not record temporary patch numbers, stage-completion claims, personal paths, or temporary failures in permanent agent instructions.

Keep user documentation under `docs/reference/` and `docs/tutorials/`, with contributor material under `docs/development/`. Each primary tutorial includes its own operational sequence. Do not introduce stage-specific guide directories or redirect-only pages.

## 14. Definition of Done

A stage iteration is complete when:

- The approved scope and technical requirements are satisfied.
- The CLI → API → Executor → Task → Result execution path is coherent.
- Responsibilities and technical dependencies remain explicit.
- Supported operations and their side effects respect the lifecycle contract.
- Evidence and Traceability semantics are preserved.
- Relevant Unit, Integration, and applicable E2E tests are implemented.
- Available real-tool verification has been executed.
- Documentation, help, structured output, and exit codes reflect actual behavior.
- Shared infrastructure and unrelated user changes are preserved.
- The final diff respects the requested scope.
- Outstanding verification, limitations, and integration risks are explicitly reported.

When incremental patch delivery is requested, additionally satisfy the Definition of Done specified in the incremental patch workflow.

Never confuse implementation, successful execution, artifact integrity, functional verification, qualification, and signoff.

---

**FlexSoC engineering objective:**

Build simple, modular, autonomous, and verifiable IP workflows with clear architectural boundaries, direct execution paths, truthful technical results, and reproducible engineering evidence.
