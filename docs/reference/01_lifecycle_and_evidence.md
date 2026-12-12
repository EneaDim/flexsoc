<a name="01-lifecycle-and-evidence"></a>

# 🛡️ 01. Lifecycle and Evidence

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Foundations · Evidence and result semantics*

**🎯 At a glance.** Learn the vocabulary used by every technical chapter: acceptance, execution, freshness, integrity and qualification.

**🎓 Learning objectives.** Separate the technical outcome from the integrity and freshness of its recorded Evidence. Explain the effect of editing an accepted input.

An engineering decision is meaningful only if it can be associated with the
exact inputs, implementation, tool observations and verification scope that
produced it. FlexSoC records these relationships in independently owned
workspace records. The record is not a proof of the design itself: an intact
record can describe a failed test.

## 🧭 In this chapter

- [📘 1. Lifecycle semantics](#1-lifecycle-semantics)
- [📊 2. Independent dimensions of a result](#2-independent-dimensions-of-a-result)
- [📂 3. Record layout and format](#3-record-layout-and-format)
- [🛡️ 4. Evidence CLI](#4-evidence-cli)
- [🧪 5. Example: accept, edit and observe](#5-example-accept-edit-and-observe)
- [📊 6. Technical result, trace and qualification](#6-technical-result-trace-and-qualification)
- [🩺 7. Diagnose without rewriting history](#7-diagnose-without-rewriting-history)
- [🔗 Source contract](#source-contract)
- [📂 Shared record ownership](#shared-record-ownership)

---

<a name="1-lifecycle-semantics"></a>

## 📘 1. Lifecycle semantics

```mermaid
flowchart TD
    A[Setup or initialize owned files] --> B[Engineer edits authored inputs]
    B --> C[Validate owning stage]
    C --> D{Input contract valid}
    D -->|No| B
    D -->|Yes| E[Accepted fingerprints]
    E --> F[Explicit producer run when applicable]
    F --> G[Actual technical Result]
    F --> H[Recorded input and output fingerprints]
    G --> I[Read or qualify existing result]
    H --> I
    B -. changed revision .-> J[Prior result can be stale]
```

| Operation | Purpose | Effect |
|---|---|---|
| `--init` / `--setup` | Create the stage's owned scaffolds or configuration | Files may be written; default preserves authored edits |
| Edit | Implement and review authored intent | Changes fingerprints |
| `--validate` | Validate authored inputs and publish their current SHA-256 inventory, or renew verified production Evidence | A fresh scaffold may still require acceptance; validation never declares an unexecuted analysis PASS |
| `--run` | Execute the selected producer or decision | Native tools or internal algorithms; actual results recorded |
| `--summary` / `--show` | Observe current stage status and details | No producer dispatch or technical record rewrite |
| `--report` / `--view` | Generate a derived presentation where supported | Reads existing results; may write report files and open browser |

Not all stages expose all these actions. Config and Spec have no native run;
Model Tests uses real model sources without requiring their prior acceptance;
other producers require specific accepted inputs. Some setup actions generate
or accept owned collateral. The owning reference determines the exact contract.
There is no automatic upstream execution. Qualification evaluates existing
results and Package consumes an existing decision.

<a name="2-independent-dimensions-of-a-result"></a>

## 📊 2. Independent dimensions of a result

> [!IMPORTANT]
> A current, intact record can contain a failed technical result. Evidence answers provenance questions; the owning stage answers engineering questions.

| Dimension | Examples | Interpretation |
|---|---|---|
| Technical outcome | `PASS`, `FAILED`, `REVIEW`, `GENERATED`, `NOT_RUN` | Domain-specific outcome; `GENERATED` only establishes production |
| Record state | `ACCEPTED`, `RECORDED`, `MISSING`, `UNKNOWN` | Kind or availability of provenance |
| Freshness | `CLEAN`, `STALE`, `UNKNOWN` | Whether the current input/output inventory matches |
| Integrity | `VERIFIED`, `CORRUPT`, `MISSING` | Whether the record can be reliably read and its seal verified |

An accepted authored snapshot has no execution output inventory. A recorded
result describes the actual inputs and generated outputs, even if execution
failed. Freshness and integrity are independent: editing an input normally
makes a valid record stale without corrupting its seal.

| Example | Engineering decision |
|---|---|
| PASS / CLEAN / VERIFIED | Current, intact passing observation within its declared scope |
| FAIL / CLEAN / VERIFIED | Current, intact failing observation; inspect its technical diagnostics |
| PASS / STALE / VERIFIED | Historical passing observation, not current qualification evidence |
| Any result / CORRUPT | Do not rely on the record; diagnose or regenerate through the owning stage |
| NOT_RUN / MISSING | No recorded execution; not a failure or a pass |

<a name="3-record-layout-and-format"></a>

## 📂 3. Record layout and format

All stage records belong to the selected workspace. Their paths are scoped
by the owning stage; some stages distinguish authored acceptance from
execution, or interface, abstraction and workload.

```text
WORKSPACE/.fx/evidence/
  config/
    evidence.json
    evidence.sha256
  spec/
    evidence.json
    evidence.sha256
  design/model/
    evidence.json
    evidence.sha256
  dv/model/accepted/
    evidence.json
    evidence.sha256
  dv/model/
    evidence.json
    evidence.sha256
```

The generic record is an object containing `state`, `inputs` and `outputs`.
The following illustrative record uses a placeholder digest, not a real
accepted file hash:

```json
{
  "state": "ACCEPTED",
  "inputs": {".fx/settings.json": "<64 hexadecimal SHA-256 digits>"},
  "outputs": {}
}
```

Each inventory maps canonical workspace-relative paths to full SHA-256
fingerprints. Input and output inventories are disjoint, at least one file is
required, and ACCEPTED has only inputs. Duplicate JSON keys, malformed
hashes, unsafe paths and symlinked path components are rejected. The seal
protects the stored record from accidental modification; it is not a digital
identity signature and does not defend against an actor who can rewrite both
record and seal.

```mermaid
flowchart LR
    A[Owning Task input inventory] --> F[SHA-256 fingerprints]
    B[Owning Task output inventory] --> F
    F --> R[Evidence JSON]
    R --> H[Record SHA-256 seal]
    R --> V[Read-only inspection]
    H --> V
    C[Current files and source inventory] --> V
    V --> O[State, freshness, integrity and changes]
```

The owning Task determines which technical files are consumed or produced.
Shared source discovery also detects newly added authored files for known
inventories (Spec, Model, model/RTL tests, RTL core and their relevant
integration closure).

Generated result directories and caches are excluded
where the stage's source-discovery contract excludes them. A missing recorded
file changes freshness; an unsafe path or malformed record prevents reliable
verification. The generic store does not infer a global dependency graph.
Each consumer additionally checks its technical dependencies and prerequisites.

<a name="4-evidence-cli"></a>

## 🛡️ 4. Evidence CLI

For an authored input, the normal sequence is setup, edit (if necessary),
validate, then run. Setup preserves existing edits and existing clean
acceptance; it does not certify a newly created incomplete scaffold. A
successful validation writes Evidence even when the bytes are unchanged.

For Filelist and Graph, validation resolves changed structural inputs using
Slang and renews a current record without re-execution. For Lint, CDC, RDC
and Coverage, validation renews only a current, independently verified
production record; changed inputs require the explicit analysis action.

Never accept altered generated output by updating its hash. A failed
validation leaves previous valid acceptance or production records intact;
command transcripts may still be written.

`fx evidence` reads records only. It has no setup, validate or run action,
requires a selected workspace but does not require accepted Config, and does
not call any technical producer or native EDA tool. Missing neighboring
stages are expected during incremental development.

| Option | Effect |
|---|---|
| `--summary` (default) | Grouped inventory and non-clean records |
| `--show` | Full recorded input/output fingerprints, changed paths and diagnostic reasons |
| `--ws PATH` | Select one workspace for this invocation |
| `--json` | Structured observation including underlying record diagnostics |

The shared options and their persistence rules are described in
[Workspace and Config](../03_workspace.md#shared-cli-options).

```bash
fx evidence --summary
fx evidence --show
fx evidence --show --json --isolated
```

The inventory contains only stages discovered from existing `evidence.json`
or `evidence.sha256` files, including partially damaged records. An empty
inventory displays `No evidence records` (JSON: `"stages": []`). Unstarted
stages are not listed, and the total counts discovered records, not expected
qualification gates. Evidence has no qualification level selector.

The compact Evidence presentation distinguishes `CLEAN`, `STALE` and `INVALID`.
Inspect underlying `state`, `freshness`, `integrity`, change paths and
invalid-record reasons for diagnosis. A missing record or seal with its
counterpart still present is INVALID. If both are absent, inventory discovery
cannot distinguish a deleted record from an unstarted stage.

Explicit
stage-specific inspection still returns MISSING; the owning stage or
Qualification diagnoses required records. `--show` does not accept a new
file or repair a missing seal. One invalid record does not conceal other
valid records.

<a name="5-example-accept-edit-and-observe"></a>

## 🧪 5. Example: accept, edit and observe

Start in a new workspace and explicitly accept its Config:

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/evidence-example"
fx config --init --name demo --version 1.0.0
fx config --validate
fx evidence --show
```

Config publishes an input-only record. A later update changes the file, not
the accepted snapshot:

```bash
fx config --version 1.1.0
fx config --show
fx evidence --show
```

The earlier record remains sealed but stale. Explicit revalidation accepts the
new Config:

```bash
fx config --validate
fx evidence --summary
```

This only restores Config acceptance. Any dependent recorded production must
be reviewed independently; do not make a downstream result current by merely
replacing its hashes. Re-execute the necessary owning stages and rerun the
qualification decision for the new revision.

<a name="6-technical-result-trace-and-qualification"></a>

## 📊 6. Technical result, trace and qualification

Trace relates authored CDS/TDS/requirements/testplan allocations to existing
observations. Qualification evaluates the required gates for the chosen level,
interface and workload. A missing allocation or test is not filled by Evidence,
and an accepted document does not establish engineering approval. Package
verifies a scoped qualified inventory before transfer. See the [qualification
reference](12_trace_qualification_release_and_reporting.md#qualification).

Model Tests illustrates why separate acceptance and execution matter:
`fx mtest --validate` accepts authored test files under `dv/model/accepted`,
while `fx mtest --run` records the actual Model and test inputs and outputs
under `dv/model`. Revalidating edited tests cannot retrospectively approve a
previous simulation. Portable vectors are verified against the execution
record, not just against the authored acceptance record.

<a name="7-diagnose-without-rewriting-history"></a>

## 🩺 7. Diagnose without rewriting history

When a stage is stale, inspect changed paths and the owning Task's dependency
requirements first. If the record is corrupt, preserve the diagnostic and
regenerate through the stage's supported action after restoring valid inputs.

Never hand-edit Evidence JSON, qualification attestations or seals to suppress
an invalid state. The command transcript (`--log`) and native logs contain
operational diagnostics, but are not a replacement for recorded technical
artifacts. Missing optional results are normal; only explicit policy gates
turn those gaps into qualification blockers.

<a name="source-contract"></a>

## 🔗 Source contract

`EvidenceStore` in `src/flexsoc/tasks/core/evidence/store.py` owns canonical
paths, fingerprints, seals and publication. `sources.py` defines shared source
inventories. `evidence.py` and the public Evidence API/CLI expose inventory
observation. Engineering policy and report interpretation remain with their
owning stages.


<a name="shared-record-ownership"></a>

## 📂 Shared record ownership

| Stage | Owner | Guide |
| --- | --- | --- |
| PDK | `PDKTask` | [Portable technology selection](08_technology_and_synthesis.md#pdk) |
| Evidence | `EvidenceStore`, `EvidenceTask` | [Integrity, freshness, provenance](01_lifecycle_and_evidence.md) |
| Trace | `Trace`, `TraceTask` | [Recorded allocations and observations](12_trace_qualification_release_and_reporting.md#trace) |
| Qualification | `Qualification`, `L1Policy`, `L2Policy`, `QualifyTask` | [Scoped engineering attestation](12_trace_qualification_release_and_reporting.md#qualification) |
| Package | `Release`, `PackageTask` | [Save, Load, Compact](12_trace_qualification_release_and_reporting.md#package) |

---

## 🎓 Check your understanding

1. Can a failed result have CLEAN and VERIFIED Evidence?
2. What changes when an accepted input is edited, and what remains intact?

**➡️ Continue:** [Next reference chapter](02_specification.md).
