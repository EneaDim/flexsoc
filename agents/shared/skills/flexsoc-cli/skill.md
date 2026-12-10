---
name: flexsoc-cli
description: Use the real FlexSoC CLI safely and inspect recorded engineering results in an explicit workspace.
---

# FlexSoC CLI

Read [shared engineering contract](../../knowledge/engineering-contract.md) and
the selected domain profile, knowledge and skill. Consult `fx -h` and
`fx <stage> -h` before using unfamiliar options.

1. Confirm workspace, design identity, level and interface. Use `--ws` and
   `--isolated` for independent commands when required; inspect
   `fx config --show --options`. Initialize and validate Config only when
   needed by the selected operation. Never silently change another run.
2. Check the stage prerequisites in its guide. Run exactly the requested
   producer with the actual native tool; do not generate upstream results
   implicitly. `--setup` creates editable scaffolds; `--validate` validates
   the specified contract; `--run` executes the producer.
3. Read existing results with supported `--summary`, `--show`, or focused
   `--debug`. Use `--json` for structured output. Show must not rerun a tool.
4. Check exit status, native logs, recorded technical outcome and Evidence.
   Distinguish MISSING, STALE, CORRUPT, NOT_RUN, REVIEW and technical FAIL.
   A successful command is not automatically a qualified design.
5. Report scope, actual paths, results and unresolved obligations. Do not
   fabricate native results or accept findings without explicit justified
   review. A failed native tool is a failure, not a missing dependency.

See the [reporting contract](../../../../docs/architecture/reporting.md).
