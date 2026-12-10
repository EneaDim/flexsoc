# 💻 FlexSoC CLI context, progress and rendering

## Persistent operational settings

The public `fx` commands use Click's typed options. Explicit overrides are
remembered independently per configured workspace, not as the last command
line. Workspace selection belongs to the calling shell: export an absolute
`FLEXSOC_WS` once per terminal or agent. Explicit `--ws PATH` overrides it for
one invocation. Config Init and Package Load never alter shell context. There
is no user-global workspace pointer.

```bash
export FLEXSOC_WS="$PWD/workspace/runs/demo"
fx config --itf axi_lite
fx rtl --top
fx flist --run
fx graph --run
fx sdc --run
fx lint --run --tool slang
fx tb --setup --period-ns 10
fx tb --validate
fx rtest --run --test smoke --seed 42 --coverage
fx rtest --show
fx rtest --run --test corners
fx rtest --run --no-coverage
```

All commands use `axi_lite` when they support the transport selection. Only
`test` changes when choosing `corners`; only instrumentation changes with
`--no-coverage`. No action is inherited. A remembered simulation timeout or
seed is applied to simulation, never to `--show`, and a remembered period is
applied to TB setup, never to validation. A normal reader with no explicit
changes does not write preferences or technical artifacts.

The operational file is `<run>/.flexsoc/cli_settings.json`. It is independent of
`.flexsoc/settings.json` (hardware Config), Evidence and L1 packages. It is
created only when an applicable explicit option is saved, and merged atomically
under a workspace-local POSIX file lock. Different workspaces have independent
settings. The explicit path or shell environment determines the workspace.

| Scope | Options |
| --- | --- |
| Shared across compatible stages | `--itf`, `--lang`, `--level`, `--project-root` |
| RTL Tests | `--test`, `--seed`, `--timeout`, `--coverage/--no-coverage`, `--viewer`, `--display-backend`, `--wave-format`, `--wave-view`, `--wave-layout` |
| TB | `--period-ns` |
| Lint | `--tool`, `--priority`, `--owner` |
| Coverage | `--scope`, `--type`, `--uncovered/--no-uncovered` (debug filters) |
| CDC/RDC, Qualification, Package | stage-local `--scope`, `--library` where supported |
| Output | `--json`, `--plain`, `--rich` |

Explicit `--itf all` is remembered where supported. It is an aggregate scope, not a physical transport; commands requiring a single interface reject it. Trace L1 ignores the remembered interface; L2 needs a physical interface. Package Load uses its manifest and explicit destination, not remembered publication scope.
`--all` ignores remembered filters for result views and HTML reports, retaining
explicit filters on the command. For example `fx rtest --report --all --itf
axi_lite` reports all scenarios on AXI-Lite. A command supporting only a single
physical transport keeps its normal default if the stored transport is bypassed.
Setup, run, validate, save/load, clean, report, open, force, authored IP name and
version and destination-changing action arguments are never replayed implicitly.
Invalid option combinations or invalid selections do not update preferences.
An actual failed simulation/tool attempt can still remember its valid overrides.

```bash
fx config --show --options
fx config --show --options --json
fx config --unset-option test
fx config --unset-option rtest.seed
fx config --unset-option output.format
fx config --reset-options
fx rtest --summary --all
fx rtest --show --interfaces   # always describes every logical stream
fx rtest --summary --rich      # explicitly restore human presentation
fx rtest --show --isolated --json
```

Precedence is explicit typed CLI option, applicable remembered option, then
existing Config/framework default. Config preference inspection, shared option
updates, `--unset-option` and `--reset-options` inherit the presentation mode
from before the operation. Explicit `--json`, `--plain` or `--rich` override
it for that invocation without saving the presentation override. `--isolated`
ignores remembered presentation. Only an explicit unset/reset of the saved
format removes it; subsequent commands then use their normal default. The same
controls work when using separate terminal processes. If an authored scenario is removed,
use `--all` or forget its saved selector rather than silently selecting a
new scenario. A damaged settings file can be bypassed with `--isolated` for
technical commands; repair the JSON before using it again.

Scripts and CI should pass `--isolated` or export `FLEXSOC_ISOLATED=1` to
avoid loading or saving operational preferences. Workflow scripts already
pass `--isolated`; pytest isolates ordinary stage tests and explicitly enables
persistence only in the tests that verify it. Use explicit selectors in scripts.
This option does not isolate technical files or Evidence and does not change the shell context. Explicit Config preference management remains an intentional write. Different agents working on the same workspace share its files. On migration, use `fx config --reset-options` to clear obsolete preferences, including old per-stage levels.

## Rendering and real execution progress

The CLI renders the domain Result, not a second technical result. Rich tables
use the shared `flexsoc.interfaces.cli.output` palette: orange `#FF9B3D` for
identifiers and titles, cyan `#64C9FF` for activity, headers and elapsed
time, green `#4ADE80` for successful exit and CLEAN/PASS, yellow `#FACC15`
for incomplete/stale/missing, red `#F87171` for errors, and slate `#94A3B8`
for borders and secondary information. Multiline lists remain
vertical. Plain text and JSON preserve values; the JSON output is a single
machine-readable document, with progress disabled. The `--plain` mode, redirected
output, `NO_COLOR` and `TERM=dumb` suppress animation/ANSI decoration.

All terminal rendering belongs to `interfaces/cli/output.py`. The execution
helper in `executors/process.py` exposes optional interface-neutral observations
of real child calls; it imports neither the CLI nor Rich. The CLI subscribes
only for the lifetime of an invocation. API-only calls remain silent.

Actual subprocess calls share the real execution helper, used by RegGen, Slang,
Verilator/Cocotb (Make), GCC, Python/Octave Model Tests, Coverage and other active
external producers. Interactive terminals show a cyan animated spinner, an indeterminate pulse
bar, the actual tool name and command context, and green elapsed wall time. Redirected human output shows static start and
completion lines on stderr. No fabricated percent progress or inferred
compile/simulate split is displayed when Make provides one combined command.
The original subprocess exit code, timeout and diagnostics remain authoritative.

Producer calls that actually launch an external tool also write operational
measurements under `.flexsoc/logs/<stage>-<id>-metrics.json`, with the exact child
argv, elapsed seconds, exit codes, and logical bytes of files created or
rewritten in the selected workspace. Cache directories are counted separately.
These are per-invocation observations, not qualification Evidence. The final
human completion panel reports elapsed time, the command exit code, actual
external call count, and measured artifacts/build files written. The metrics
path is relative to the displayed workspace. Errors show actual child status
and a command log path when available. Internal commands such as setup and
configuration display elapsed time and exit code without creating new metrics
files. Read-only inspection without external calls shows its normal result
only; help remains read-only. JSON output contains neither spinner frames nor
completion decorations. For `rtest` and Coverage the technical run record also
contains explicit measurements, read by later views without rerunning tools.

See the [RTL results report](../dv/rtl/functional/results.md) for functional counters,
artifact sizes, JUnit XML and the standalone HTML viewer.


## Evidence and workflow overview

`fx evidence --summary` groups the inventory by stage prefix (including
separate RTL execution and scenario groups), counts the original CLEAN,
MISSING, STALE and INVALID states, and lists every non-CLEAN record. It does
not declare a parent stage qualified or infer absent records beyond the
existing Evidence inventory. `--show` retains the full per-stage and file
fingerprints. Both JSON views retain their existing fields and all records.
CLEAN is a freshness/integrity observation, not a simulator PASS.

The tutorial runner prints real completed/total simulation counts after each
attempt, where the total comes from the actual accepted scenario catalogue
and selected interfaces. Its final grouped table and completion panel use
measured times, actual exits and written file sizes. The successful/attempted
RTL call count cannot be read as a qualification verdict. The existing
`workflow_summary.json` schema is unchanged. Written bytes are the cumulative
logical size of new or rewritten files, not net disk growth. Redirected and
plain output remain static; `NO_COLOR` and `TERM=dumb` suppress animation.

Package Load and Compact select an explicit release independently of saved
workspace scope. Compact also requires a distinct explicit library; it never
remembers transfer options in the current development workspace.

## Presentation contract

Setup, Run and Validate print essential status, measured counts and actionable
diagnostics. Summary is aggregate; Show and Debug expose detailed recorded
information where the stage supports them. JSON retains its full action-specific
contract. Plain and Rich select presentation style, not the technical result.
Model and RTL HTML reports use a common offline palette; their domain data and
navigation remain independent.
