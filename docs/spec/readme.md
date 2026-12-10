# 📋 Spec — authored IP and SoC specifications

Spec owns the authored document inventory under `RUN/spec/`. It works without
accepted Config, Model, RTL or Trace. It does not interpret customer files,
certify engineering decisions, execute tests or prove requirement coverage.

## Engineering workflow

1. **Customer design specification (CDS)**: preserve the customer or product
   owner's original needs, use cases, operating conditions, targets and limits.
2. **Technical design specification (TDS)**: the architect translates the CDS
   into a feasible design contract. Describe functional decomposition,
   algorithms, numerical formats, interfaces, timing, exceptional behavior and
   trade-offs. Identify contradictions, assumptions and unresolved questions.
   Review technical decisions with the responsible engineer before downstream
   allocation. A document fingerprint is not engineering approval.
3. **Requirements**: derive stable, atomic, measurable obligations from the
   reviewed TDS. Do not silently resolve missing architecture decisions.
4. **Testplan**: allocate those obligations to independent verification
   objectives and named cases. Identify the expected results, conditions,
   coverage and acceptance criteria before implementation.

This is a recommended engineering sequence, not a mandatory command sequence.
Missing documents and links are reported as gaps. Qualification evaluates its
own explicit mandatory gates.

## Authored files

```text
spec/
├── cds.md                     # Optional customer Markdown
├── cds/                       # Alternative or additional original documents
│   ├── product.pdf
│   ├── targets.xlsx
│   └── diagrams/system.png
├── tds.md                     # Technical design contract
├── requirements.yaml          # Structured requirements
├── testplan.yaml              # Structured testpoints
└── attachments/               # Optional technical supporting documents
```

The CDS may be `cds.md`, a nonempty `cds/` tree, or both. Its format is not
prescribed. All visible regular files under `spec/`, recursively and without
an extension filter, are authored inputs; dot-prefixed entries are ignored.
Do not store scratch material or editor-generated temporary files in this
inventory. Symlinks and special files are not allowed in visible source paths.

A TDS can use optional `TDS-xxx` Markdown headings (three digits) to identify
concepts and a comma-separated `CDS refs:` line within each concept, e.g.:

```markdown
## TDS-003 — Numerical representation

CDS refs: cds/product.pdf#page=12, cds/targets.xlsx

The input representation and error tolerance shall meet the stated operating
conditions. Specify the actual format and its derivation here.
```

Use a path relative to `spec/` for a customer document (no absolute paths or
parent traversal). The optional `#` fragment is an author-supplied locator,
not a page, sheet or content assertion validated by FlexSoC. For a single
Markdown document, existing `CDS-xxx` heading references remain supported.
The customer need not use those headings: `cds.md` is also a valid path
reference. The parser does not read PDF, Excel or Word contents. The architect
must establish the meaning of the source and justify the technical decisions.

For both IP and SoC, keep the TDS focused on engineering behavior: reference
specialized CSR, composition or model sources rather than copy their definitions.
OpenTitan's IP theory-of-operation and top-level design documents are useful
examples, not mandatory schemas: [AES](https://opentitan.org/book/hw/ip/aes/doc/theory_of_operation.html),
[Earl Grey](https://opentitan.org/book/hw/top_earlgrey/doc/design/index.html),
[PULPissimo](https://github.com/pulp-platform/pulpissimo).

### Requirements and Testplan

The existing YAML schema is retained. A requirement has a unique `id`, a
`statement`, and `spec_refs` to TDS concept identifiers. A testpoint in `items`
has a unique `id`, `requirements`, and its `qualification_level` and applicable
`model_cases`, `tests`, or existing L2 `qualification_gates` allocations.
`description` can describe stimulus, oracle and acceptance criteria; `methods`
and other descriptive metadata do not prove execution. See
[Trace](../core/trace/readme.md) for the actual qualification allocation rules and
[OpenTitan Testplanner](https://opentitan.org/book/util/dvsim/doc/testplanner.html)
for testpoint methodology. The commented scaffold examples are not active
requirements or tests. Real authored examples live under `tests/fixtures/`.

## Quick start and lifecycle

```bash
export FLEXSOC_WS="$PWD/runs/dev"
fx spec --setup
# Supply customer documents; author and review the technical documents.
fx spec --validate
fx spec --summary
fx spec --show
fx spec --show --json
```

`--ws` is a one-command override; otherwise the shell-local `FLEXSOC_WS` is used.

| Action | Behavior | Writes |
| --- | --- | --- |
| `--setup` | Create missing canonical templates, preserve edits; skip `cds.md` if customer files already exist under `cds/` | Templates only |
| `--setup --force` | Replace existing canonical template files explicitly; do not delete customer directories or attachments | Canonical files only |
| `--validate` | Check structured authored documents and accept the available safe inventory | Evidence and seal only on valid, nonempty inventory |
| `--summary` | Actual inventory count, Evidence and diagnostic gaps | None |
| `--show` | Paths, requirement statements, testpoint allocations and diagnostics | None |

`--setup` and `--force` never accept Evidence. `--force` can replace an existing
`cds.md`; keep original customer files in `cds/` if they must not be overwritten.
An absent inventory returns `MISSING`, while a partial valid inventory can be
`VALIDATED` with gaps. Malformed YAML, duplicate YAML keys, duplicate structured
identifiers or invalid allocation shapes return `INVALID` on validation with
nonzero exit status and preserve the previous accepted record. Missing or
unresolved references are reported, not invented. Views are read-only and show
errors without requiring a successful validation.

The acceptance record and seal live under `.flexsoc/evidence/spec/`. Any new,
removed or changed document makes recorded Spec and dependent Trace stale;
Qualification must be reevaluated explicitly. The exact qualified inventory is
included in Package Save/Load. Technical executions that did not consume Spec
are not invalidated merely by a specification edit. `CLEAN` is an artifact
observation, not a technical approval or a passing test.

## Implementation and verification

The CLI calls `SpecAPI` through `LocalExecutor` and `SpecTask`. The shared
`tasks/spec/documents.py` parser is also used by Trace and Qualification;
`tasks/core/evidence/sources.py` defines the common file inventory. No binary
document parser, extra manifest or approval service is introduced.

```bash
python -m pytest -v tests/unit/spec/test_spec_cli.py tests/unit/spec/test_spec_flow.py
python -m pytest -v tests/e2e/ip/l1/test_l1_release_flow.py -k documentary_spec_roundtrip
```

See the [specification agent profiles](../../agents/readme.md#specification).
