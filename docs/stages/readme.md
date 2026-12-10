# 📖 FlexSoC — Stage reference and reading CLI results

This reference describes shared Result semantics across all implemented stages.
The [domain index](../readme.md) links to the authoritative per-stage guides.
Every stage is independently invoked; no command implicitly executes an upstream producer.

## 1. First-use workflow

```bash
fx -h
fx doctor --show
export FLEXSOC_WS="$PWD/workspace/runs/demo"
fx config --init --name demo
fx config --validate
fx spec --setup
fx spec --summary
fx model --setup --lang python
fx model --summary
fx mtest --setup --lang python
fx mtest --summary
# Author the scaffold, then explicitly accept the completed sources.
fx spec --validate
fx model --validate
fx mtest --validate
fx mtest --run
fx mtest --show
fx evidence --summary
fx trace --run
fx qualify --level L1 --run
fx package --save
```

`config --init` creates its run. Subsequent commands use the exported
`FLEXSOC_WS` without repeating `--ws` or `--name`. Export a new absolute path
to switch workspaces; `--ws RUN` overrides it for one invocation. A run is not automatically validated.

`--setup` preserves existing authored files by default. `--setup --force`
(or `-f`) explicitly replaces only that stage's selected scaffold files.
For Config, `--init --force` replaces only `settings.json`; it does not
accept the new contents or delete other stage directories.

## 2. What each stage owns

| Command | Purpose | Owned files | Operations |
|---|---|---|---|
| `fx doctor` | Compare installed tool versions with pinned toolchain values | Reads `src/flexsoc/tasks/core/toolchain/toolchain.lock`; no run artifacts | `--summary`, `--show` |
| `fx config` | Store run identity and runtime preferences | `RUN/.flexsoc/settings.json`, `RUN/.flexsoc/cli_settings.json` | `--init`, `--select`, field updates, `--validate`, `--summary`, `--show` |
| `fx spec` | Scaffold, accept, and inspect authored IP/SoC specification documents | `RUN/spec/` (customer sources, TDS, requirements, testplan and attachments) | `--setup`, `--validate`, `--summary`, `--show` |
| `fx model` | Scaffold, accept, and inspect the functional reference model | `RUN/design/model/` | `--setup`, `--validate`, `--summary`, `--show` |
| `fx mtest` | Scaffold/accept functional test sources and execute native runners | `RUN/dv/model/`, `RUN/dv/model/results/` | `--setup`, `--validate`, `--run`, `--summary`, `--show` |
| `fx evidence` | Inspect recorded source/output SHA-256 fingerprints and their seals | Reads `RUN/.flexsoc/evidence/<stage>/` | `--summary`, `--show` |
| `fx trace` | Map CDS/TDS/requirements/testplan to observed Model and RTL cases | `.flexsoc/trace/summary.json` (L1), `.flexsoc/trace/L2/<itf>/summary.json` (L2); separate Evidence | `--run`, `--summary`, `--show`, `--level L1/L2`, `--itf` (L2 only) |
| `fx qualify` | Evaluate and attest scoped L1/L2 without packaging | `RUN/.flexsoc/qualification/<level>/` | `--run`, `--summary`, `--show` |
| `fx package` | Save compact qualified releases, restore new runs or convert historical releases | `hw/ips/<name>/<version>/`, imported run | `--save`, `--load PATH`, `--compact PATH --library LIB` |
| `fx flist` | Generate an ordered Slang source closure for one RTL interface | `RUN/design/rtl/interfaces/<itf>/flist/rtl.f`, `rtl.f.json`, `slang.log`; Evidence under `design/rtl/flist/<itf>` | `--run`, `--validate`, `--summary`, `--show` |
| `fx graph` | Elaborate a selected clean filelist into a structural AST and boundary index | `RUN/design/rtl/interfaces/<itf>/graph/`; Evidence under `design/rtl/graph/<itf>` | `--run`, `--validate`, `--summary`, `--show` |
| `fx formal` | CSR access and authored IP proofs; no L2 attestation | `RUN/dv/rtl/formal/`, Evidence under `dv/rtl/formal/` | `--setup`, `--validate`, `--run`, `--summary`, `--show` |
| `fx vendor` | Invoke the existing vendor dependency importer | Vendor-controlled destinations | Explicit `--fetch`; not part of the introductory flow |

`Spec` does not run Trace or validate coverage links. `Model` does not run
Model Tests. `Model Tests` requires usable technical model and test inputs, but
**not** an accepted Evidence record for either stage. None of these commands
proves RTL correctness or product qualification by itself.

## 3. How to interpret CLI output

There are **three independent layers of state**. Never read one as a substitute
for another.

### 3.1 Operation / technical status

| Value | Interpretation |
|---|---|
| `CREATED` | The requested setup initialized or inspected its owned scaffold files; inspect `changed` to see whether bytes were written |
| `RESOLVED` | Config resolved an existing run path |
| `UPDATED` | Config processed an explicit settings update |
| `VALIDATED` | An owning stage accepted the current authored inputs; this is **not** a tool-test PASS |
| `READ` | A read-only inspection completed (used by Config/Spec/Model views) |
| `PASS` | Model Tests native execution reported successful testcase outcomes |
| `FAILED` | Model Tests execution reported a failure; inspect testcase reasons and native logs |
| `NOT_RUN` | No execution report yet, or tests declared in scaffold but not yet run |
| `INVALID` | Model Tests could not read a valid existing technical report |

The `Status` field in `fx mtest --summary` reports the **latest technical
execution status**, rather than whether the inspection itself succeeded.
The `PASS`, `FAILED`, and `NOT_RUN` counts describe individual testcase
results. Before the first run, the Single and Multi DSP fixtures expose six and five Python
`NOT_RUN` cases respectively. Custom scenarios may not
provide statically discoverable case IDs; an unknown count must not be treated
as zero verified tests.

### 3.2 Evidence record state

| Record | Meaning |
|---|---|
| `ACCEPTED` | The owning stage accepted its authored file fingerprints according to its explicit stage contract |
| `RECORDED` | A producer recorded the files it used and generated; it says **nothing** about whether tests passed |
| `MISSING` | That stage has no recorded Evidence yet; missing unrelated stages are normal |
| `UNKNOWN` | The record cannot be interpreted reliably |

For example, after `fx mtest --run`, `dv/model` normally reads
`RECORDED / CLEAN / VERIFIED` because the run captured inputs **and outputs**.
It is not supposed to read `ACCEPTED` merely because the test suite passed.

**Current Model Tests contract:** `fx mtest --validate` accepts authored
inputs only into the independent `dv/model/accepted` Evidence record. `fx mtest --run` replaces the main
`dv/model` record with the latest execution, while retaining the accepted
source snapshot under `dv/model/accepted`. A subsequent `--validate`
updates the acceptance, but it does not rerun tests or update Trace. L1
Qualification requires **both** records clean and verified.

### 3.3 Evidence freshness and integrity

| Field | Value | Meaning |
|---|---|---|
| Freshness | `CLEAN` | All currently tracked files match recorded fingerprints |
| Freshness | `STALE` | At least one recorded input or output differs or is missing |
| Freshness | `UNKNOWN` | No reliable comparison is available |
| Integrity | `VERIFIED` | SHA-256 seal matches the Evidence record bytes |
| Integrity | `CORRUPT` | Record/seal/schema/path is invalid or unsafe |
| Integrity | `MISSING` | No matching Evidence record/seal exists |

`CLEAN / VERIFIED` verifies byte consistency, **not** semantic correctness,
technical success, approval, or qualification. The seal is not a signature
against malicious rewriting of both the record and its seal. A stage with
`MISSING` Evidence may still have valid authored source files.

## 4. `--summary`, `--show`, and `--json`

- `--summary` gives the compact state of the selected stage: status, counts,
  relevant source paths, and Evidence health.
- `--show` gives a more detailed **read-only view** of the same stage state:
  file locations, testcases/reasons, tool observations, or file hashes according
  to the command. It does not rerun or validate anything.
- `--json` selects a machine-readable view of the same results, with stable
  identifiers and no terminal colors. It is **not** a new Task action. JSON can
  preserve full pytest testcase identifiers even when the terminal shortens
  their display for readability.
- `-h` / `--help` explains each command and does not touch workspace files.

| Command | `--summary` | Additional `--show` details |
|---|---|---|
| Doctor | Counts for OK/MISMATCH/MISSING/UNKNOWN | Per-tool expected/found versions, resolved executable paths, lock location |
| Config | Selected run, effective name/version, Evidence health | Saved values, settings path, current and accepted SHA-256 |
| Spec | Document count, run, Evidence health | Four authored document paths and Evidence path |
| Model | Source count and actual source paths, Evidence health | Individual authored paths and Evidence path |
| Model Tests | Test/model paths, case counts, execution status, Evidence health | Per-case names/status/reasons and report path |
| CSR | Authored HJSON counts, generated artifacts and acceptance health | HJSON paths, per-producer Evidence and generated filenames |
| Evidence | Per-stage record state, freshness and integrity | Tracked input/output paths, stored hashes and per-file freshness |
| Trace | Linked Testplan count, observed coverage and freshness | CDS/TDS/requirements/Testplan/case links |
| Qualify | Current L1 decision, including STALE/INVALID | Individual gates, current snapshot state and diagnostic reasons |
| Package | One saved/loaded directory path | Transfer result; no summary/show action |

Testcase names are identifiers, not arbitrary byte dumps for a user-facing
table. Authored pytest parametrizations should use short, meaningful IDs for
binary and large test vectors. The CLI defensively escapes and abbreviates
unexpectedly long names **only in human-readable tables**; JSON and the
technical report retain the native complete identifiers.

### Qualification decision versus stored attestation

A stored `QUALIFIED` report can become **STALE** when an accepted model,
specification, test, result or other qualified file changes. The **current**
`fx qualify --summary` and `--show` views then report `STALE` and explain the
snapshot mismatch, without modifying the original sealed report. `INVALID`
indicates an attestation seal or validity problem; `FAILED` indicates an
actual failed gate evaluation. These are different from Model Tests `FAILED`
and Evidence `STALE`. A successful read-only view does not itself qualify or
repair anything; rerun required stages and `fx qualify --run` explicitly.

## 5. Where to look when something is wrong

- Doctor `MISMATCH`: use `fx doctor --show` to compare the locked version with
  the actual binary and its resolved path. Do not silently change the pins.
- Model Tests `FAILED`: inspect `fx mtest --show`, then
  `RUN/dv/model/results/<language>/stdout.log` and `stderr.log`.
  Python also produces `junit.xml` as a native pytest report.
- Evidence `STALE`: inspect `fx evidence --show`; make intentional edits first,
  then accept authored sources with the owning stage's `--validate`.
- Evidence `CORRUPT`: do not automatically rewrite or reaccept a corrupted
  record; investigate record and seal integrity.
- `MISSING` RTL/DV RTL Evidence in a Model-only workflow is expected.

## 6. Related documentation

- [Config](../config/readme.md)
- [Spec](../spec/readme.md)
- [Model and Model Tests](../design/model/readme.md)
- [Evidence](../core/evidence/readme.md)
- [Architecture](../architecture/readme.md)

## 7. Scoped L1/L2 qualification and directory releases

- [Traceability](../core/trace/readme.md) explains links and their observed states.
- [Qualification](../core/qualify/readme.md) defines L1/L2 gates and the sealed decision.
- [Package](../core/package/readme.md) describes directory Save/Load and the manifest.

Trace and Qualification are explicit producers; their `--summary` and
`--show` commands are read-only. Package saves or loads an existing
qualification without silently running its prerequisite stages.


## RTL Core (RTL-2)

`fx rtl --setup` creates the authored SystemVerilog core scaffold without accepting it.
`fx rtl --validate` accepts all visible authored files under `design/rtl/core/`, including new
submodules; it does **not** run syntax checks, lint or simulation. `--summary` and
`--show` read the saved Evidence without modifying timestamps. See
[RTL Core](../design/rtl/core/readme.md).


## RTL Interface Tops (RTL-3)

`fx rtl --top --itf reg_iface|tlul|axi_lite` generates one public top `<ip>.sv`
under `design/rtl/interfaces/<interface>/`, together with its CSR frontend.
It requires an elaborable core, CLEAN generated CSR RTL when banks exist, and
the external `slang` binary. Prior authored acceptance is not a generation gate. `fx rtl --show` lists each variant's recorded state,
freshness and integrity, without regenerating or compiling the top. New core
modules make every previously recorded variant STALE until individually
regenerated. See [RTL Interfaces](../design/rtl/interfaces/readme.md).

## Public Evidence and technical Results

The default `--summary` and `--show` tables use one **Evidence** state per
source or producer: `MISSING`, `CLEAN`, `STALE`, or `INVALID`. The underlying
accepted/recorded SHA records still contain state, freshness, and integrity
for diagnostics. The JSON view preserves these original fields and exposes
`evidence_state` as the concise public interpretation. A previous technical
`PASS` is not current if its Evidence is `STALE`.

Technical checks (Model Tests, SDC) display a separate **Result**. A clean
record of a failed check means the failure is reproducibly recorded, not that
the check passed. Qualification remains a separate attestation decision;
Package saves/loads a verified qualified directory rather than creating a
new generic Evidence stage.
