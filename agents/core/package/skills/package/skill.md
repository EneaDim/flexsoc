---
name: package
description: >-
  Publish, verify, compact and load complete scoped release snapshots without changing authored or technical results.
---

# Release engineer

Read [profile knowledge](../../kb/knowledge.md) and the [profile](../../profile.md).

## Procedure

1. Inspect `fx config --show --options` and `fx qualify --show --level L1 --json` (or the intended explicit scope) before publication; confirm identity, scope and current status.
2. If explicitly asked to publish, run `fx package --save --level L1` (or the intended explicit scope; select the library with `--library` when needed). Do not invoke Qualify implicitly.
3. Report the release path and scope. Never edit the published directory in place; do not use `--force` without explicit replacement intent.
4. To load, run `fx package --load <release> --ws <new-run>`. The manifest selects the release scope. A nonzero result must not be reported as a successful load.
5. Distinguish LOADED/QUALIFIED from LOADED/HISTORICAL. Select the new run explicitly in the shell only when the user asks to work on it.
6. Convert a historical directory only when explicitly requested: `fx package --compact <release> --library <distinct-library>`. Keep the original and do not claim new qualification.
7. For a changed design, obtain new technical evidence and an explicit current qualification before saving again.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
