# 📊 RTL verification results and HTML viewer

## Inspect the results

Run a scenario on the accepted structural testbench:

```bash
fx rtest --run --itf axi_lite --test smoke --seed 42
fx rtest --show
fx rtest --summary --all
```

The last explicit transport and test are remembered per workspace. For scripts
use `--isolated` and explicit options. See [CLI context](../../../workspace/cli-rendering.md).
The CLI shows the authored scenario name and actual runtime activity, rather
than an uninformative JUnit table containing the common Cocotb entry point.
The XML file is retained as a machine-readable artifact and remains required
for successful qualification of each real simulation.

## Generate and open HTML

```bash
# Selected scenario (remembered selection can also be used)
fx rtest --report --itf axi_lite --test smoke
fx rtest --report --itf axi_lite --test smoke --open

# All scenarios on the selected transport; ignore saved test filter
fx rtest --report --all --itf axi_lite
# All transports and scenarios
fx rtest --report --all
```

`--report` is an explicit producer, not an alias of `--show`. It consumes saved
execution Evidence and artifact files and never imports a scenario, compiles
RTL, or launches a simulator or coverage tool. The output is standalone HTML
with inline CSS and local JavaScript, no server, external library or internet connection:

```text
<run>/dv/rtl/functional/reports/
  axi_lite/index.html
  axi_lite/scenario-smoke.html
  all/index.html
```

The report shows result and Evidence state per transport/scenario, measured
wall and simulation time, counters, configuration, Stream Explorer (including expected/actual plots and records),
CSR Explorer, trace, simulator log, XML and links to full artifacts
and waveform. Text previews are bounded; follow the original-file link for
complete data. It includes the saved interface-wide coverage aggregate, not a
fabricated per-scenario percentage. A stale aggregate is labelled stale, and
missing coverage is labelled not recorded. Unrun cases are NOT_RUN; altered
recorded artifacts are not displayed as PASS. The HTML has its own output
Evidence; it never replaces execution Evidence or certifies L2 qualification.
The HTML is a snapshot, not a live dashboard: regenerate after new runs.

`--open` requests the system browser (uses `wslview` when available), without
claiming that a graphical browser has successfully opened. If unavailable, open
the printed HTML path manually. The raw `results.xml` can also be opened from
its link or consumed by CI. Continue using `fx rtest --wave` and Surfer/GTKWave
for interactive waveform inspection.

### Stream and CSR explorers

Expand a Stream Explorer in a recorded scenario. Select the stream record
categories (expected/actual, requested/accepted, inputs/accepted, or one
recorded category), a payload field and a transaction-index window. Values are
raw unsigned bit patterns by default. Choose signed two's-complement and set
fractional bits (for S(16,15), use 15) to interpret plots as fixed-point values.
The table retains exact unscaled integer values, including values above the
JavaScript safe-integer range; plots use approximate floating-point coordinates.
Select another field as Scatter Y for an I/Q constellation or any other paired
fields. The difference plot is actual minus reference for the selected field.

The report pairs records by ordinal; it does not rerun or replace the scoreboard.
An observed/accepted timestamp is displayed only when its matching trace payload
was recorded; expected records have no timestamp. A missing record/time is shown
as unavailable, not zero. Each file contributes at most 20,000 vectors or 100,000
trace events and 16 MiB of text; a truncated prefix is explicitly identified.
Open the original artifact links for complete data. Each page/window contains
up to 1,000 transactions. The CSR Explorer pages through actual CSR reads and
writes with timestamps, register, address, value, mask and phase. A missing or
unsealed artifact never supplies an explorer. Internal signal history is not
inferred from the model; use the recorded waveform for that purpose.

## Time and storage

`run.json` records actual metrics in a `metrics` object. `process_seconds` is
wall time spent in the combined Make subprocess. `execution_seconds` includes
postprocessing and measurement before writing the record. We do not invent a
separate compile or simulator duration when the subprocess is combined.
`simulation_time_ps` is the timestamp of the last successfully read runtime
trace event; `trace_complete` indicates whether a final event was observed.
Wall time and simulated time are independent. If the runtime never executed,
its metrics are absent (not zero).

`vectors` counts the actual records in planned, requested, accepted, expected
and observed files per interface. `scoreboard` comes from the actual runtime's
completion event: successful comparisons, failed checks, unexpected transfers,
pending expectations and completed transfers. CSR operation counts come from
the trace. These counters do not infer missing transfers from file length
alone; a failure can terminate before all expected data are consumed.

`artifact_bytes` measures each produced log, XML, FST, coverage database,
configuration, trace and vector category. `results_bytes` sums these payload
files, excluding `run.json` itself, later reports, viewer logs and cache files.
`build_bytes` measures both build-cache directories if present. Byte counts are
logical file sizes (decimal KB/MB/GB in CLI), not physical disk allocation or
peak memory. Partial failed/timeout attempts retain available metrics without
inventing simulation activity. Coverage summary records elapsed seconds and
actual payload sizes for merged database, log and annotations, excluding its own
summary JSON. Readers display those recorded measurements without recalculating
or modifying the original result.

## Coverage is explicit

`fx rtest --run --coverage` instruments a simulation, collecting a real
`coverage.dat`. `fx coverage --run` merges and annotates the recorded databases
once, using `verilator_coverage`; it never reruns scenarios. The interactive
coverage choice remains enabled until `fx rtest --run --no-coverage` or
`fx config --unset-option rtest.coverage`. The tutorial runner option
`--dv --coverage` intentionally orchestrates both operations. See [Coverage](coverage.md).

## Waveform viewer and persistent layout options

Verilator continues to produce the original `wave.fst`. In the reported WSL
configuration, Surfer 0.6.0-dev can open VCD through X11 but stalls on FST;
GTKWave opens the original FST. FlexSoC uses the installed GTKWave helper
`fst2vcd` to validate and convert recorded waveforms on demand. On Ubuntu/WSL:

```bash
sudo apt install gtkwave
command -v fst2vcd
command -v vcd2fst   # used by the real converter regression
fx rtest -h
```

After running a scenario (or reusing a CLEAN recorded run):

```bash
fx rtest --wave --itf axi_lite --test smoke --viewer surfer \
    --display-backend auto --wave-format auto --wave-view functional
fx rtest --wave   # all selection options above are remembered
fx rtest --wave --wave-view ports   # only the layout mode changes
fx rtest --wave --viewer gtkwave    # only the viewer changes
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--viewer` | `surfer` | Surfer or GTKWave |
| `--display-backend` | `auto` | X11 on WSL with DISPLAY; otherwise probe the Wayland socket, falling back to available X11 |
| `--wave-format` | `auto` | Converted VCD for Surfer, original FST for GTKWave; `fst` and `vcd` explicitly override |
| `--wave-view` | `functional` | Clocks/resets, available RTL parameters, CSR banks, functional input/output streams and other DUT ports |
| `--wave-view ports` | | All declared DUT ports found in the dump |
| `--wave-view all` | | Entire actual hierarchy; potentially expensive for large designs |
| `--wave-view empty` | | No preselected signals |
| `--wave-layout PATH` | none | Use authored JSON signal groups, or a native `.sucl` / `.gtkw` layout |

Explicit graphical backends affect only the viewer subprocess. X11 removes
`WAYLAND_DISPLAY` and `WAYLAND_SOCKET` from its environment. Wayland requires a
reachable socket and does not inherit an unpassed socket descriptor. The
selection does not modify shell startup files or WSL's global configuration.
If `DISPLAY` is set but its server is unavailable, the viewer's real startup
error is reported. `STARTED` means the process was started, not that GUI loading
has been confirmed; check its log if it fails later. No automatic simulator rerun.

The `--wave --prepare-only` action works without a graphical session or a
viewer binary. It validates the FST and produces the layout, then reports
`PREPARED`. It may be combined with `--json` for CI and diagnostics:

```bash
fx rtest --wave --prepare-only --json
fx config --show --options
fx rtest --wave --rich
```

All viewer selection options are stored separately per workspace and only
applied to `--wave`; the action and `--prepare-only` are not persistent. To
ignore preferences for a one-off command use `--isolated`, and to reset an
individual one use e.g. `fx config --unset-option rtest.wave_format`.

The original FST, JUnit, run record and execution Evidence are never rewritten
by viewer preparation. The derived files are under `results/<test>/viewer/`:

```text
wave.vcd              # validated cache, not simulation Evidence
conversion.json       # SHA-256 of source and derivative, measured conversion
conversion.log        # actual converter diagnostics
wave.sucl             # Surfer command file, with named dividers and zoom_fit
wave.gtkw             # GTKWave save file, with named signal groups
viewer.json           # effective format, layout, counts, timing, sizes, launch info
viewer-*.log          # actual graphical viewer diagnostics
```

The converter is invoked on a cache miss, with a 300 s timeout; both source
and derivative hashes must match to reuse a cache. VCD validation requires a
balanced declaration hierarchy, declared variables, positive simulation time
and actual value changes. This is a structural usability check, not a proof of
functional correctness or full equivalence of every FST value. The converter
runs for GTKWave too, because validation/discovery use the converted hierarchy;
large VCDs can cost significantly more disk space than FST. Subsequent launches
reuse the conversion while the original is unchanged. The actual hierarchy is
read from the dump, and logical Config bindings plus declared Top ports select
existing variables. Missing metadata names are listed, never invented. For
nonstandard wrappers that cannot be uniquely identified, use `all` or `empty`.

The generated `.sucl` uses Surfer's documented `--command-file`, not the
unsupported `--command`. GTKWave uses a save file and initial zoom-fit request.
Generated layouts may be regenerated on each invocation. For a personalized
layout, copy the generated file to a separate authored path (preferably outside
`results/`, since `--clean` removes generated outputs), edit it or save from the
viewer, and explicitly select it:

```bash
fx rtest --wave --viewer surfer --wave-layout ~/my-debug.sucl
fx rtest --wave                   # uses the same custom file
fx config --unset-option rtest.wave_layout
fx rtest --wave                   # restores automatic layout
```

A native layout must match the selected viewer's format; clear or replace it
when switching viewer. JSON groups are viewer-independent. FlexSoC never
overwrites the selected authored layout.

Reference: [Surfer commands](https://docs.surfer-project.org/book/commands/index.html),
[GTKWave converter](https://gtkwave.github.io/gtkwave/man/fst2vcd.1.html),
[GTKWave invocation](https://gtkwave.github.io/gtkwave/man/gtkwave.1.html).

## Authored signal groups and DSP debug examples

The optional `dv/rtl/functional/layouts/*.json` files are viewer inputs, not
RTL, scenario or simulation Evidence inputs. A JSON layout has schema version 1
and ordered groups of case-sensitive shell-style signal patterns relative to
the observed testbench wrapper (e.g. `u_dut.u_core.u_equalizer.u_datapath.tap_q*`):

```json
{
  "schema_version": 1,
  "groups": [
    {"name": "Clock and reset", "signals": ["clk_i", "rst_ni"]},
    {"name": "CMA", "signals": ["u_dut.u_core.u_equalizer.u_datapath.tap_q*"]}
  ]
}
```

The layout is resolved against VCD declarations, regardless of the simulator's
hierarchy prefix. Unmatched patterns are reported; a layout with no matches is
rejected. Signals are included once in the first matching group. The JSON file
is never overwritten. The viewer-specific derivative is written beside the
recorded result under `viewer/`. Neither an authored layout nor viewing a report
requires rerunning simulation. `--wave-layout` overrides `--wave-view` and is a
remembered viewer option. Clear it with `fx config --unset-option rtest.wave_layout`.

From the repository root, using an already qualified workspace:

```bash
export FLEXSOC_WS="$RUN_ROOT/single"
fx rtest --report --all --open
fx rtest --wave --itf axi_lite --test blind_acquisition --viewer gtkwave \
    --wave-layout "$PWD/tests/fixtures/single/dv/rtl/functional/layouts/adaptation.json"

export FLEXSOC_WS="$RUN_ROOT/multi"
fx rtest --report --itf axi_lite --test frequency_tracking --open
fx rtest --wave --itf axi_lite --test frequency_tracking --viewer surfer \
    --wave-layout "$PWD/tests/fixtures/multi/dv/rtl/functional/layouts/timing_recovery.json"
```

The Single `datapath`, `adaptation` and `control` groups focus on FIR state,
CMA updates and CSR control. The Multi `frontend`, `cdc` and `timing_recovery`
groups focus on sample transport, FIFO boundaries and the Gardner/PI/NCO loop.
Use `--prepare-only --json` first to inspect selected and missing signal names
without a graphical viewer. Actual Verilator dump availability controls which
array elements and internal signals can be viewed. The same layout can be
selected from the repository even when an older run predates authored layouts.

## Verification Explorer review controls

The HTML report provides a responsive dark/light theme, execution-matrix filters
by scenario/interface and outcome, and navigation to the Source Browser and
built-in Guide. The source previews are **current authored source**, not an
archive of the exact source of every recorded attempt. Check each execution's
Evidence before interpreting historical measurements. The existing Stream and
CSR Explorers, original waveform links, and interface-wide coverage remain
available. Use `fx mtest --report --open` for the corresponding numerical review.
See [Model Verification Explorer](../../model/results_explorer.md) for the common
review methodology, fixed-point interpretation, and the DSP walkthroughs.

Measured acceptance criteria are shown in the scenario report when its sealed
`control.jsonl` contains `measurement` events. The table groups each metric
and authored bounds, shows the observed range and out-of-bound count, and
reports truncation. It never replaces the simulation scoreboard or invents
metrics for previous runs.

### Functional result ownership

`RTLVerification` reads existing scenarios and sealed results. `Simulator`
executes one explicitly requested attempt and measures native artifacts;
`RTLTestsTask` owns acceptance and publication. `RTLVerificationReport` renders
the offline FlexSoC explorer independently of execution. Missing, stale or
failed results are not repaired by rendering a report. IP and SoC use the same
components. See [Execution ownership](../../../architecture/execution.md).
