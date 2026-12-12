---
name: evidence
description: Inspect FlexSoC artifact records, identify missing, stale or invalid evidence, and report actual technical results separately from file integrity without hidden regeneration or acceptance.
---

# Inspect Evidence

Read [profile knowledge](../../kb/knowledge.md) and the
[Evidence guide](../../../../../docs/reference/01_lifecycle_and_evidence.md). Establish the intended
workspace with the config-lifecycle profile when it is not already known.

## Inspect the saved state

```bash
fx evidence -h
fx evidence --summary
fx evidence --show --json
```

Use the selected workspace (explicit `--ws`, current workspace, or fallback
`FLEXSOC_WS`); do not change another agent's context.
Summary shows non-clean records; show includes hashes, changed files and
invalid-record reasons. The read-only inventory lists discovered records and
seals only, including invalid orphaned halves. An unstarted stage is not listed.
Check explicitly required records via the owning stage or Qualification.
A successful inspection exit code is not an aggregate PASS.

## Interpret the observations

1. Identify the record and stage relevant to the requested engineering claim.
2. Report state, freshness and integrity; inspect `changes` and `reason` when
   present. A null current digest can mean a missing or newly unrecorded file;
   compare its name against the recorded inventories to distinguish them.
3. Read the owning stage's existing result with its public summary/show
   command if the user needs a technical conclusion. Do not execute it just
   to inspect Evidence. Distinguish a failed check from an invalid record.
4. If work is missing or stale, identify the actual required stage operation
   and explain why it is relevant. Missing optional work remains a gap.
   Do not edit records/seals, validate user changes implicitly, or run unrelated
   stages. Report unsafe paths and invalid records before further use.

## Completion

Report the run path, stage, observed technical outcome (or NOT_RUN/unknown),
Evidence status and relevant artifact paths. State any missing checks or scope
limitations. Qualification and release publication require their own explicit
operations; clean Evidence alone does not authorize either.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
