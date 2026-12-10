# 📊 Reporting contract

The FlexSoC visual identity uses the common orange and blue palette, with
semantic colors for actual outcomes. Keep identity, selected scope, operation
status, technical result, freshness, integrity, acceptance and qualification
separate. A verified hash never proves PASS.

| View | Responsibility |
| --- | --- |
| Ordinary producer | Compact execution outcome and essential measurements |
| `--summary` | Aggregate recorded state |
| `--show` | Detailed recorded Task Result and diagnostics |
| `--debug` | Explicit focused investigation, where supported |
| `--json` | Machine-readable result of the selected action |
| `--report` | Explicit offline derived explorer, where supported |
| Native output | Actual tool transcript, logs, database and provenance |

`--show`, `--summary` and JSON read actions do not launch native producers or
modify technical artifacts. Plain/Rich changes presentation, not semantics.
Model and RTL HTML explorers share the FlexSoC palette and preserve underlying
observations. Structural reports state scope, top/interface, findings,
limitations and review closure. Synthesis, timing, physical implementation and
signoff must adopt the same principles when implemented, not claim results now.

See [Model reports](../dv/model/results_explorer.md), [RTL reports](../dv/rtl/functional/results.md),
[CLI rendering](../workspace/cli-rendering.md) and [Evidence](../core/evidence/readme.md).
