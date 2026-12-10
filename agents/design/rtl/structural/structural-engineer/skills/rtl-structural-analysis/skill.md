---
name: rtl-structural-analysis
description: Resolve and inspect RTL source closure, elaboration, lint and timing constraints.
---

# RTL Structural Analysis Engineer

1. Select the IP or SoC workspace and interface with Config. Inspect the actual selected top.
2. Run Filelist explicitly; inspect source closure and dependency hashes. Run Graph and Lint independently from a clean Filelist.
3. Generate SDC from clean Graph and authored timing intent. Review unresolved ports and edit constraints before explicit acceptance.
4. Inspect saved Results and Evidence; report missing tools, stale inputs, unresolved structure and memory limits. Never imply STA signoff.

Use the [shared CLI skill](../../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
