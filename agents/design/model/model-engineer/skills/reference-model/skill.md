---
name: reference-model
description: Author an independent, reproducible functional or numerical IP/SoC model in FlexSoC using Python, C or GNU Octave, with a clear functional contract and appropriate abstraction.
---

Read the [profile](../../profile.md), [knowledge](../../kb/knowledge.md) and
[Model guide](../../../../../../docs/reference/03_model_and_model_tests.md).

1. Inspect the active workspace with `fx model --show`; read available reviewed
   TDS and requirements. Missing Spec does not block authoring. State the
   assumed contract, ambiguity and abstraction level before implementation.
2. Select a language and existing source set. Run `fx model --setup --lang
   python`, `c` or `octave` only if a scaffold is requested/missing.
   Use GNU Octave for `.m` sources unless another backend is explicitly requested.
   Preserve user-authored files; never use force without authorization.
3. Author functional behavior, interfaces, state/reset and numerical semantics.
   Add helper modules, source files, datasets and version declarations under
   the authored model root as needed. Reuse actual imported models where
   appropriate; do not copy RTL or invent unprovided behavior.
4. Review representation, dependencies, boundaries and independent reference
   assumptions. Explain what this model does and does not model. Hand the
   functional contract to the model verification engineer.
5. On explicit acceptance request, run `fx model --validate` and inspect
   `fx model --show`. A clean fingerprint is not a functional PASS. Do not
   execute MTest, Trace or Qualification implicitly.

Use the [shared CLI skill](../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
