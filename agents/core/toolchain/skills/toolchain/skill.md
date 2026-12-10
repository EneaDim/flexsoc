---
name: toolchain
description: Inspect pinned native dependencies and perform explicitly authorized vendor imports.
---

# Toolchain inspection

Read the [profile](../../profile.md), [knowledge](../../kb/knowledge.md) and
[shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md).
Run `fx doctor --show --json` and distinguish missing, mismatched and unknown
versions. Report actual diagnostics; never replace tools with fake executables.
Inspect `fx vendor -h` and the selected vendor manifest before an explicitly
requested fetch. Do not modify locks or overwrite an existing import implicitly.
