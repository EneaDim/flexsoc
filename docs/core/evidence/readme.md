# 🧾 Evidence — Run-local SHA-256 records

Evidence stores the file fingerprints that an individual stage explicitly
accepts or records. It does **not** know the stage's prerequisites, decide
technical PASS/FAIL, execute a producer, or create missing upstream results.
A run may contain Model evidence without Spec or RTL evidence.

## Location and record format

All records belong to the selected run:

```text
RUN/.flexsoc/
  settings.json
  evidence/
    config/
      evidence.json
      evidence.sha256
    spec/                        # only if Spec has recorded evidence
      evidence.json
      evidence.sha256
    design/model/                # only if Model has recorded evidence
      evidence.json
      evidence.sha256
```

Records are created **only by the owning stage**. The generic format is:

```json
{
  "state": "ACCEPTED",
  "inputs": {".flexsoc/settings.json": "<full SHA-256>"},
  "outputs": {}
}
```

`ACCEPTED` means authored inputs explicitly accepted after stage validation
or during the initial/forced scaffold setup for stages that own scaffolds.
`RECORDED` means the stage recorded actual inputs and outputs after production;
it does **not** mean technical PASS. All file paths are canonical paths relative to `RUN`; symbolic links in any
recorded path component are rejected. Each record must name at least one
file. Input and output inventories are disjoint, and an ACCEPTED record
contains inputs only. Duplicate JSON keys are invalid.
Each record has a `.sha256` seal for detecting accidental changes to the record
itself. It is not a cryptographic signature against someone able to rewrite
both the record and its seal.

## Owning-stage API

An owning Task uses `EvidenceStore(run)` to inspect records and explicitly
publish accepted or recorded inventories. The store owns hashing, canonical
paths, seals and persistence; it does not dispatch engineering Tasks.
`EvidenceAPI.execute(EvidenceRequest(...))` submits one EvidenceTask for
public inventory operations. There is no global stage registry.

- `publish("accept", stage, inputs)`: fingerprint accepted authored inputs.
- `publish("record", stage, inputs, outputs)`: fingerprint actual production.
- `inspect_one(stage)`: inspect existing records without writing.

All active stages share this contract; storage and record schemas are unchanged.

## Read-only CLI

```bash
export FLEXSOC_WS="$PWD/runs/dev"
fx evidence
fx evidence --summary
fx evidence --show
fx evidence --show --json
```

With no `--ws`, the command uses the absolute run path exported as `FLEXSOC_WS`.
`--summary` is the default. `--show` includes full recorded input/output hashes,
names of changed files and reasons for invalid records. JSON includes `reason`
when an invalid record has a diagnostic. Invalid records do not hide valid
neighboring records. `--json` emits a single ANSI-free JSON object.
These commands never accept files, generate records, create directories or
update file mtimes.

### Public Evidence state

The ordinary CLI summary presents **one** Evidence state per stage:

| Evidence | Meaning |
|---|---|
| `MISSING` | No usable record exists yet |
| `CLEAN` | The recorded snapshot is current and its seal is verified |
| `STALE` | Source files, outputs or known technical dependencies changed |
| `INVALID` | Record integrity is corrupt or could not be verified |

Technical stages independently expose **Result** (`PASS`, `FAIL`, `NOT_RUN`,
qualification decision, etc.). `CLEAN` never means technical PASS. The
existing JSON `state`, `freshness` and `integrity` fields are retained for
consumers needing diagnostics, and JSON also includes `evidence_state`.
This is a presentation rule, not a new on-disk Evidence format or additional
manifest. Generic Evidence inspection never executes another stage.

### Underlying record diagnostics

| Field | Meaning |
|---|---|
| State `MISSING` | No record exists; not an error |
| State `ACCEPTED` | Input fingerprints explicitly frozen |
| State `RECORDED` | Produced-file fingerprints recorded; not technical PASS |
| Freshness `CLEAN` | Files match their recorded SHA-256 |
| Freshness `STALE` | A recorded file changed or disappeared, or the current source inventory contains unrecorded files |
| Freshness `UNKNOWN` | The record cannot be compared reliably |
| Integrity `VERIFIED` | Record's SHA-256 seal matches |
| Integrity `CORRUPT` | Seal, schema or recorded path invalid |
| Integrity `MISSING` | No record or seal exists |

A missing Spec record does not block Model, and missing records are shown as
missing rather than treated as a failed workflow. Model Tests normally has a
`RECORDED` record after `--run`, because it records executed inputs and outputs.
`fx mtest --validate` updates only the input-only `dv/model/accepted` snapshot; it never replaces or retrospectively approves the execution record.
See the [stage and CLI status reference](../../stages/readme.md) for examples. No overall project PASS/FAIL
is inferred from this inventory. SHA-256 checking cannot replace semantic
validation by the stage owning the files.

## Source inventories and ownership

The owning stage determines the inputs and outputs used for acceptance or
production. Shared source discovery in `tasks/core/evidence/sources.py` also
checks for newly added files during inspection: the complete visible Spec
inventory for Spec, Trace and model-review reports, RTL core sources, recursive
model and test source sets (all visible authored formats), RTL scenarios, and the model dependencies used
by those scenarios. SoC model dependencies follow the existing
composition and imported-model inventory contract. Generated directories and
caches are excluded from model and scenario source discovery. A file already
recorded as an output is not an unrecorded source.

A missing recorded file changes freshness; an unsafe path or invalid inventory
prevents reliable verification. A matching record seal alone is not sufficient:
record structure, paths and digests must also be valid. Inspect does not run
other stages or infer a global dependency graph. Traceability and Qualification
interpret their own dependencies and gate policies.

See the [Evidence agent profile](../../../agents/core/evidence/profile.md) for
engineering context and the operational skill.

## Scope and limitations

The inventory includes Config, Spec, Design/Model, Design/RTL, DV/Model
and DV/RTL, plus discovered substage records such as `design/rtl/csr`.
Each stage owns `RUN/.flexsoc/evidence/<stage>/evidence.json` and its seal. The record format is unchanged.
No EDA tools, network requests or cross-stage producers are invoked.
