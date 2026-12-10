# ⏱️ RTL SDC — generated constraints for the selected top

SDC **consumes the existing, clean Slang Graph**, not SystemVerilog text or
signal-name patterns. It generates a per-interface `<top>.sdc` with clock
constraints, I/O delays and electrical assumptions where Graph identifies a
unique domain. The existing package Jinja2 template
`src/flexsoc/templates/design/rtl/sdc/constraints.sdc.j2` owns the readable
layout: header, primary/generated clocks, relationships, uncertainty, reset
controls, input constraints, output constraints, timing exceptions and TODOs.
Each data port has its own commented block. The timing exceptions section
contains examples to edit, not active exceptions. The SDC is editable. No `--setup`, separate timing-intent file,
implicit Slang run, additional EDA producer, or STA signoff is involved.

The shared Graph clock/reset reconciliation also serves TB setup. Config owns
clock/reset intent, while Graph owns observed ports and events. SDC owns timing
assumptions only; TB does not consume SDC files or timing defaults.

## Ownership and CLI lifecycle

- `fx graph --run --itf reg_iface` produces `graph/ast.json` and `graph/graph.json`
  from the elaborated RTL. This is an **explicit upstream command**.
- `fx sdc --run --itf reg_iface` reads the selected clean Graph and actual validated timing intent in
  Config (no separate Config acceptance gate) and writes `sdc/<top>.sdc` plus the small
  `sdc/results/summary.json` metadata report. It never invokes Graph or Slang.
  Existing SDC is preserved unless `--force` is explicitly supplied with `--run`.
- Edit `<top>.sdc` if Graph cannot establish a unique domain or if the external
  timing assumptions are unsuitable. `fx sdc --validate --itf reg_iface`
  explicitly accepts **the current SDC bytes** with generic Evidence. Acceptance
  is not STA validation, semantic Tcl verification or proof of timing closure.
- `fx sdc --summary`, `--show`, `--json` read the last recorded Result and
  Evidence, without changing any files or triggering any producer.
- `fx sdc -h` shows the real supported flags. `--itf` accepts `reg_iface`,
  `tlul`, `axi_lite` and `axi`; each selected interface has independent outputs.
  Use `fx config --itf <interface>` once for subsequent commands.

The normal call path is **CLI → SdcAPI → LocalExecutor → SdcTask →
SdcResult → CLI rendering**. `GENERATED` means all observed ports have a
classified treatment; `PARTIAL` is a successful SDC production with specific
unresolved warnings. Neither means timing signoff. A failed upstream state,
missing input or unsafe destination is a real command error (nonzero exit).
The report contains port totals, mapped inputs/outputs, exempt controls and
unresolved ports. Each incomplete port is recorded as an issue and a commented
TODO in the editable SDC, rather than guessed or hidden.

## Timing data and assumptions

The optional `clock_domains` in `.flexsoc/settings.json` identify named clock
ports and optional resets. Domain entries may additionally specify `period_ns`.
An optional, separately scoped `sdc_defaults` object contains numeric
`clock_period_ns`, `input_delay_ns`, `output_delay_ns`,
`input_transition_ns`, `output_load` and `clock_uncertainty_ratio`. Existing Config domains for workspace,
model and RTL remain unchanged. Config accepts these fields and their hashes
through its existing `--validate`.

Absent keys use provisional defaults: period **10 ns**, input/output max delay
**1 ns**, input transition **0.1 ns**, output load **0.1** in the capacitance
units of the downstream timing environment. Default clock uncertainty is **5% of each clock period**, configurable with
`clock_uncertainty_ratio` (fraction in `[0, 1)`). This is a provisional STA
assumption, not measured jitter/skew. The provisional min input/output
delay is **0 ns**. These are declared placeholders, **not inferred from RTL**
or guaranteed appropriate for an external interface. In a real STA environment
replace them with the actual specifications and check capacitance units.

Example Config:

```json
{
  "name": "demo",
  "clock_domains": [
    {"name": "cfg", "clock": "cfg_clk_i", "reset": "cfg_rst_ni",
     "reset_polarity": "active_low", "period_ns": 8.0},
    {"name": "dsp", "clock": "dsp_clk_i", "period_ns": 5.0}
  ],
  "sdc_defaults": {"input_delay_ns": 1.0, "output_delay_ns": 1.0}
}
```

Optional `clock_relationships` in Config is a list of explicit clock pairs,
for example `[{"clocks": ["cfg_clk_i", "dsp_clk_i"], "relation": "asynchronous"}]`.
An asynchronous pair emits `set_clock_groups -asynchronous` for those clocks;
`synchronous` documents the relation but does not cut timing paths. Unspecified clock pairs are **provisionally treated as asynchronous** and
produce `set_clock_groups -asynchronous`; this is a user-selected default
policy, not an AST deduction. Configure synchronous relationships explicitly
when needed. Review these defaults before STA and CDC signoff. Generated clocks, false paths and multicycle paths remain commented guidance
until specified and supported: Graph alone cannot prove those timing assumptions.

Graph's elaborated `io_clock_sources` and `io_clock_complete` drive the mapping.
Only a **single proven source matching a configured clock** is assigned a data
I/O delay. Clock/reset controls are excluded; clock aliases and forwarded
clocks are flagged for review. Multi-clock, inout, ambiguous or unused port
cones become explicit `UNTIMED` blocks in their respective INPUT/OUTPUT
sections (or an INOUT notice), with `# TODO` also retained at the end; no
port from Graph is silently omitted. Configured resets appear once in the
RESET section as `EXEMPT`, while clock ports appear under PRIMARY CLOCKS. The
combinational/FF frontier is structural evidence; the actual **external timing
reference is an engineering assumption that must be reviewed**. `set_load` is
an output electrical assumption, not a replacement for output delay.

## Evidence and regeneration

`--run` records source Config, Graph index, output SDC and report with Evidence.
`--validate` separately accepts the editable SDC. After an edit, its prior
acceptance becomes `STALE` (if it existed) and the old production provenance
is `STALE`. Explicit validation makes authored Evidence `CLEAN` but does
not rerun the generation or restore production provenance. Graph/Config input
changes also invalidate the old production. Never run `--force` to reconcile
manual changes without explicitly intending to replace them.

## Reproducible example

```bash
fx config --validate
fx csr --setup
fx csr --validate
fx csr --rtl
fx rtl --setup
fx rtl --validate
fx rtl --top --itf reg_iface
fx flist --run --itf reg_iface
fx graph --run --itf reg_iface
fx sdc --run --itf reg_iface
# Review/edit: RUN/design/rtl/interfaces/reg_iface/sdc/<top>.sdc
fx sdc --validate --itf reg_iface
fx sdc --show --itf reg_iface --json
```

## Verification and limits

Unit covers numerical Config settings and I/O coverage without fake Slang.
Integration and existing progressive Single/Multi/Ethernet E2E are wired to
the real public commands and actual RegGen/Slang. They require the installed,
pinned executable toolchain in WSL; unavailable tools are `SKIPPED/NOT_RUN`,
not a fabricated PASS. No OpenSTA validation, generated-clock synthesis, CDC/RDC policy, PDK or timing signoff is claimed. Explicit configured async clock groups are generated, not validated as signoff.
