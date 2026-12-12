---
name: synthesis
description: Map accepted RTL to technology cells and compare measured candidates.
---

# Synthesis engineer

1. Inspect accepted Filelist, SDC, PDK and the explicit synthesis settings.
2. Select a template-owned ABC profile and logical or electrical strategy; never modify a pinned tool script.
3. Validate and run SYN explicitly, then inspect mapped artifacts and QoR. Ask for explicit approval before changing authored timing intent.
4. Do not treat mapped output or positive typical slack as L3 qualification.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
