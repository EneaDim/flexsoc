---
name: abc-recipes
description: Design, review and qualify controlled ABC technology-mapping experiments.
---

# ABC recipe development

Read [ABC reference](../../kb/abc.md) and the existing template catalog.

1. Establish accepted RTL, parameters, SDC, PDK and a reproducible baseline.
2. Inspect the active ABC binary's help and native scripts; choose one mapping,
   logic optimization or sizing hypothesis. Do not modify vendor files.
3. Add a named independent `templates/syn/abc/*.abc.j2` recipe and register
   it in `SYNTHESIS_PROFILES`. Use the existing renderer's clock variables;
   avoid new options unless necessary. Preserve original recipe bytes.
4. Add exact command-order and target-rendering tests. Run domain unit tests.
5. Run real SYN then STA and Power Estimate with unchanged design constraints.
   Inspect native errors, mapped checks, complete area and per-corner setup.
6. Compare against the baseline. Verify equivalence/functional behavior and
   physical implementation before declaring an improved recipe qualified.
   Document failures and tool version incompatibilities. Never infer power
   savings from a mapping flag or cell count alone.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection and execution.
