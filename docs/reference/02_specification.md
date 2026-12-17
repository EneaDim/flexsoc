<a name="02-specification-from-product-intent-to-verification-obligations"></a>

# 📝 02. Specification: from product intent to verification obligations

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Design intent · L1 and beyond*

**🎯 At a glance.** Turn a product description into measurable requirements and explicit verification obligations.

**🎓 Learning objectives.** Write requirements with observable criteria, then allocate tests without treating planned tests as observed results.

A specification is an engineering contract, not a description of a finished
implementation. It defines what is required, the operating envelope, observable
behavior and the evidence needed to demonstrate conformance. The Spec stage
owns the authored documents. Trace and Qualification interpret the links and
actual verification results separately.

<a name="specification"></a>

## 🧭 In this chapter

- [🧠 1. Engineering method](#1-engineering-method)
- [📥 2. Inputs and document structure](#2-inputs-and-document-structure)
- [💻 3. CLI reference](#3-cli-reference)
- [🧪 4. Worked authoring example](#4-worked-authoring-example)
- [🩺 5. Review and troubleshooting](#5-review-and-troubleshooting)
- [🔗 Source contract and references](#source-contract-and-references)

---

<a name="1-engineering-method"></a>

## 🧠 1. Engineering method

```mermaid
flowchart LR
    C[Customer needs and constraints] --> T[Technical design decisions]
    T --> R[Atomic measurable requirements]
    R --> P[Verification allocation]
    P --> O[Observed test results]
    O --> Q[Scoped qualification]
    T --> I[Design implementation]
    I --> O
```

Preserve original customer data in the CDS. In the TDS translate those needs
into a feasible technical architecture: define the functional boundary,
interfaces, data representation, timing, reset and exceptional behavior,
resource limits and trade-offs. Distinguish assumptions from requirements.

Resolve conflicts with the responsible engineer rather than silently choosing
an implementation. Requirements should be independently measurable and have
stable identities. A testpoint allocates one or more requirements to a
verification objective and names the actual cases or supported policy gates.

For example, a GPIO input filter requirement should state whether a short
excursion is rejected and a persistent value accepted, under a defined
sampling condition. A count of clock cycles is not an absolute duration
unless the clock period is specified.

The design decision to use a sampled
stability counter belongs in the TDS. A model can check discrete sample
sequences; RTL tests can additionally check reset and timing. Neither can
establish analog metastability behavior merely by passing those sequences.

<a name="2-inputs-and-document-structure"></a>

## 📥 2. Inputs and document structure

The only mandatory workspace context is a resolved run directory. Spec does
not require accepted Config, a Model, RTL or native tools. If a valid project
name is available from the saved Config, setup uses it in the scaffolds;
otherwise it uses the workspace name. The source inventory is recursive and
includes all visible regular files under `spec/`, irrespective of extension.

Dot-prefixed entries are ignored; visible symlinks are rejected. Keep temporary
editor files and generated results outside this tree.

```text
WORKSPACE/spec/
  cds.md                   # Optional customer Markdown
  cds/                     # Original customer documents, if supplied
    product.pdf
    targets.xlsx
  tds.md                   # Technical design specification
  requirements.yaml        # Measurable obligations
  testplan.yaml            # Verification allocations
  attachments/             # Other authored technical data
```

**Reading order:** customer intent → technical contract → measurable requirements → allocated tests. The allocation describes an obligation, not a passing observation.

### Customer design specification (CDS)

Use `cds.md`, a nonempty `cds/` tree, or both. The customer need not use any
particular format. FlexSoC inventories the bytes; it does not interpret PDF,
spreadsheet or document contents. Optional Markdown heading identifiers such
as `CDS-001` can be referenced by TDS concepts, but the file path itself is
also valid. Original data must not be modified merely to fit a parser.

### Technical design specification (TDS)

Concept headings use two to four Markdown heading markers followed by
`TDS-` and exactly three digits. IDs must be unique. For a concept's declared
customer references, write a `CDS refs:` line with comma-separated references.
Each reference is a known CDS heading ID or a path relative to `spec/`
identifying a customer file. A `#` fragment is an author-supplied locator;
its presence does not prove that the page or sheet exists or supports the
technical decision.

```markdown
## TDS-001 — Saturating arithmetic

CDS refs: cds.md

The input and output are signed 16-bit integer codes. A sum outside the
representable interval is clamped to -32768 or 32767, respectively.
```

### Requirements

The YAML root contains a `requirements` list. Every entry must be a mapping
with a unique, nonempty string `id`. The parser consumes the following fields:

| Field | Type and contract |
|---|---|
| `id` | Required nonempty string; unique within the inventory |
| `statement` | String; missing or blank is reported as a gap |
| `spec_refs` | List of nonempty unique strings naming TDS IDs; absent/empty or unknown references are gaps |

Unknown descriptive metadata does not establish verification. Duplicate YAML
mapping keys are rejected, including nested mappings; the loader does not
silently retain only the last value.

```yaml
requirements:
  - id: SAT-001
    statement: Clamp a positive overflow to 32767.
    spec_refs: [TDS-001]
  - id: SAT-002
    statement: Clamp a negative overflow to -32768.
    spec_refs: [TDS-001]
```

### Testplan

The YAML root contains an `items` list. IDs must be unique. Link objectives to
actual case names, including the language prefix when the native Model report
uses one. Do not use the testplan as a list of claims that a test has passed.

| Field | Type and contract |
|---|---|
| `id` | Required nonempty string |
| `requirements` | List of requirement IDs; absent/empty or unknown IDs are gaps |
| `description` | String, optional; state stimulus, independent oracle and acceptance criteria |
| `qualification_level` | Optional `L1`, `L2`, `L3`, `L4`, `L5`; schema validity is not proof that the selected policy evaluates that allocation |
| `model_cases` | List of nonempty case strings; default empty |
| `tests` | List of nonempty RTL scenario strings; default empty |
| `qualification_gates` | Optional nonempty unique list of supported L2 gates; valid only with `qualification_level: L2` |

The supported explicit L2 gate names are `graph`, `sdc`, `lint`, `cdc`, `rdc`,
`formal`, `functional`, `coverage` and `dft`. DFT is an opt-in pre-scan
shift screening gate; the other gates remain mandatory. A generic stage label or the
Qualification command is not an allocation. Trace interprets existing gates
and actual test observations according to its own policy; accepting the YAML
alone cannot satisfy them.

```yaml
items:
  - id: SAT-TP-001
    description: Apply positive and negative overflow independently.
    requirements: [SAT-001, SAT-002]
    qualification_level: L1
    model_cases: [test_saturation]
  - id: SAT-TP-002
    description: Replay the saturation cases through the RTL interface.
    requirements: [SAT-001, SAT-002]
    qualification_level: L2
    tests: [saturation]
```

These snippets illustrate a contract; the named tests must actually be
implemented and executed before their allocation supports a release.

<a name="3-cli-reference"></a>

## 💻 3. CLI reference

| Option | Effect and constraints |
|---|---|
| `--setup` | Create missing canonical documents without accepting them |
| `--force`, `-f` | Only with setup; replace canonical scaffold files, not attachments |
| `--validate` | Parse current inventory; accept it if structurally valid |
| `--summary` (default) | Read compact inventory and Evidence status |
| `--show` | Read files, requirements, testpoints, gaps and parse errors |
| `--ws PATH` | Select one workspace |
| `--json` | Emit structured Result |

Use the [shared CLI options](../03_workspace.md#shared-cli-options) for output,
context isolation and transcript inspection. Spec has no `--run` or native
execution setting. It never invokes Trace or another engineering producer.

```mermaid
flowchart TD
    S[Setup requested] --> W[Render only owned missing templates]
    W --> A[Engineer authors files]
    A --> V[Validate current visible inventory]
    V --> D[Read Markdown identifiers and YAML]
    D --> X{Structural errors}
    X -->|Yes| I[INVALID, preserve accepted record]
    X -->|No| N{Files exist}
    N -->|No| M[MISSING]
    N -->|Yes| E[Publish accepted fingerprint inventory]
    D --> G[Report missing links and gaps]
    E --> R[Current Spec observation]
    G --> R
```

Setup creates `cds.md`, `tds.md`, `requirements.yaml`, `testplan.yaml` only
where missing. If real customer files exist under `cds/` and `cds.md` is absent,
setup does not add a competing default CDS. It never accepts a scaffold.
Validation rejects structural errors such as duplicate IDs, malformed YAML,
invalid field types or unsafe inventory.

Missing documents or missing links
can be reported as gaps while a nonempty structurally valid inventory is
accepted; acceptance is not approval of completeness. `--show` reports both
issues and structural errors without modifying files.

<a name="4-worked-authoring-example"></a>

## 🧪 4. Worked authoring example

Start in a new workspace from the activated environment. The following commands
create the project and its editable specification skeleton:

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/saturation-example"
fx config --init --name saturation --version 1.0.0
fx config --validate
fx spec --setup
```

Replace `cds.md` with the customer intent: a signed 16-bit saturating adder
must preserve in-range results and clamp overflow. Write the TDS and the two
YAML inventories using the examples above, adding the in-range obligation if
it is in the release scope. Store any original data under `spec/cds/` or
`spec/attachments/`. Review the technical assumptions before accepting the
files.

```bash
fx spec --validate
fx spec --show
fx evidence --show
```

The last command inspects the actual record under
`.fx/evidence/spec/evidence.json` and `evidence.sha256`. An accepted
snapshot contains all visible authored bytes, not just the YAML or headings.
It becomes stale when a recorded file changes, disappears or a new visible
source is added. Revalidate only after reviewing the change. To see the
verification allocation after executing the relevant tests, explicitly run
Trace for the intended supported scope; see [Trace](12_trace_qualification_release_and_reporting.md#trace).

<a name="5-review-and-troubleshooting"></a>

## 🩺 5. Review and troubleshooting

For a concrete project, inspect the GPIO [TDS](../../tests/fixtures/gpio/spec/tds.md),
[requirements](../../tests/fixtures/gpio/spec/requirements.yaml) and
[testplan](../../tests/fixtures/gpio/spec/testplan.yaml). Follow the input
filter allocation from its TDS concept to its Model and RTL scenario. Ask
which part of the design each case exercises and which operating conditions
remain outside the digital abstraction.

If validation fails, inspect the `errors` list before changing a reference.
If acceptance succeeds with gaps, resolve them before requesting qualification.
Do not remove a requirement simply because a test fails. A clean record proves
that the authored snapshot is unchanged, not that the design meets its intent.

<a name="source-contract-and-references"></a>

## 🔗 Source contract and references

`src/flexsoc/tasks/spec/spec.py` owns setup and acceptance;
`documents.py` in the same directory parses headings, unique YAML mappings and
allocations. `tasks/core/evidence/sources.py` defines the source inventory.
The public CLI and API do not execute verification during Spec validation.

For engineering examples, see the [OpenTitan AES theory of operation](https://opentitan.org/book/hw/ip/aes/doc/theory_of_operation.html)
and [OpenTitan testplanner](https://opentitan.org/book/util/dvsim/doc/testplanner.html).
These illustrate design and verification methodology, not an additional
mandatory FlexSoC schema.

---

## 🎓 Check your understanding

1. Which requirement can be measured by the saturating arithmetic example?
2. What evidence distinguishes a testplan entry from a verified requirement?

**➡️ Continue:** [Next reference chapter](03_model_and_model_tests.md).
