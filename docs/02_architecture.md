<a name="02-engineering-architecture"></a>

# 🏗️ 02. Engineering architecture

[📚 Documentation](readme.md) · [📖 Engineering reference](reference/readme.md)

*Architecture · Engineering ownership*

**🎯 At a glance.** Understand the separation between engineering intent, execution, observation and qualification.

**🎓 Learning objectives.** Trace one CLI action through API, Executor and Task. Explain why a tool exit code is not an engineering decision.

FlexSoC separates authored engineering intent, native production, technical
observations and release decisions. A stage is an independently invoked
operation, not a node in an implicit build scheduler. This distinction makes
it possible to develop a numerical model without an RTL design, inspect a
failed physical implementation without rerunning it, or compare several
synthesis candidates without replacing the original workspace.

## 🧭 In this chapter

- [🏗️ 1. Software layers and ownership](#1-software-layers-and-ownership)
- [📘 2. Engineering stages and abstraction boundaries](#2-engineering-stages-and-abstraction-boundaries)
- [📘 3. Shared technical boundaries](#3-shared-technical-boundaries)
- [✍️ 4. Authoring and generation](#4-authoring-and-generation)
- [⚙️ 5. Execution and inspection](#5-execution-and-inspection)
- [📦 6. Reuse and integration](#6-reuse-and-integration)
- [🔗 Source contract and further reading](#source-contract-and-further-reading)

---

<a name="1-software-layers-and-ownership"></a>

## 🏗️ 1. Software layers and ownership

```mermaid
flowchart LR
    C[CLI and typed options] --> A[Public API and Request]
    A --> E[LocalExecutor]
    E --> T[Selected Task]
    T --> R[Domain readers and validators]
    T --> P[ProcessRunner]
    P --> N[Native tool]
    N --> P
    T --> S[Evidence store]
    T --> O[Typed Result]
    O --> H[Human or JSON rendering]
```

| Layer | Responsibility | Boundary |
|---|---|---|
| CLI | Select the action and context, construct request, render result and exit status | No native algorithm or stage-specific persistence |
| API | Stable typed request entry point | Delegates through Executor, not another CLI |
| Executor | One Task invocation and process context | No hidden dependency scheduling |
| Task | Stage-specific acceptance, production and result publication | No duplicated hashing or unrelated stage prerequisites |
| Domain components | Shared source discovery, technical readers, native backends | Do not invoke another Task's lifecycle |
| Evidence store | Canonical paths, file hashes, sealed records and observation | Does not decide engineering PASS |
| Renderer | Human, JSON and explicit derived HTML reports | Does not invent metrics or change technical outcomes |

A native process returns its own exit code and diagnostic output. The Task
interprets those observations in its own engineering context. A successful
process launch, a zero tool exit or an existing file is not necessarily a
successful verification result. For example, Model Tests also requires actual
case observations, and GLS checks a workload's functional observations and
waveform. The resulting technical status is independent of the integrity of
the stored record.

<a name="2-engineering-stages-and-abstraction-boundaries"></a>

## 📘 2. Engineering stages and abstraction boundaries

The following diagram is a recommended engineering dependency path, not an
automatic dispatch graph. Each arrow describes consumed intent or artifacts;
the exact prerequisites are specified in the owning reference.

```mermaid
flowchart TD
    C[Config and authored intent] --> S[Specification]
    S --> M[Reference Model]
    M --> MT[Model Tests]
    MT --> L1[Scoped L1 qualification]
    S --> R[CSR and RTL]
    C --> R
    R --> F[Filelist and Graph]
    F --> D[SDC and structural verification]
    F --> TB[Testbench and RTL Tests]
    MT -. portable vectors .-> TB
    TB --> V[Coverage and verification results]
    D --> L2[Scoped L2 qualification]
    V --> L2
    F --> FP[Formal verification]
    FP --> L2
    D --> SYN[Synthesis and PPA]
    PDK[Accepted technology views] --> SYN
    SYN --> SS[Post-SYN signoff]
    SS --> L3[Scoped L3 qualification]
    SYN --> IMP[Physical implementation]
    IMP --> PS[Post-IMPL signoff]
    PS --> L4[Scoped L4 qualification]
    L1 --> PK[Qualified package]
    L2 --> PK
    L3 --> PK
    L4 --> PK
```

| Abstraction | Engineering question | Evidence does not imply |
|---|---|---|
| Model (L1) | Does the numerical or functional reference satisfy its allocated requirements? | RTL implementation correctness |
| RTL (L2) | Does the selected IP interface satisfy the implemented RTL policy? | Mapped timing or physical closure |
| Mapped netlist (L3) | Does the selected synthesized interface and workload satisfy the post-SYN policy? | Independent L1/L2 attestation or physical closure |
| Physical netlist (L4) | Does the selected implementation and workload satisfy the post-IMPL policy? | Foundry signoff or silicon yield |
| Foundry/system-specific qualification | Technology and integration-specific acceptance | Not implemented merely by generating GDS or a SoC top |

L3 and L4 are independently scoped, not automatically cumulative qualification
claims. EQY is optional under the implemented ASIC policy when it has not been
run; an executed failing or invalid equivalence result cannot be ignored.
See [qualification policy](reference/12_trace_qualification_release_and_reporting.md#qualification) for precise gates.

<a name="3-shared-technical-boundaries"></a>

## 📘 3. Shared technical boundaries

Config owns project identity, clock/reset intent and selected bindings, while
RTL owns HDL and CSR metadata. Filelist records the ordered native source
closure; Graph records elaborated structure and the symbolic boundary. SDC,
CDC/RDC, TB, lint and formal consume the relevant observed structure rather
than inventing a second HDL parser. Model, RTL and SoC readers share the
actual source closure without copying authored code into test directories.

The functional verification runtime separates authored scenario intent from
bus drivers, monitors and scoreboard. The native Cocotb backend uses a
SystemVerilog connection harness and compiled DUT. A portable Model vector
can supply verified stimuli and expectations; it is not a second language for
clocking, CSR accesses or handshake checks. See [functional verification](reference/06_functional_verification.md#rtest).

Technology selection, logical synthesis and physical implementation remain
separate. PPA exploration isolates each profile in a trial workspace. Native
implementation checkpoints belong to a physical attempt. STA, GLS, Power
Estimate, Power Analysis, Fusion and EQY are independent analyses of an
explicit post-SYN or post-IMPL abstraction. Signoff is an aggregate inspection,
not a substitute for Qualification. See [ASIC signoff](reference/11_gate_verification_and_signoff.md#signoff).

<a name="4-authoring-and-generation"></a>

## ✍️ 4. Authoring and generation

The Jinja2 template engine renders source scaffolds and technical collateral.
Tasks own the target path, selected data, overwrite policy and Evidence.
Templates for Spec, Model, Model Tests and RTL scenarios initialize editable
sources; generated top, SDC, testbench, formal and native-flow collateral use
stage-specific contracts.

A template's presence does not establish a working
engineering flow. Repeated setup must not erase authored changes unless the
stage explicitly supports replacement and the user requests it.

Each workspace keeps authored and derived files separate. Technical input
paths and fingerprints are portable where the owning stage supports it;
operational logs can reference absolute native paths. The selected scope,
interface, workload and attempt matter when reading results.

<a name="5-execution-and-inspection"></a>

## ⚙️ 5. Execution and inspection

```mermaid
sequenceDiagram
    participant U as Engineer
    participant C as CLI
    participant T as Selected Task
    participant N as Native tool
    participant E as Evidence store
    U->>C: Explicit run action
    C->>T: Resolved request through API and Executor
    T->>E: Inspect required accepted inputs
    T->>N: Run native operation if required
    N-->>T: Native artifacts and raw exit
    T->>E: Publish observed input and output hashes
    T-->>C: Technical Result
    C-->>U: Status and artifact references
    U->>C: Show existing result
    C->>T: Read request
    T->>E: Inspect stored hashes
    T-->>U: Current observation without native run
```

ProcessRunner records invocation metrics and native process diagnostics under
the invocation's execution context. Command transcripts and metrics files
are operational records, not hardware acceptance Evidence. Native logs in the
stage's owning attempt remain authoritative for tool diagnostics. The CLI
exposes absolute paths for active native logs, command logs and metrics; an
artifact inventory can instead use workspace-relative paths for portability.

Derived HTML generation is an explicit action (`--report` or `--view` where
supported); it reads existing technical results. A view cannot establish an
unexecuted test or missing power annotation. See [reporting](development/04_reporting.md)
for presentation conventions, and [Lifecycle and Evidence](reference/01_lifecycle_and_evidence.md)
for how to decide whether a result is current.

<a name="6-reuse-and-integration"></a>

## 📦 6. Reuse and integration

Package Save consumes a scoped current qualification; it does not rerun or
requalify the design. Package Load checks the logical manifest and sealed
inventory before restoring a new workspace. SoC Import consumes qualified L2
IP releases through the same release verifier and materializes the selected
integration closure.

It does not interpret an L4 physical package as an L2 RTL
release. SoC composition explicitly generates a selected fabric and integration
top, followed by separate Filelist, Graph and verification operations.

```mermaid
flowchart LR
    Q[Qualified L2 IP] --> P[Release package]
    P --> I[SoC import]
    A[Authored composition and address map] --> I
    I --> F[Fabric and integration top]
    F --> V[Independent system verification]
    P --> R[Verified workspace restore]
```

The architecture therefore preserves the distinction between design reuse,
integration, simulation and qualification. A generated interconnect does not
establish firmware boot, protocol correctness or system-level signoff.

<a name="source-contract-and-further-reading"></a>

## 🔗 Source contract and further reading

The public boundary is `src/flexsoc/interfaces/cli/`, `src/flexsoc/api/`,
`src/flexsoc/executors/` and `src/flexsoc/tasks/`. The template engine is under
`src/flexsoc/templates/`. See [execution details](development/01_execution.md)
for contributor-level execution and [Workspace](03_workspace.md) for user
context and settings.

---

## 🎓 Check your understanding

1. Which component owns an engineering PASS decision?
2. Why can two workspaces use the same toolchain without sharing their Evidence?

**➡️ Continue:** [Next guide](03_workspace.md).
