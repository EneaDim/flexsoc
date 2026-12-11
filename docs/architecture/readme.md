# 🏗️ FlexSoC — Engineering architecture

FlexSoC provides independent engineering stages with shared execution, records
and reporting. This guide describes the architecture and ownership boundaries.

## 1. Architecture and ownership

`CLI → API → Executor → Task → Results`

| Layer | Owns | Must not do |
|---|---|---|
| CLI | Click options, action selection, help (`-h`), human/JSON rendering and exit codes | Execute technical algorithms, write Evidence or run hidden producers |
| API | Stable public Request entrypoint, delegation to Executor | Reimplement Task rules or skip Executor |
| Executor | Local execution of the selected Task; external process dispatch when explicitly requested | Start upstream stages or invent HPC/grid scheduling |
| Task | Stage-specific setup, authored-input validation, explicit production and Result publication | Duplicate shared Evidence algorithms or impose unrelated requirements |
| Results | Serializable technical outcomes and references to actual artifacts | Infer PASS from the existence of an SHA-256 |

**Evidence** is shared: run-local SHA-256 of explicitly accepted authored inputs and recorded producer inputs/outputs, sealed records, integrity and freshness; missing stages do not block independent work. The active L1/L2 stages use this contract. **Traceability** is shared: existing and missing links; missing optional links do not invalidate technically independent tasks.

### Stage-owned scaffold templates (L1/L2)

`src/flexsoc/templates/engine.py` is the existing Jinja2 entry point. Active
Task code calls `templates.render()` or `templates.write()`; the engine owns
loading and rendering, while Tasks own input data, target files and Evidence.
Templates are grouped by the stage that owns the scaffold:

- `spec/`: CDS, TDS, requirements and testplan scaffolds.
- `design/model/`: reference-model sources; `dv/model/tests/`: model tests and scenarios.
- `design/rtl/csr/`: CSR source and driver scaffolds.
- `design/rtl/fsm/`: authored transition TXT and state/output CSV scaffolds.
- `design/rtl/ip/core/` and `design/rtl/ip/top/`: RTL core, top and wrappers.
- `design/rtl/sdc/`: formatted SDC output.
- `design/soc/`: authored composition/interconnect HJSON and TL-UL/RegIface/AXI4-Lite/AXI4 RTL generation.
- `dv/rtl/functional/tests/`: authored native coroutine scenarios.
- `dv/rtl/functional/tb/cocotb/`: the sole functional testbench backend; an SV harness only connects the DUT to Cocotb.
- `dv/rtl/formal/`: authored checker configuration and generated CSR proof collateral.

Templates alone do not establish support for an engineering stage.

See [Execution and object ownership](execution.md) for the typed API,
invocation context, native process runner and shared stores.

## 2. Universal lifecycle

1. **Setup/init**: create only this Task's owned sources or configuration; preserve user edits on repeated setup.
2. **Edit**: user changes authored sources. A CLI edit command is optional; file edits are first-class.
3. **Validate**: semantic checks of authored sources, then accept valid SHA-256 through Evidence. Invalid edits must not replace a previously accepted fingerprint. Do not invoke upstream producers; native validation of the selected artifact (for example TB wrapper elaboration) is allowed.
4. **Run**: check technical inputs and accepted fingerprints when required; execute **only** the requested producer and record its actual result. Mark N/A when no producer exists.
5. **Show/summary/list/JSON**: read existing sources, Results, freshness and integrity without changing technical artifacts or launching producers. Invocation diagnostics are separate.

`Result` status (`PASS`, `FAIL`, `VALIDATED`, `NOT_RUN`...), freshness (`CLEAN`, `STALE`), and integrity (`VERIFIED`, `CORRUPT`, `MISSING`) are **independent dimensions**. A successful validate may make previously published downstream Results `STALE` without invalidating their historical integrity.

## 3. Technical independence

- Config configures workspace/run intent; it is not an EDA producer.
- Config owns run identity (`name`, optional `version` and project `kind`) and
  explicitly authored clock/reset and verification bindings in each
  `runs/<run_id>/.flexsoc/settings.json`. Missing `kind` means `ip`.
  The SoC kind does not alter historical IP package manifests.
  `fx config --init` creates its run using an explicit path or the shell-local
  `FLEXSOC_WS`. Export a new absolute path to switch workspaces; `--ws RUN`
  overrides it for one command. No global selection pointer is used. Config `--validate` alone accepts
  settings through Evidence. `--summary` and `--show` render the same read-only
  Task result.

- Spec creates missing templates under `RUN/spec/`, accepts the recursive authored inventory only on explicit validation, and works without Config validation, Model or RTL. Spec has no CLI `--run`; cross-stage linking belongs to Traceability.
- Model can operate without Spec; Python, C and MATLAB/Octave use distinct native backends. Declaring a language is not proof of execution.
- Model Tests needs a real Model but not Spec or Testplan; Python runs real pytest. Missing Spec linkage is a Traceability gap, not a technical failure.
- The optional [FSM Generator](../design/rtl/fsm/readme.md) accepts TXT/CSV and produces RTL, DOT and DV patterns. Optional explicit publication supplies RTL and a direct-pin Scenario; it never accepts RTL or runs DV.
- CSR/RTL/DV and later stages require only truly consumed technical prerequisites, never artificial upstream setup.
- Vendor import is a separate **explicit** operation; `fx vendor --fetch NAME` invokes the repository's pinned importer and does not silently advance a revision.
- SoC owns selected historical release import and authored composition acceptance.
  It uses the shared `Release` verifier without Package Load and materializes
  the selected source closure, Graph/AST and integration collateral from either
  storage format. TL-UL uses native TLGen; RegIface, AXI4-Lite and AXI4 use
  topology-driven generators around pinned PULP primitives. All generate the
  integration top; system qualification is not yet implemented. Filelist,
  structural analysis, TB, RTest, Coverage and authored Formal use the same
  stage contracts for IP and SoC, with profile-specific technical limits.
  See [SoC](../design/soc/readme.md).
- Package owns storage transfer, not qualification or integration. The logical
  manifest and its sealed qualification inventory remain independent of physical
  storage. `Release` validates regular directory releases and compact ZIP
  releases, restoring all files for Load or a selected subset for SoC Import.
  No Evidence consumer needs to understand compressed storage. Compact is an
  explicit, non-destructive representation conversion, never a hidden migration.
- A stage inventory or standalone status view is a read-only view, **not** automatic execution of all stages.

## 4. Qualification and engineering abstraction

The shared Core records connect independently executed stages to an explicit
qualification policy. See [Core](../core/readme.md) and the
[qualification levels](../core/qualify/levels.md) for the L1–L5 boundaries.
L1 and L2 IP gates are implemented; L3–L5 and system-specific qualification
must not be inferred from lower-level results or from available tool binaries.

## 5. Development and verification

The [contributor contract](../../AGENTS.md) owns implementation and delivery
rules. The [testing contract](testing.md) describes the vertical public-stage
regressions and real native execution requirements. Domain guides describe
actual supported operations and the [reporting contract](reporting.md) defines
how results and limitations are exposed.

## 6. Specification and traceability ownership

CDS, TDS, requirements and testplan are authored independently. Spec validates
structure and links without executing tests. Trace correlates declared allocations
with recorded model and RTL observations, including missing or incomplete work.
Qualification alone awards a current scoped attestation. See the [Spec guide](../spec/readme.md),
[Trace](../core/trace/readme.md) and [lifecycle](lifecycle.md).

## 7. RTL functional stage ownership

`tasks/dv/rtl/functional/tb.py` owns testbench structure; `tests.py` owns
the RTL Tests lifecycle; `scenario.py` and `runtime.py` provide the scenario
contract, shared Cocotb runtime, monitors and scoreboard; `simulator.py` owns
native execution; `coverage.py` consumes native Verilator coverage. Each has its own Request, Result, Task, public API and CLI
with the existing LocalExecutor boundary. `fx tb` has no simulation operation. The per-interface TB has exactly three authored sources; protocol drivers and scoreboard are never copied into workspaces.
Graph publishes the Slang AST and symbolic CST boundary from one native
elaboration. RTL Top shares the CST boundary extractor; SDC and TB share
clock/reset reconciliation with Config intent. TB setup consumes a current
Graph, while validation elaborates the wrapper against the current Filelist.
Waveform boundary views reuse Graph. See [TB Structure](../dv/rtl/functional/tb.md) and [RTL Tests](../dv/rtl/functional/readme.md).

Coverage consumes successful instrumented RTL execution Evidence, merges native
Verilator databases and seals its report under `dv/rtl/coverage/<itf>`. It does
not launch RTL Tests or an Executor from within the Task. All three tutorial
profiles use the same functional runtime.

The TB composition root consumes the validated Config `verification_interfaces`
metadata and actual RTL boundary. Native scenario sequences use logical bindings;
exported vectors and control trace are execution artifacts, not a second DSL.

## ASIC technical producers

[PDK](../core/pdk/readme.md) owns technology selection and relocatable view
provenance; L1/L2 remain independent. [Synthesis](../syn/readme.md), [Implementation](../impl/readme.md)
and [Signoff](../signoff/readme.md) use the existing CLI/API/Executor/Task and
Evidence contract. Signoff shares its engines across mapped and implemented
netlists. Native reports and external input fingerprints are recorded separately
from qualification.
