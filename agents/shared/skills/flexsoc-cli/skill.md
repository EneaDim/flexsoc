---
name: flexsoc-cli
description: Use the real FlexSoC CLI safely and inspect recorded engineering results in an explicit workspace.
---

# FlexSoC CLI

Read [shared engineering contract](../../knowledge/engineering-contract.md) and
the selected domain profile, knowledge and skill. Consult `fx -h` and
`fx <stage> -h` before using unfamiliar options.

1. Confirm workspace and design identity. In a manual session enter the
   configured workspace containing `.fx/settings.json`; `--ws` overrides
   directory context, then `FLEXSOC_WS` is the fallback. Select a restored
   historical `.flexsoc/` release explicitly; preserve its sealed metadata.
   Select level, interface, abstraction and workload only when the operation
   needs them. Use `--ws` and `--isolated` for independent commands when required; inspect
   `fx config --show --options`. Initialize and validate Config only when
   needed by the selected operation. Never silently change another run.
2. Check the stage prerequisites in its guide. Run exactly the requested
   producer with the actual native tool; do not generate upstream results
   implicitly. `--setup` creates editable scaffolds; `--validate` validates
   the specified contract; `--run` executes the producer.
3. Read existing results with supported `--summary`, `--show`, or focused
   `--debug`. Use `--json` for structured output. Show must not rerun a tool. Where supported, `--report` generates HTML
   from recorded results and `--view` generates it and requests browser
   opening; neither reruns the engineering producer. Check stage help first.
   In manual tutorials show both actions after result inspection; `--view`
   alone is sufficient when the user wants generation and opening together.
4. Check exit status, native logs, recorded technical outcome and Evidence.
   Distinguish MISSING, STALE, CORRUPT, NOT_RUN, REVIEW and technical FAIL.
   A successful command is not automatically a qualified design.
5. Report scope, actual paths, results and unresolved obligations. Do not
   fabricate native results or accept findings without explicit justified
   review. A failed native tool is a failure, not a missing dependency.

See the [reporting contract](../../../../docs/development/04_reporting.md).

Interactive selections persist per workspace; `--isolated` prevents inheritance
and persistence. Actions and qualification levels are never remembered. Use absolute operational log
paths; do not rewrite portable Evidence paths.

## Learning from guided E2E sessions

1. Record the observed workspace/release identity, selected interface,
   level, abstraction, workload/seed and relevant accepted input or tool
   version. Capture the exact public command, exit code, result, Evidence
   and native diagnostic references. Record usability feedback separately
   from technical status.
2. Compare the observation with the actual CLI, owning stage implementation
   and reference. Classify it as a documentation issue, UX issue, fixture
   problem, framework defect, native-tool issue or an open engineering
   obligation. Do not infer the root cause solely from an aggregate status.
3. Agree on the correction and affected file ownership. Apply the smallest
   coherent change; rerun the affected check and regression scope. Keep
   PASS, FAIL, SKIPPED, TIMEOUT and NOT_RUN distinct.
4. After verification, update the owning tutorial/reference for the public
   procedure and the appropriate domain knowledge for the proven contract.
   Update the owning skill when the actionable sequence, prerequisites,
   stop conditions or diagnostic interpretation changes. Link instead of
   duplicating text; use shared knowledge only for cross-domain contracts.
5. Review the change with the engineer. Leave unresolved issues explicitly
   open; never paste illustrative output into Evidence, waive a blocker to
   reach a later stage, or claim a native result without execution.

Session observations may use this compact record outside permanent agent
files: scope and inputs; exact command; expected contract; observed status
and diagnostic paths; user feedback; root cause or hypothesis; approved
correction; verification; durable knowledge/skill changes. Preserve
original native logs for later comparison.
