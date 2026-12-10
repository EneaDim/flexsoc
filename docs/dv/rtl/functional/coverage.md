# 📊 RTL coverage (Verilator)

RTL coverage is recorded while running a **Cocotb testbench running on Verilator**. The coverage
command **does not run tests**: it merges and reports the database files produced
by prior successful, instrumented `fx rtest` runs.

```sh
fx config --itf reg_iface
fx rtest --validate
fx flist --run
fx graph --run
fx tb --setup
fx tb --validate
fx rtest --run --test smoke --coverage
fx coverage --run
fx coverage --summary
fx coverage --show
fx coverage --validate
```

Repeat `fx rtest --run --coverage` for each scenario and run `fx coverage --run`
once to merge current databases. Instrumentation is a remembered RTL Tests option in interactive use.
`fx rtest --run --no-coverage` disables it explicitly and remembers that change.
An isolated invocation without `--coverage` does not instrument the DUT.
The fixture runner `--dv --coverage` explicitly runs both instrumentation and
aggregation; there is no hidden CoverageTask call inside RTLTestsTask.

`--summary` and `--show` present the recorded coverage by point type, with
coverage restricted to the DUT by default. For detailed per-file output and
uncovered points use `--debug` with optional `--type`, `--scope dut|tb|other|all` and
`--uncovered`, for example:

```sh
fx coverage --debug --type toggle --itf reg_iface
fx coverage --debug --scope tb --itf reg_iface
fx coverage --debug --uncovered --itf reg_iface
```

Types depend on actual Verilator output. This is measured code/point coverage,
not a count of tests passed. Branch, expression and FSM metrics are only
available when the simulator records those point types; absent types are not
reported as zero. DUT classification uses the active RTL filelist first, including DUT headers.
Authored TB files are classified using the TB source inventory. A unique
matching source path or basename identifies ownership. Ambiguous or unresolved
paths are reported as `other`, never guessed. AXI Full uses the same stage for
SoC workspaces. Schema 3 stores each point once; readers reconstruct uncovered
DUT points from zero hit counts. Existing schema 2 reports remain readable.
`--debug --scope` and `--debug --type` recompute the summary from selected points.
This is file ownership, not hierarchy-level instance attribution. `--validate` checks recorded SHA-256 evidence
without rerunning or updating it. An RTL or scenario-input change requires
rerunning instrumented tests, then merging again.

## Recorded database provenance

Each instrumented test writes `coverage.dat` beside `run.json` in
`dv/rtl/functional/interfaces/<itf>/results/<test>/`. Only successful,
nonempty databases with current, verified execution Evidence are eligible.
An ordinary rerun removes its previous database; changed or missing inputs
invalidate the measured data. No second per-test coverage manifest exists.

`verilator_coverage` merges and annotates the selected databases. The output
`dv/rtl/functional/coverage/<itf>/` contains `merged.dat`, `annotated/`,
`summary.json` and `coverage.log`. The shared Evidence stage
`dv/rtl/coverage/<itf>` seals these artifacts and their execution inputs.
The report becomes stale if those inputs or the eligible scenario set changes.
`--validate`, `--summary` and `--show` are read-only; they never rerun a tool.
An invalid or stale report is not a coverage qualification. Native failures
retain diagnostics and are not reported as PASS.

Terminal progress names the two actual subprocess operations `Coverage / Merge
databases` and `Coverage / Annotate sources`. Measured point counts and
percentages use the shared CLI theme and proportional bars on a color terminal;
plain output retains exact counts and percentages. The summary shows aggregation
result, freshness, integrity, included scenario count, measured duration and
storage separately, followed by included (and excluded stale) scenario lists.
An aggregation PASS is not coverage closure: no target is inferred or enforced.
JSON output and the technical coverage data are unchanged. See [RTL results](results.md) and [CLI context](../../../workspace/cli-rendering.md).
