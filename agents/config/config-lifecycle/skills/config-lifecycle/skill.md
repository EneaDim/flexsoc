---
name: config-lifecycle
description: Establish or change FlexSoC IP or SoC workspace context, inspect authored Config and operational options, and choose explicit lifecycle actions without overwriting user work or bypassing qualification gates.
---

# Config and lifecycle

Read [domain knowledge](../../kb/knowledge.md) and the
[Config guide](../../../../../docs/config/readme.md). Use actual public `fx` commands;
verify supported options with `fx -h`, `fx config -h` and `fx <stage> -h`.

## Establish the run

1. Determine the intended absolute workspace and project identity from the user
   or task context. Do not select an arbitrary existing run.
2. In the shell used for subsequent commands, export `FLEXSOC_WS`. For separate
   process calls without a persistent shell, supply that variable to each
   process environment. `--ws` overrides it for one call.
3. For an existing run, inspect Config before changing it. For a new run, use
   `--init` with its actual name and `--kind ip` or `--kind soc`. Never force
   initialization of existing authored settings without approval.

```bash
export FLEXSOC_WS="$PWD/workspace/runs/demo"
fx config --init --name demo --kind ip  # new run only
fx config --show
fx config --show --options
```

## Separate design intent from runtime selection

Edit authored settings only when the design requires a change, then run
`fx config --validate` when the user intends to accept that configuration.
Review diagnostics before continuing. Do not validate arbitrary edits to make
Evidence clean. Set only the operational keys the task needs:

```bash
fx config --itf reg_iface --level L1
fx config --show --options
fx config --itf tlul  # only interface changes
```

A stage option such as `fx lint --run --tool slang` remembers the explicit
valid selection for subsequent applicable commands. Inspect runtime options
if unexpected scope is reported. Use `--unset-option scope.option` to forget
one preference; reset all only when intended. Use `--all` for unfiltered result
views. For CI, export `FLEXSOC_ISOLATED=1` and provide explicit technical
selectors; use separate run directories for independent execution.

## Execute and report the requested lifecycle operation

- Read the owning stage documentation and inspect real prerequisites. Setup,
  edit, validate and produce are distinct actions; not every stage has each.
- If a specification, model or other unrelated optional record is absent,
  report the gap. Do not fabricate it or run an unrelated producer to hide it.
  If a required input is missing, report the actual blocker for that operation.
- Inspect `--summary` / `--show`, then `fx evidence --summary` when relevant.
  Report technical outcome, freshness, integrity, unresolved gaps and scope
  separately. A tool failure or timeout is not a pass.
- Qualification is explicit and policy-dependent. Do not bypass an open gate;
  a narrower valid scope must be intentionally requested and reported as such.
  Package Load does not change `FLEXSOC_WS`: export the intended restored run
  before inspecting it, and select its runtime scope explicitly.

## Completion

Report the actual run path, effective selection, action, result and relevant
artifact or Evidence paths. Distinguish work performed, missing optional work,
and failed mandatory prerequisites. Do not claim signoff based on scaffold,
command exit status alone, or integrity checks. Preserve user-authored files.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
