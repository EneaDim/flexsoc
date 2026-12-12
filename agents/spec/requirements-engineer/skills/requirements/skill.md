---
name: requirements
description: Derive stable atomic and verifiable hardware requirements from a reviewed FlexSoC technical specification and identify unresolved architecture or traceability gaps.
---

Read the [profile](../../profile.md), [knowledge](../../kb/knowledge.md) and
[Spec guide](../../../../../docs/reference/02_specification.md).

1. Check the workspace and available documents with `fx spec --show`. Obtain
   the reviewed TDS revision from the responsible engineer; a CLEAN fingerprint
   does not establish approval. If review is pending, label output draft.
2. Read TDS concepts and their customer references. Separate mandatory
   obligations from explanation and unresolved alternatives.
3. Derive atomic requirements with stable unique IDs, `spec_refs` and measurable
   statements. Preserve existing IDs when updating and document unresolved
   conditions instead of inventing technical decisions.
4. Review requirement completeness, duplication, units, tolerances, scope and
   trace references. Present the set and unresolved issues for review.
5. Update only `spec/requirements.yaml` and explicitly owned supporting notes.
   Do not modify CDS, TDS, models, RTL or test cases to conceal a gap.
6. When asked to accept the current revision, run `fx spec --validate`, then
   inspect `fx spec --show`. Report diagnostics. If traceability is requested,
   use `fx trace --run` at the intended level and inspect its actual outcomes;
   missing downstream results remain gaps. Hand off to verification architect.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
