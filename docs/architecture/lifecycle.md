# 🏗️ FlexSoC — IP and SoC development and qualification lifecycle

FlexSoC standardizes contract-driven IP development, functional verification,
traceability, evidence collection, and qualified directory releases. This guide
covers the implemented L1/L2 IP and SoC integration workflows. See the
[qualification levels](../core/qualify/levels.md) for the distinction between
functional, RTL, post-synthesis, post-implementation and physical signoff.

## 1. Stage boundaries

| Stage | Owns | Does not do |
|---|---|---|
| Doctor | Installed-tool observations compared with pinned versions | Install or change tools |
| Config | Run identity, operational context, and accepted timing/verification bindings | Run design or simulation producers |
| SoC | Selected release import, HJSON composition, acceptance and RTL generation | Load/modify IP releases, execute downstream producers or qualify systems |
| Spec | Authored document inventory and its accepted fingerprints | Execute tests or prove requirement coverage |
| Model | Editable functional reference model | Run tests or perform RTL verification |
| Model Tests | Scenarios, testcase sources, native execution, and reports | Run Spec, Model setup, or Trace automatically |
| [FSM](../design/rtl/fsm/readme.md) | Authored TXT/CSV acceptance; generated RTL, DOT, DV patterns and optional native scenario | Implicit RTL/RTest acceptance, plotting or simulation |
| TB Structure | Graph-derived editable harness; native wrapper elaboration and accepted inputs | Implicit Graph/SDC generation or functional simulation |
| RTL Tests | Authored native coroutine scenarios, shared CONFIG/CONTROL runtime, real simulations and functional artifacts | Implicit TB setup or validation |
| Coverage | Native Verilator coverage merge and reports | Run RTL tests |
| FORMAL | CSR access, explicit property proofs, cover witnesses and formal Evidence | Functional simulation, CDC/RDC or L2 attestation |
| Trace | Links from specifications to actual model and RTL test outcomes | Create missing tests or assume PASS |
| Evidence | File fingerprints, record seals, integrity and freshness | Prove functional correctness |
| Qualify | L1/L2 IP gates and a sealed decision for the current snapshot | Run producers or copy releases |
| Package | Save/load a qualified release; explicit historical compaction | Requalify or rerun tests |

Each stage is invoked independently through CLI → API → LocalExecutor →
Task.run() → Result → renderer. Read-only views never run producers.

## 2. Workspace and selection

Each run contains `.flexsoc/settings.json`, `spec/`, `design/model/`, and
`dv/model/` when their owners have created files. Internal reports and records
live under `.flexsoc/`. Workspace context is explicit and shell-local; initialization and loading never change the shell:

```bash
fx doctor --show
export FLEXSOC_WS="$PWD/workspace/runs/demo"
fx config --init --name demo --version 1.0.0
fx config --validate
```

Subsequent commands inherit `FLEXSOC_WS`; change the exported value to switch runs. Use `--ws RUN` for a one-command override. Operational selections do not accept authored Config. Missing unrelated stages are reported as gaps; only a stage's actual prerequisites and explicit qualification policy can block its operation. See [CLI context](../workspace/cli-rendering.md).
Config init refuses an existing file unless explicitly passed `--force`/`-f`.

### SoC composition

An explicit `kind: soc` Config enables the initial [SoC lifecycle](../design/soc/readme.md):
Setup → Edit → Import → Validate → Run → Summary/Show. Import records selected
release inputs; Validate accepts their composition; Run produces the selected
TLGen or PULP-based RegIface/AXI4-Lite/AXI4 crossbar and integration top. None implicitly runs Filelist, Graph or DV
or proves system behavior. System qualification remains a later milestone.

## 3. Author, edit and accept

```bash
fx spec --setup
fx model --setup --lang python
fx mtest --setup --lang python

# Edit the authored documents, model, scenarios and testcase files as needed.
fx spec --validate
fx model --validate
fx mtest --validate
```

Generic setup initializes authoring scaffolds; complete the sources before running tests.
Setup preserves existing authored files; `--force` explicitly regenerates the
selected scaffold. Spec, Model and Model Tests setup never accept their authored inputs; explicit validation accepts the current inventory. Other stage setup contracts are described in their respective guides.

`--validate` means **accept the authored revision** and record its hashes. It
is not a functional PASS. Editing a file after acceptance makes its Evidence
`STALE` while the record may remain `VERIFIED` (its seal is intact).

## 4. Execute functional tests

```bash
fx mtest --run
fx mtest --summary
fx mtest --show
```

Model Tests reads the model from `design/model/` and scenarios/test sources
from `dv/model/`. It writes `dv/model/results/summary.json` and native output
only under the languages actually run (e.g. `results/python/`). The latest run
replaces the previous technical results. Python may also produce `junit.xml`.
Failed runners must retain diagnostic logs and report a failed execution.

The overall test status (`PASS`, `FAILED`, or `NOT_RUN`) is separate from
Evidence (`ACCEPTED` or `RECORDED`, `CLEAN` or `STALE`, `VERIFIED` or
`CORRUPT`). The Model Tests acceptance and execution records are kept
separately so that a new run does not erase accepted-input provenance.

## 5. Traceability and L1 qualification

```bash
fx trace --run
fx trace --show
fx qualify --level L1 --run
fx qualify --show
```

Trace observes the available CDS, TDS, requirements, testplan and current
Model Tests Evidence. Missing documents or executions are reported as gaps;
standalone observation does not require the entire flow. It writes `.flexsoc/trace/summary.json` and Trace Evidence. A
Testplan item assigned to L1 must map to executed passing cases; items
explicitly assigned to L2–L5 are deferred, not considered L1 PASS.

Qualify evaluates the current accepted inputs, recorded execution, Trace links
and the required L1 outcomes. Successful L1 writes:

```text
.flexsoc/qualification/L1/qualification.json
.flexsoc/qualification/L1/qualification.sha256
```

A qualification is valid only for the exact artifact snapshot in the report.
If any qualified source changes, `fx qualify --show` displays **STALE** and
explains the mismatch; the stored attestation is **not** modified by reading
it. A broken seal is reported as **INVALID**. Re-accept modified sources, rerun
tests and Trace, then explicitly rerun Qualify to attest the new revision.

A SHA-256 seal is an integrity check, not a personal cryptographic signature
or external certification. Qualification L1 does **not** claim RTL, CDC/RDC,
formal, synthesis or physical sign-off. These belong to later policies.

### Traceability after RTL Tests (L2)

```bash
# After the actual RTL executions for this interface:
fx trace --run --level L2 --itf reg_iface
fx trace --show --level L2 --itf reg_iface
# After all other L2 gates are complete:
fx qualify --run --level L2 --itf reg_iface
```

Trace L2 independently consumes authored allocations, available Model
observations and sealed RTL test outcomes,
including acceptance and actual check counts. It publishes
`.flexsoc/trace/L2/<interface>/summary.json` and Evidence at
`.flexsoc/evidence/trace_l2/<interface>/`, leaving L1 unchanged. Repeat it
explicitly after RTL re-execution. A report with gaps can be recorded but
cannot satisfy qualification. Qualification consumes the current report
rather than generating Trace or running tests. See [Trace](../core/trace/readme.md).

## 6. Save and load a release

```bash
fx package --save --library ./workspace/ip_library
fx package --load ./workspace/ip_library/demo/1.0.0 \
  --ws ./workspace/runs/demo_imported
fx config --summary
fx qualify --show
```

Package Save checks the current scoped qualification and publishes a compact
release at `LIBRARY/name/version/`. The logical inventory is in
`.flexsoc/manifest.json`; the qualified payload (including design and DV) is
stored in `.flexsoc/payload.zip`, with metadata and notices directly accessible.
Load verifies the release, restores all logical files and checks current
qualification in staging before publishing a new workspace. SoC Import
restores only the verified selected closure using the same `Release` component.
Schema-2 directories can be converted explicitly with `fx package --compact`
into a distinct library. No operation changes shell context, reruns producers,
requalifies a design or overwrites existing user data implicitly.

For a complete edit/requalification walkthrough, see
[Package](../core/package/readme.md).

## 7. Reading statuses and investigating failures

| Surface | What it tells you | What it does **not** establish |
|---|---|---|
| `fx mtest --show` | Actual testcase outcomes and logs | Formal design qualification |
| `fx evidence --summary` | Accepted/recorded file state, freshness and seal integrity | Whether testcase logic is correct |
| `fx trace --show` | Declared links and observed per-test coverage | Quality of unmapped/unexecuted tests |
| `fx qualify --summary` | Current scoped L1/L2 decision (`QUALIFIED`, `FAILED`, `STALE`, or `INVALID`) | A digital identity signature |
| `fx qualify --show` | Decision, individual gates, and diagnostics | Automatic requalification |

`--summary`, `--show`, `--json` and help are read-only. `--json` changes the
presentation format, not the Task action. An `MISSING` RTL Evidence entry is
normal during L1 work. For full status definitions see
[Stage Reference](../stages/readme.md) and [Evidence](../core/evidence/readme.md).

## 8. Scope and testing

Current L1 verification uses functional Unit, Integration, and E2E tests for
single-clock, multi-clock and Ethernet model examples. An unavailable GNU
Octave executable causes an explicit pytest skip, not a PASS claim. L2 consumes existing RTL verification evidence under the selected interface scope. Higher-level qualification policies remain outside the implemented contract.

An instrumented RTL execution owns its `coverage.dat` and execution Evidence.
Coverage has an explicit `--run` for native merge/annotation and read-only
`--validate`, `--summary`, `--show`. A changed execution or eligible database
set makes its report stale; no simulation is triggered by Coverage.

## FORMAL and scoped L2 technical gates

After explicit RTL/CSR generation and Filelist, run the independent [FORMAL stage](../dv/rtl/formal/readme.md). Its required CSR proof/cover results are technical evidence for the independent [L2 qualification policy](../core/qualify/readme.md). Authored IP results are optional and outside L2. Packaging is separate and consumes a current scoped attestation.

## ASIC execution

After current Filelist, SDC and explicit PDK acceptance, execute `syn`, `signoff` with
`post_syn`, `impl`, and `signoff` with `post_impl`. Each uses explicit setup,
validation, execution and read-only inspection. The native implementation
checkpoints are retained, and changed inputs invalidate their consumers.
See the [ASIC workflow](../e2e/ip/asic.md). L3/L4 qualification and package
policies are not yet enabled.

Native ASIC workspaces use `syn/<interface>/`, `impl/<interface>/`, and
`signoff/{post_syn,post_impl}/<interface>/`. The default Signoff sequence is
STA, Power Estimate, GLS, Power Analysis, Fusion, EQY. Independent analysis
failures do not suppress unrelated technical results.
