---
name: rtl-design
description: Develop a readable functional RTL hierarchy and generate interface tops using FlexSoC and native Slang.
---

# RTL design

1. Inspect Config and available specifications/model. Identify the functional
   entry file/module, clocks/resets, register bindings and unresolved behavior.
2. Use `fx rtl --setup` for a missing scaffold only. Develop the authored
   hierarchy with lowRISC style and suitable primitives. Keep headers and
   initialization data in the authored source tree.
3. Use `fx rtl --validate` to accept the authored inventory. This is not a
   compilation or verification step.
4. Generate CSR RTL if the core actually consumes register banks. Run
   `fx rtl --top` with the selected interface. If the tool or dependencies
   are missing, report the diagnostic; do not generate placeholder tops.
5. Inspect `fx rtl --show`, verify parameter forwarding and actual port
   connections. Use Filelist and native checks in their owning stages; do
   not infer CDC, timing or simulation success from the generated wrapper.

Use `--force` only for intentional replacements. Generated variants do not
replace the functional core. Do not change the independent model or authored
specification to hide a design defect.

Use the [shared CLI skill](../../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
