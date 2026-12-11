# 🗂️ Core engineering records

Core services connect the engineering contract to actual observed results and
reusable releases. They are shared by the independent design and verification
stages, not an orchestration layer. Each public action follows CLI → API →
Executor → Task → Result. Domain readers never invoke another producer.

```mermaid
flowchart TD
    A[Authored requirements and design intent] --> V[Explicit validation]
    V --> E[Evidence]
    V --> P[Explicit native producer]
    P --> E
    A --> T[Trace]
    E --> T
    E --> Q[Qualification policy]
    T --> Q
    Q --> S[Sealed attestation]
    S --> R[Package Save]
    R --> L[Package Load or selected SoC import]
```

This is a dependency graph, not an automatic execution sequence. A stage may
be used independently when its own technical prerequisites exist. The policy
at a qualification boundary can require additional stages that a standalone
operation does not need.

<a name="record-ownership"></a>

## 🗂️ Record ownership

| Stage | Owner | Guide |
| --- | --- | --- |
| PDK | `PDKTask` | [Portable technology selection](pdk/readme.md) |
| Evidence | `EvidenceStore`, `EvidenceTask` | [Integrity, freshness, provenance](evidence/readme.md) |
| Trace | `Trace`, `TraceTask` | [Recorded allocations and observations](trace/readme.md) |
| Qualification | `Qualification`, `L1Policy`, `L2Policy`, `QualifyTask` | [Scoped engineering attestation](qualify/readme.md) |
| Package | `Release`, `PackageTask` | [Save, Load, Compact](package/readme.md) |

<a name="evidence-what-was-accepted-and-executed"></a>

## 🧾 Evidence: what was accepted and executed?

Validation accepts the exact authored inventory; explicit producers record
consumed inputs and outputs. The shared store fingerprints files using SHA-256
and seals records under `.flexsoc/evidence/`. It detects missing records,
modified inputs, damaged outputs and invalid seals. A seal provides integrity,
not functional correctness or an external signature. A technically failed run
can still have intact, current evidence.

| Dimension | Question |
| --- | --- |
| Technical result | Did the actual engineering operation pass, fail or remain unexecuted? |
| Freshness | Does the record still correspond to the current inputs? |
| Integrity | Are the recorded files and seal intact? |
| Qualification | Do all mandatory gates for this exact scope pass? |

Changing a consumed input may make downstream results STALE even if the old
output remains intact. Reading a result does not repair it, accept edits, or
start a new native execution.

<a name="trace-what-does-the-verification-demonstrate"></a>

## 🔗 Trace: what does the verification demonstrate?

The authored specification and testplan identify required behavior and level
allocations. Trace correlates those allocations with available observed test
cases, including real execution outcomes and checks. It reports missing,
failed, stale and incomplete links rather than assuming coverage from a test
name. L1 model observations and L2 interface-specific RTL observations are
independent records. Trace is not a test runner or a qualification decision.

<a name="qualification-which-engineering-claim-is-supported"></a>

## 🛡️ Qualification: which engineering claim is supported?

A policy evaluates all mandatory gates for the requested level and interface
scope and publishes a sealed decision for the corresponding artifact inventory.
Only an explicit qualification operation can create a new attestation. The
[qualification levels](qualify/levels.md) distinguish functional, RTL,
post-synthesis, post-implementation and physical claims. Current IP policies
implement L1/L2. Read-only inspection distinguishes a current qualified
snapshot from a stale or invalid one. A PASS at a lower abstraction cannot
establish a higher-level signoff.

<a name="package-how-can-a-verified-snapshot-be-reused"></a>

## 📦 Package: how can a verified snapshot be reused?

Package Save verifies the current attestation and its logical file inventory,
then publishes a compact release. Package Load checks the manifest, archive
and every restored digest before publishing a new workspace. SoC import uses
only the selected verified integration closure. External dependencies remain
fingerprinted; a package is not an EDA installation. Historical integrity and
current policy eligibility are different: no Load, Compact or inspection
silently awards a new qualification. New native results after Load may change
the working copy's attested inventory without modifying the source release.

<a name="inspect-the-records"></a>

## 🔍 Inspect the records

From an existing workspace with the relevant inputs/results:

```bash
fx evidence --summary
fx trace --show --level L1
fx qualify --show --level L1 --itf all
fx qualify --show --level L2 --itf all
```

These views do not execute producers. Use `--json` for machine-readable
results, and consult the domain guides for precise status and exit-code
semantics. Run or validate the affected stages explicitly before a new
qualification and Save. See the [lifecycle](../architecture/lifecycle.md) for
stage boundaries and the [reporting contract](../architecture/reporting.md).
