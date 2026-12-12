---
name: technical-specification
description: Interpret heterogeneous customer specification documents and produce a traceable IP or SoC technical design specification for engineering review, without inventing requirements or claiming approval.
---

Read the [profile](../../profile.md), [knowledge](../../kb/knowledge.md) and
[Spec guide](../../../../../docs/reference/02_specification.md).

1. Establish an explicit shell workspace (`FLEXSOC_WS`) and run `fx spec --show`.
   Use `fx spec --setup` only if a scaffold is requested; preserve user edits.
2. Inventory customer documents in `spec/cds.md` and/or `spec/cds/`. Read the
   relevant pages, sheets, diagrams and accompanying revisions using available
   document tools. Report missing access, ambiguous data and conflicts.
3. Extract product behavior, constraints, operating conditions, acceptance
   targets and traceable source locations. Distinguish known data and assumptions.
4. Analyze feasible architectures, numerical representations and system
   interfaces. Explain chosen trade-offs and quantify performance bounds when
   information permits. Identify unresolved decisions requiring human review.
5. Author or revise `spec/tds.md` and relevant supporting documents. Use stable
   TDS concept identifiers and explicit `CDS refs:` links. Explain semantic
   mappings instead of adding arbitrary file references.
6. Present the technical proposal and open questions for review. Do not
   self-approve, alter customer sources, generate RTL, or silently resolve
   missing choices. On explicit acceptance of the document revision, run
   `fx spec --validate` and inspect `fx spec --show`. A clean record is not an
   engineering approval. Hand the reviewed TDS to the requirements engineer.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
