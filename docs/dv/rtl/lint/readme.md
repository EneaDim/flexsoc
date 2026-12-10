# 🔍 RTL Lint — independent analyzers and priority policy

RTL Lint uses **CLI → API → LocalExecutor → LintTask → LintResult → CLI rendering**.
It consumes an existing, CLEAN, interface-specific RTL filelist. It never runs
Filelist, Graph, CSR, or RTL implicitly; **lint does not write Graph artifacts**.

## Run

```bash
fx config --itf axi_lite
fx lint --run --tool slang                     # Slang -Weverything only
fx lint --run --tool verilator     # Verilator lint-only -Wall
fx lint --run --tool verible-syntax
fx lint --run --tool verible-lint  # ruleset=all
fx lint --run --tool all           # all four analyzers
fx lint --validate
fx lint --summary --tool all
fx lint --show --tool all --owner ip
fx lint --show --plain
fx lint --show --json
```

Each explicit `--run` records only its selected analyzers. Each tool owns its
summary and native outputs under `<run>/dv/rtl/lint/<itf>/<tool>/`, with shared
Evidence under `.flexsoc/evidence/dv/rtl/lint/<itf>/<tool>/`. Other recorded
tools retain independent freshness and integrity. Tools without records are
`NOT_RUN`. Historical interface-level summaries and seals remain readable.
`--validate` checks recorded tools (or an explicitly selected tool); L2 still
requires the complete policy-selected tool set.
`--summary` and `--show` do not run tools, repair evidence, or write files.
`--validate` checks saved tool evidence, hashes and source/filelist freshness.

`PASS` means the analysis ran, not that the design is warning-free. A failed
compiler, absent tool, missing evidence or corrupt record is not PASS.
Verible is source-file scoped, while Slang and Verilator elaborate the top.
Terminal progress is grouped by analyzer and interface. The completed/total
counter counts native process attempts; the final PASS/FAILED status comes
from the analyzer result, not from individual exit codes. Findings are counted
separately. For example, Verible lint may return exit 1 for rule violations
while the analysis is PASS. Per-file commands, native exit codes and diagnostics
remain in the invocation log, metrics and tool records. JSON output and
qualification policy are unchanged.
Verilator `-Wall` and Verible `--ruleset=all` enable broad warnings; some
version-specific/hidden diagnostics may remain unavailable.

## Editable warning priority catalog

The single tracked policy is
`src/flexsoc/tasks/design/rtl/lint/priority-map.json`.
For each tool, **P0/P1/P2/P3 contain one warning code per line**. Move a code
between these lists to change its review priority. Slang and Verible use
vendor-style lowercase identifiers; Verilator uses uppercase identifiers.
The loader rejects duplicate or malformed codes. Native severity is retained;
error/fatal is always P0 regardless of policy. Unknown diagnostic codes are
**never dropped**: they appear at fallback P2. Syntax errors from Verible
have no separate named style-rule catalog.

```bash
fx lint catalog --tool slang
fx lint catalog --tool verilator --priority P1
fx lint catalog --tool verible-lint --json
python3 -m flexsoc.tasks.design.rtl.lint.catalog
```

The last command is a **manual network-based catalog audit**, separate from
normal lint. It compares the tracked inventory with official documentation.
It does not prove coverage for every diagnostic in every vendor version.
`--update` adds missing documented rule names provisionally at P2 for review.
The checked-in catalog includes some historical rules; never present every
entry as currently emittable. Version-specific audit requires the tool versions
in the actual WSL toolchain.

## Diagnostics and ownership

Every diagnostic keeps analyzer, native code, native severity, priority, owner,
message, file, line and column. Only `ip` and `common` are displayed; external
and vendor sources are `common`. The detailed view renders one diagnostic and
its complete copyable path on separate lines, with FlexSoC orange/blue accents.
`--plain` removes ANSI markup. Results are observations, not automatic waivers
or signoff; cross-tool findings are never silently removed.

Python-specific structural warnings can be added in a later approved iteration
as normal diagnostics using analyzed Slang AST, without inventing a separate
lint backend now.

`LintBackend` owns native diagnostic production and normalization;
`LintRecords` owns recorded diagnostic inspection and view filters. LintTask
alone selects explicit production and publishes the per-tool Evidence.
`fx lint --show` remains the detailed view and never invokes the native tool.
