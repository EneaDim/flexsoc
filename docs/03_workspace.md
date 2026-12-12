<a name="03-workspace-config-and-command-context"></a>

# 📂 03. Workspace, Config and command context

[📚 Documentation](readme.md) · [📖 Engineering reference](reference/readme.md)

*Workspace · Authored configuration*

**🎯 At a glance.** Create and select a workspace, then introduce hardware intent only when the design needs it.

**🎓 Learning objectives.** Distinguish authored settings from operational preferences. Explain how clock/reset intent reaches downstream operations.

A workspace contains one engineering project at a particular authored revision
and its generated results. It is not the FlexSoC source repository, not the
vendor directory and not a library of published IP releases. Keeping these
locations separate lets several candidates share the installed tools while
retaining independent inputs, results and qualification decisions.

```mermaid
flowchart TD
    R[FlexSoC repository] --> F[fx command]
    S[Current directory or shell override] --> F
    X[Explicit workspace option] --> F
    F --> W[Selected workspace]
    W --> C[Authored settings]
    W --> P[Operational preferences]
    W --> E[Evidence and qualification]
    W --> D[Design and DV artifacts]
    W --> A[ASIC results]
    E --> L[Explicit package save]
```

## 🧭 In this chapter

- [🧭 1. Select and initialize](#1-select-and-initialize)
- [📘 Progressive project and hardware intent](#progressive-project-and-hardware-intent)
- [⚙️ 2. Authored configuration schema](#2-authored-configuration-schema)
- [💻 3. Config CLI reference](#3-config-cli-reference)
- [💻 4. Shared CLI options](#4-shared-cli-options)
- [🩺 5. Switch projects and diagnose context errors](#5-switch-projects-and-diagnose-context-errors)
- [🔗 Source contract](#source-contract)

---

<a name="1-select-and-initialize"></a>

## 🧭 1. Select and initialize

From the activated repository environment, create a workspace and enter it.
No shell export or qualification level is required. Directory context takes precedence over a previously exported `FLEXSOC_WS`.

```bash
fx config --init --name demo --version 1.0.0 --ws workspace/demo
cd workspace/demo
fx config --validate
fx config --show
```

Workspace resolution is ordered: explicit `--ws PATH`,
the nearest current directory or ancestor with `.fx/settings.json`,
then absolute `FLEXSOC_WS` when set. If none of these identifies a workspace,
ordinary stage commands fail explicitly. `--init` without either explicit selection creates
settings in the current directory. Workspace and metadata symlinks are
rejected. No global current-workspace pointer is maintained.

Shared library/toolchain defaults use the enclosing FlexSoC checkout (identified
by `pyproject.toml`, `src/flexsoc/__init__.py` and `hw/`), not the workspace
subdirectory. Without an enclosing checkout, the current directory remains the
legacy/custom root; run from the intended repository with `--ws` or use
`--project-root PATH` on commands that expose that option. Explicit paths are
still relative to the calling directory unless documented otherwise.

Config initialization creates only the authored settings file and its parent
directories. It neither creates design stages nor accepts the authored hash.
Use `--force` only if deliberately replacing an existing configuration; it
replaces the settings file, not the workspace or its generated results.

The logical directory layout develops as the corresponding stages run:

```text
WORKSPACE/
  .fx/
    settings.json                # Authored project intent
    cli_settings.json            # Remembered operational context, if set
    evidence/                    # Per-stage records and seals
    logs/                        # Command and process diagnostics
    trace/                       # Requirement allocations and observations
    qualification/               # Scoped decisions
  spec/                          # Authored specifications
  design/model/                  # Numerical reference model
  design/rtl/                    # HDL, CSR, interface top and elaboration
  dv/model/                      # Model tests and their latest execution
  dv/rtl/                        # RTL testbench, tests and analysis
  syn/                           # Mapped netlists
  impl/                          # Physical implementation
  signoff/                       # Post-SYN and post-IMPL analyses
```

New workspaces use `.fx/`. Existing sealed releases retain their original
metadata paths, including `.flexsoc/` in historical releases. Select a restored
historical workspace explicitly with `--ws` or `FLEXSOC_WS`; automatic directory
recognition uses `.fx/settings.json` only. Do not rename or rewrite historical
metadata, Evidence or manifests. The toolchain installation's own `.flexsoc/`
version markers are not workspace metadata.

<a name="progressive-project-and-hardware-intent"></a>

## 📘 Progressive project and hardware intent

At L1, start with identity, then develop Spec, Model and Model Tests. No
clock, reset, RTL boundary or physical constraint is required merely to
initialize and accept Config. Define hardware intent at RTL design, before
any producer that consumes it (notably CSR and top generation).

```bash
fx config --clock main clk_i --reset main rst_ni low --period main 20
fx config --clock rx rx_clk_i --reset rx rst_ni low --period rx 40
fx config --async main rx
fx config --show
fx config --validate
```

| Option | Arguments | Effect |
|---|---|---|
| `--clock` | `DOMAIN PORT` | Declare a named input clock domain; an existing name cannot be rebound implicitly. |
| `--reset` | `DOMAIN PORT low\|high` | Associate a reset and assertion polarity; shared reset ports must agree. |
| `--period` | `DOMAIN NS` | Set a finite positive period in nanoseconds. |
| `--async` / `--sync` | `DOMAIN DOMAIN` | Declare or change one unordered clock pair's relationship. |
| `--discover` | `ITF` | Import missing primary clock and unambiguous async reset candidates from a current, verified Graph. |

The first five options are repeatable in one edit. All edits are checked
before one settings write; failure leaves the settings unchanged. They do
not accept Evidence. Use `--discover` separately: inspect `fx graph --show`
first, then `fx config --discover tlul` (select the actual physical interface).

Discovery never invokes Slang or overwrites authored names, resets, periods
or relationships. New domain names are the observed port names. Synchronous
resets, ambiguous events, generated clocks and external timing relationships
still need engineering intent. Review `fx config --show` and validate
explicitly.

Graph/Filelist Evidence may become stale after a Config change;
refresh the affected producers before using their results. Config acceptance
still covers the complete settings file: hardware edits invalidate existing
L1 attestations. Reaccept Config and explicitly requalify L1 if other L1
Evidence remains current; rerun only stale technical producers. The original
sealed L1 package remains unchanged.

<a name="2-authored-configuration-schema"></a>

## ⚙️ 2. Authored configuration schema

`Configuration.check()` validates the exact top-level fields below. The
configuration is a JSON object; `name` is required. Unknown top-level fields
are rejected. Absent `version` and `kind` have effective values `0.1.0` and
`ip`; reading a historical file does not insert them on disk. Optional
structural fields are not inferred from arbitrary RTL.

| Field | Type | Default / purpose |
|---|---|---|
| `name` | String | Required; begins with letter, followed by letters, digits, dot, underscore or hyphen |
| `version` | String | `0.1.0`; starts alphanumeric, also allows dot, plus, underscore and hyphen |
| `kind` | Enum | `ip`; `soc` enables SoC-specific operations |
| `clock_domains` | Nonempty array | No default declaration; names clock/reset domains |
| `clock_relationships` | Array | Optional pairwise timing intent |
| `reset_groups` | Array of arrays | Optional coordinated reset epochs |
| `input_clock_domains` | Object | Optional external launch-clock associations |
| `sdc_defaults` | Object | Optional provisional constraint settings |
| `csr_banks` | Object | Optional explicit register-bank bindings |
| `functional_ports` | Object | Optional authored functional boundary |
| `verification_interfaces` | Object | Optional stream/handshake bindings for verification |
| `rtl_core` | Object | Optional authored core file/module selection |

The following example declares a single-clock IP, one signed input, one signed
output and two stream bindings. It is an illustration of the schema, not a
complete RTL boundary: every bound signal must actually exist for Graph, SDC
and TB consumers. The port inventory is optional; omit it if the RTL is the
authoritative source of functional ports.

```json
{
  "name": "demo",
  "version": "1.0.0",
  "kind": "ip",
  "clock_domains": [
    {"name": "main", "clock": "clk_i", "reset": "rst_ni", "reset_polarity": "active_low", "period_ns": 20}
  ],
  "sdc_defaults": {"input_delay_ns": 2, "output_delay_ns": 2, "clock_uncertainty_ratio": 0.05},
  "verification_interfaces": {
    "samples_in": {"clock": "clk_i", "direction": "input", "valid": "valid_i", "ready": "ready_o", "fields": {"sample": "sample_i"}},
    "samples_out": {"clock": "clk_i", "direction": "output", "valid": "valid_o", "ready": "ready_i", "fields": {"result": "result_o"}}
  },
  "functional_ports": {
    "sample_i": {"direction": "input", "width": 16, "signed": true},
    "result_o": {"direction": "output", "width": 16, "signed": true}
  }
}
```

### Clock, reset and timing intent

| Object | Fields and constraints |
|---|---|
| `clock_domains[]` | Required `name`, `clock` (identifiers, unique per domain/clock); optional `reset`, `reset_polarity`, `period_ns`. A reset requires `active_low` or `active_high`; shared reset polarity must agree. Period is finite and strictly positive. |
| `clock_relationships[]` | Exactly `clocks` (two distinct declared clock port names) and `relation` (`synchronous` or `asynchronous`); unordered pair unique. |
| `reset_groups[]` | At least two distinct declared reset ports per group, no overlap between groups. |
| `input_clock_domains` | Data input port identifier mapped to a declared clock input; clock and reset signals are excluded from the keys. |
| `sdc_defaults` | Optional keys described below. No unknown keys. |

| `sdc_defaults` field | Unit / meaning | Valid range |
|---|---|---|
| `clock_period_ns` | Period, ns | Finite and > 0 |
| `input_delay_ns` | External input delay, ns | Finite and >= 0 |
| `output_delay_ns` | External output delay, ns | Finite and >= 0 |
| `input_transition_ns` | Input slew, ns | Finite and >= 0 |
| `output_load` | Load in the applicable capacitance unit | Finite and >= 0 |
| `clock_uncertainty_ratio` | Fraction of clock period | Finite, 0 <= value < 1 |

Booleans are not numeric timing values. Config accepts intent, not port
existence or actual timing. Constraint generation and its effective defaults
are owned by [SDC](reference/04_rtl_design.md#sdc). In particular, missing clock
relationships remain timed and produce a review diagnostic in SDC.

Only an
explicit asynchronous declaration permits the generated timing cut; this is
not a CDC proof. A reset group is a system-level sequencing contract, not an
electrical connection or an RDC waiver. The integrator must coordinate reset
assertion, release and traffic isolation.

### Register-bank and RTL boundary intent

`csr_banks` maps an identifier for each bank to exactly `block`, `domain`,
`reg2hw`, `hw2reg`, `prefix` (strings). The domain must refer to a declared
clock/reset domain. Block names, prefixes and integration pins must be unique
across banks; `reg2hw` and `hw2reg` must differ. An empty prefix is permitted.
The bank declares how generated register types connect to the core, not the
register addresses or fields themselves.

```json
{
  "control": {"block": "demo", "domain": "main", "reg2hw": "reg2hw", "hw2reg": "hw2reg", "prefix": ""}
}
```

The example is the value of `csr_banks`, not a standalone settings document.
`functional_ports` maps port identifiers to objects with `direction` (`input`
or `output`), positive integer `width`, and optional Boolean `signed` (false
by default). Clock/reset and CSR integration pins are reserved and cannot be
redeclared here. This schema does not describe inout pins or packed structs.

`verification_interfaces` maps logical stream names to an object containing
`clock`, `direction`, `valid`, optional `ready` (null/omitted for an unstallable
binding), nonempty `fields` (logical names to HDL pin names), and optional
positive finite `period_ns`. Direction is relative to the DUT; payload and
handshake pin names must be distinct and cannot equal the binding clock. TB
and structural analyses reconcile the authored bindings with the elaborated
boundary. A stream binding does not guarantee protocol correctness.

`rtl_core` consists of exactly `file` and `module`. `file` is a canonical
relative `.sv` path under `design/rtl/core/`, with no traversal or absolute
path; `module` is a valid SystemVerilog identifier different from the public
project name. The effective convention when omitted is `<name>_core.sv` and
`<name>_core`. Use both CLI options together to select another entry.

<a name="3-config-cli-reference"></a>

## 💻 3. Config CLI reference

| Option | Preconditions and effect |
|---|---|
| `--init` | Create settings; requires `--name`; explicit workspace, shell override or current directory |
| `--name TEXT` | Required on initialization; otherwise update authored name |
| `--version TEXT` | Set authored version |
| `--kind ip` / `--kind soc` | Initialization only, default `ip` |
| `--core-file PATH`, `--core-module MODULE` | Both together; initialize or update the authored core selection |
| `--force`, `-f` | Only with `--init`; replace existing settings |
| `--validate` | Validate the saved schema and publish input-only Config Evidence |
| `--summary` (default), `--show` | Compact/detailed read-only Config observation |
| `--select PATH` | Read a configured workspace and print its absolute path; no shell mutation |
| `--options` | With `--show`, inspect the CLI preference file |
| `--itf` | Remember compatible scope (`all`, `reg_iface`, `tlul`, `axi_lite`, `axi`), not an RTL generation action |
| `--lang` | Remember Model/Model Tests scaffold language (`python`, `c`, `octave`, `matlab`) |
| `--project-root PATH` | Remember a root override for commands exposing this option; normally unnecessary in the checkout |
| `--unset-option TEXT` | Remove the saved `scope.option` or a uniquely named option |
| `--reset-options` | Reset workspace operational preferences, not authored Config |
| `--ws PATH` | Override the current workspace for one invocation |

After editing the JSON in an editor, accept the schema and inspect the result:

```bash
fx config --validate
fx config --show
fx config --itf tlul --lang python
fx config --show --options
```

The last two commands affect only operational selections and display their
stored values. Updating an authored name, version or core selection is a
separate operation and does not accept a new hash automatically. Revalidation
makes the accepted Config current; dependent results can remain stale.

<a name="4-shared-cli-options"></a>

## 💻 4. Shared CLI options

<a name="shared-cli-options"></a>

These are the common presentation and context rules. Each stage reference
lists its own actions, selectors and action-dependent constraints. A shared
selector is meaningful only where the stage exposes and accepts it.

| Option | Effect |
|---|---|
| `--ws PATH` | One-command workspace override, where exposed |
| `--json` | Machine-readable structured Result; no ANSI formatting |
| `--plain` | Plain human output |
| `--rich` | Rich human output (default) |
| `--isolated` | Ignore remembered preferences and do not save overrides; explicit Config preference-management actions remain explicit |
| `--all` | Ignore remembered view/report filters; not a producer action |
| `--log` | Read an existing matching command transcript, without running a Task |
| `-h`, `--help` | Display action syntax without invoking the Task |

Output modes are mutually exclusive. Explicit selection has priority over a
compatible remembered option, then the command default. Incompatible saved
values fail with a diagnostic rather than silently changing scope.

```mermaid
flowchart LR
    A[Explicit CLI value] --> R[Resolved request]
    B[Compatible workspace preference] --> R
    C[Stage default] --> R
    R --> T[Selected Task]
    R --> P[Save explicit valid preferences]
    I[Isolated mode] -. disables .-> B
    I -. disables .-> P
```

Operational preferences are stored in `.fx/cli_settings.json`, merged
under a workspace-local POSIX file lock. Explicit `--itf all` is an aggregate
scope, not a physical transport. Trace L1 ignores the remembered interface;
L2 needs a physical interface. `--all` bypasses saved view/report filters
but preserves explicitly supplied filters. The default ASIC abstraction is
`post_syn` until selected otherwise. Attempt policies apply only to ASIC run
operations; unset `shared.attempt_policy` to recover the command default.
Invalid option combinations do not update preferences; a completed failed
technical attempt can still remember valid explicit overrides.

The shared selectors are `itf`, `lang`, `project_root`, `stage` and `test`.
Qualification level is an operation argument, never a Config property or
remembered selector. Trace and Qualify default to L1, Package Save defaults
to L1 and Package Load reads the release manifest. For clarity pass the
intended `--level L1` or `--level L2` to Trace, Qualify and Package (L3/L4
only where supported). An existing legacy `shared.level` is ignored, not
silently removed; `fx config --unset-option shared.level` explicitly removes
it. Config does not expose `--all`, because its settings view has no result
scope filter. Other options such as timeouts, seed, formal depth, PPA profiles and
PDK selection are stage-local. The `--reuse` and `--new-attempt` flags, where
both are accepted, form one shared attempt preference. Actions (`--run`,
`--setup`, `--validate`, `--clean`, `--force`, save/load) are not remembered.
Explicit presentation choices may update the preference file even on a view;
use `--isolated` when testing strict read-only behavior. Isolated mode is not
a separate filesystem or a new engineering workspace. `FLEXSOC_ISOLATED=1`
selects the same preference behavior for commands.

To inspect and clear a scope selection:

```bash
fx config --show --options
fx config --unset-option stage
fx config --reset-options
```

Unset removes one preference, and reset removes all preferences. Neither
changes `.fx/settings.json` nor accepted/recorded hardware fingerprints.
Do not reset preferences unnecessarily during a running flow.

<a name="5-switch-projects-and-diagnose-context-errors"></a>

## 🩺 5. Switch projects and diagnose context errors

```bash
cd "$HOME/flexsoc-workspaces/demo"
fx config --show
```

For scripts or commands outside a workspace, `fx config --select PATH` prints
a validated absolute path suitable for shell assignment. An existing shell
fallback is used only outside a configured workspace. Package Load does not change the
calling shell; enter the destination explicitly. If a command unexpectedly uses the
wrong stage, interface or workload, inspect `fx config --show --options` and
pass the intended selector explicitly.

If a file is reported missing, confirm
that the selected workspace is the project directory containing `.fx`,
not its parent. Inspect absolute command and native log references for a
failed or interrupted operation. For the distinction between a valid Config
and a valid engineering result, see [Lifecycle and Evidence](reference/01_lifecycle_and_evidence.md).

<a name="source-contract"></a>

## 🔗 Source contract

The schema is implemented in `tasks/config/configuration.py`, workspace and
preference storage in `tasks/config/context.py`, explicit operations in
`tasks/config/config.py`, and option resolution in `interfaces/cli/settings.py`.
These paths are relative to `src/flexsoc/`; the schema is deliberately
independent of the HDL parser and the native EDA tools.

---

## 🎓 Check your understanding

1. Which workspace is selected when both a current directory and FLEXSOC_WS are present?
2. What must be reconsidered after editing an accepted configuration?

**➡️ Continue:** [Next guide](04_quickstart.md).
