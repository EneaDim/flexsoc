# ⚙️ Config — independent run configuration

Config owns the small authored identity and optional clock/reset declaration of **one run**, not RTL timing,
register interfaces, technology settings, synthesis policy, or execution tools.
Each run has its own configuration and Evidence records. It does not scaffold
Spec, Model, Model Tests, RTL, or any other stage.


**Explicit replacement:** `fx config --init --ws RUN --name NAME --force` (or `-f`)
replaces only `RUN/.flexsoc/settings.json` if it already exists. Without force,
`--init` preserves existing settings and reports an error. Neither initialisation
nor force accepts a new hash; use `fx config --validate` explicitly. `--force`
is not valid with updates, selection, validation, or read-only views.

## Location and lifecycle

```
workspace/runs/dev/
  .flexsoc/
    settings.json
    evidence/               # created only after --validate
      config/
        evidence.json
        evidence.sha256
  spec/                     # created later by Spec
  design/model/             # created later by Model
  design/rtl/               # created later by RTL
  dv/model/                 # created later by Model Tests
  dv/rtl/                   # created later by DV RTL
```

The run directory, not the workspace container or `.flexsoc` itself, is passed
to `--ws` and `--select`. Config automatically locates `RUN/.flexsoc/settings.json`.
Only the selected stage creates its stage directories. Config initialization creates `.flexsoc/settings.json` and its parent directories,
and does not change the calling shell. No stage directories are created.

## Quick start

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/uart/runs/dev"
fx config --init --name uart
fx config --summary
fx config --validate
fx config --itf reg_iface --level L1
fx config --show --options
fx config --version 0.2.0
fx config --show --json  # reports STALE until the next --validate
fx config --validate
fx config --summary --rich
```

The saved JSON contains `name` (required), optional `version`, optional project `kind`, and optional
`clock_domains`, `sdc_defaults`, `clock_relationships`, `reset_groups`,
`input_clock_domains`, `verification_interfaces`, `csr_banks`, `functional_ports` and `rtl_core`. Name and version are strings. `version` defaults to `0.1.0` **in memory only**. A read or
update does not write a missing default to disk. `name` must start with a letter
and otherwise use letters, digits, dots, hyphens or underscores; `version` allows
letters, digits, dots, plus, hyphens and underscores. Unknown keys and malformed JSON are errors. A legacy L1 run without
`clock_domains` remains valid and is never silently upgraded.

### Project kind

`fx config --init --kind soc --name demo_soc --ws RUN` creates an explicit
SoC identity. The allowed values are `ip` and `soc`; missing `kind` has the
effective value `ip` without rewriting historical settings. `--kind` is an
initialization option, not an operational preference. Project kind alone
does not enable or qualify a design. See [SoC](../design/soc/readme.md).

### Clock and reset declaration (RTL-5)

Edit `RUN/.flexsoc/settings.json` explicitly, then run `fx config --validate`:

```json
{
  "name": "demo",
  "version": "1.0.0",
  "clock_domains": [
    {"name": "main", "clock": "clk_i", "reset": "rst_ni", "reset_polarity": "active_low"}
  ]
}
```

Each domain requires a unique identifier and unique clock input port. A reset
is optional, but if supplied its polarity must be `active_low` or
`active_high`; multiple domains may share a reset only with consistent polarity.
An empty domain list, unknown keys, duplicates, and invalid identifiers fail
Config validation. An optional `period_ns` in each clock domain and an optional separate `sdc_defaults`
object provide provisional SDC values; see [SDC](../design/rtl/sdc/readme.md). Clock
relationships, exceptions and PDK data are not inferred. Config does not run Slang, check RTL port
existence, or create downstream files. Existing Config settings can be edited
without a new CLI option for every clock domain.

Optional explicit `clock_relationships` describe clock pairs without changing
workspace/model/RTL Config ownership. A pair of configured clocks can be
`asynchronous` (emit `set_clock_groups`) or `synchronous` (keep paths timed).
Missing pairs default to asynchronous (a provisional SDC assumption); explicit synchronous pairs keep inter-clock timing analyzed:

```json
"clock_relationships": [
  {"clocks": ["cfg_clk_i", "dsp_clk_i"], "relation": "asynchronous"}
]
```

Each clock must already appear in `clock_domains`. Duplicate pairs, unknown
clocks, identical endpoints and unsupported relations are rejected.

Optional `reset_groups` declares external coordinated reset epochs, and
`input_clock_domains` declares the external launch clock of data inputs:

```json
"reset_groups": [["rst_tx_ni", "rst_adc_ni", "rst_dsp_ni"]],
"input_clock_domains": {"status_i": "clk_adc_i"}
```

Each reset group contains at least two distinct declared reset ports; groups
must not overlap. The integrator must quiesce consumers before assertion,
coordinate reset assertion, and block traffic until every local release has
completed. A group is not an electrical connection, reset synchronizer,
waiver, or permission to operate with independently reset FIFO pointers.
RDC still reports open sequencing and isolation obligations.

Input associations map scalar or vector data port names to declared clock
inputs, not clock/reset ports. The declaration is authored intent, not an
inferred fact. CDC-018 compares it with Graph's receiving frontier and reports
missing or incompatible launch-clock intent. Existing stream associations
remain available. Neither association suppresses an internal crossing.
Config validates the schema; CDC/RDC inspect the RTL. Both fields participate
in the existing Config/Graph Evidence input closure.



## RTL integration entry

The public IP name (`name`) is independent of the authored SystemVerilog
module and its file. Omit `rtl_core` to use `<name>_core.sv` and
`<name>_core` as the conventional defaults. Otherwise select both values:

```bash
fx config --core-file frontend/entry.sv --core-module processing_engine
fx config --validate
```

This authors the following optional object in `RUN/.flexsoc/settings.json`:

```json
"rtl_core": {"file": "frontend/entry.sv", "module": "processing_engine"}
```

`file` is a canonical, relative `.sv` path below `design/rtl/core/`, not
an absolute path or a path outside the authored source tree. `module` is a
SystemVerilog identifier different from the generated public top name. The
module need not match the filename. Supply both options together, including
on `--init` if desired; to return to the default remove the optional object
from the authored JSON and explicitly validate. Config checks syntax only;
RTL top generation checks the selected declaration and invokes Slang. The
selection is part of the existing Config fingerprint and top producer input
closure. It is not a transient CLI preference. See [Core](../design/rtl/core/readme.md)
and [Interface Tops](../design/rtl/interfaces/readme.md).

## Operations

| Option | Operation | Writes |
|---|---|---|
| `--init --ws RUN --name NAME [--version V]` | Create run settings | `RUN/.flexsoc/settings.json` |
| `--select RUN` | Resolve and print an existing configured run | Nothing |
| `--name NAME` / `--version V` | Update supplied keys in selected run | JSON only if changed |
| `--core-file PATH --core-module MODULE` | Select the authored RTL integration entry | JSON only if changed |
| `--validate` | Check saved JSON and accept via shared Evidence | Evidence record and seal |
| `--summary` (or no action) | Read operation/Evidence status | Nothing |
| `--show` | Read saved/effective values and SHA-256 | Nothing |
| `--json` | Change only the CLI output format | Nothing additional |
| `--ws RUN` | Override the shell context for one command | Nothing additional |
| `--itf`, `--level`, `--lang`, `--project-root` | Update supplied shared runtime options | `RUN/.flexsoc/cli_settings.json` only |
| `--show --options` | Inspect runtime options | Nothing |
| `--unset-option NAME` / `--reset-options` | Forget one or all runtime options | Operational settings only |

The active workspace is the absolute path exported as `FLEXSOC_WS` in the calling shell. An explicit `--ws` takes precedence for that invocation only. `--init` and Package Load never change the calling shell; no user-global pointer is used. To switch, export the new path or use `FLEXSOC_WS=$(fx config --select ./runs/other) && export FLEXSOC_WS`. Missing context is an error, not a fallback. Different workspaces have independent preferences; agents sharing one workspace still share its files. Use `--isolated` to bypass implicit runtime preferences, not as a filesystem sandbox. See [CLI context](../workspace/cli-rendering.md).

## Execution and Evidence

`CLI → ConfigAPI → LocalExecutor → ConfigTask → ConfigResult → CLI rendering`.
The Task owns the action and its persistence. The API passes one Task to the
Executor, and the CLI presents the Result without recomputing technical state.

Result `status` describes the **operation**: `CREATED`, `RESOLVED`, `UPDATED`,
`VALIDATED`, or `READ`. The independent `freshness` (`NOT_RUN`, `CLEAN`, `STALE`,
`CORRUPT`) and `integrity` (`MISSING`, `VERIFIED`, `CORRUPT`) describe Evidence.
`--init` and `--name`/`--version` never accept hashes. **Only `--validate`**
updates Evidence, hashing the actual bytes of `settings.json`. Read-only views
may check the current hash against existing accepted records without writing.
A successful update may therefore report `UPDATED / STALE / VERIFIED`.

Config does not run producer tools and does not validate any RTL design semantics.
Technical views and `-h` do not create technical records. Explicit applicable presentation options can update operational settings. Standard CLI errors have nonzero exit codes.

## Migration boundary

For migration from the global selection pointer, export `FLEXSOC_WS` explicitly. The former pointer is ignored. Reset old runtime preferences with `fx config --reset-options` if needed.

This is a deliberate breaking change. The former `tasks/config/layout.py`,
`ConfigStore`, `ClockConfig`, uppercase global settings, and old CLI flags are
**not supported by the new Config contract**. Existing consumers in Spec,
Model, RTL, DV, Trace and other unfinished stages may still depend on those
interfaces and must be migrated during their own vertical refactors. The
unmigrated legacy backend keeps its independent default constants; those are
**not** Config settings. A Config-only test pass is not proof that every stage
in the repository imports or executes successfully.

Functional Unit, Integration, and E2E tests are kept under the repository `tests/` tree.

## Reading Config summary and show

`fx config --summary` shows the selected run, effective name/version and
Evidence freshness/integrity. `fx config --show` additionally exposes
settings paths, persisted values, the current SHA-256 and the accepted SHA-256.
A successful `--init` creates its settings but does not accept Config Evidence;
`--validate` accepts the current settings. See the
[stage and CLI status reference](../stages/readme.md) for all status values.

## Generic RTL and DV bindings

`csr_banks` is an optional map from logical name to `{block, domain, reg2hw, hw2reg, prefix}`. `block` matches the HJSON basename, `domain` names a configured clock with reset, the two pin names identify Core CSR struct ports, and `prefix` selects the external bus port prefix (empty is allowed for one bank). Names, blocks, prefixes and pins must be unique. Multiple banks may share a domain; an explicit empty map describes a CSR-free IP. `functional_ports` optionally gives initial Core authoring hints, mapping each port to `{direction, width, signed?}`. The authored Core subsequently defines the actual RTL boundary. `verification_interfaces` binds logical streams to real clock/valid/ready/payload pins; arbitrary functional semantics are not inferred from port names.

## Operational CLI preferences

`fx config --show --options`, `--unset-option NAME` and `--reset-options` manage
per-workspace CLI preferences in `.flexsoc/cli_settings.json`, separate from
hardware settings and acceptance. See [CLI context](../workspace/cli-rendering.md).
