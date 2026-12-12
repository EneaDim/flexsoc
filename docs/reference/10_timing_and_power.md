<a name="timing-and-power"></a>

# ⏱️ Timing and power

[📚 Documentation](../readme.md) · [📖 Reference](readme.md)

*STA · Power Estimate · Power Analysis · Fusion*

**🎯 At a glance.** Measure timing and power against a selected netlist, technology and workload context.

**🎓 Learning objectives.** Read setup/hold slack, understand switching activity assumptions, compare probability-based and workload-based power, and avoid double counting in correlated analysis.

## 🧭 In this chapter

- [⏱️ Independent analysis lifecycle](#independent-analysis-lifecycle)
- [📊 Timing engineering before optimization](#timing-engineering-before-optimization)
- [⏱️ STA](#sta)
- [📊 Power Estimate](#power-estimate)
- [📊 Power Analysis](#power-analysis)
- [⏱️ Fusion](#fusion)
- [📊 Controlled Single Clock timing investigation](#controlled-single-clock-timing-investigation)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **STA** | Timing checks against constraints, cell arcs and parasitics. |
| **Power Estimate** | Probability-based activity assumptions. |
| **Power Analysis** | Activity from the selected gate simulation workload. |
| **Fusion** | Correlated timing and power observations on compatible identities. |

> [!IMPORTANT]
> Each operation has its own inputs, result and acceptance boundary. Follow the actual lifecycle and inspect Evidence; the map does not imply automatic execution or qualification.

<a name="independent-analysis-lifecycle"></a>

## ⏱️ Independent analysis lifecycle

```mermaid
flowchart LR
    S[Current SYN] --> M[Selected netlist context]
    I[Current IMPL if post_impl] --> M
    P[Accepted PDK and RTL closure] --> M
    M --> T[STA]
    M --> E[Power Estimate]
    M --> G[GLS workload]
    G --> A[Power Analysis]
    T --> F[Fusion]
    A --> F
```

All six concrete producers require current SYN, accepted technology, RTL
closure and their own accepted settings. `post_impl` additionally requires
current IMPL; its netlist, final SDC and SPEF are used instead of the mapped
context. No command silently executes another producer. A generated result
is not necessarily a passing technical result or a qualified design.

| Option | Contract |
| --- | --- |
| `--setup` | Create missing settings without replacing authored edits. |
| `--validate` | Accept the current settings; does not execute analysis. |
| `--run` | Execute the selected producer; may replace the current numeric attempt. |
| `--new-attempt` | Preserve the previous numeric attempt. |
| `--reuse` | Reuse only a matching CLEAN/VERIFIED execution with status PASS, GENERATED or REVIEW; otherwise execute. REVIEW is not PASS. |
| `--summary`, `--show` | Default summary or detailed recorded observations; no native execution. |
| `--ws PATH` | Select one workspace; otherwise use the current workspace context. |
| `--itf` | reg_iface, tlul or axi_lite; declared default reg_iface. |
| `--stage` | post_syn or post_impl; declared default post_syn. |
| `--test` | Only GLS, Power Analysis, Fusion and Signoff: authored Scenario name, default smoke. |
| `--json`, `--plain`, `--rich` | Output selection; same technical outcome. |
| `--isolated` | Ignore remembered CLI preferences; does not isolate artifacts. |
| `--all` | Ignore saved scope filters for views/reports. |
| `--log` | Inspect recorded command transcript for the selected context. |
| `--help` | Public command help. |

STA, Power Estimate, Power Analysis and Fusion also support `--report` and
`--view`, with `--report-output PATH` for a new independent output directory.
They render existing observations, not new EDA results. GLS and EQY do not
expose these HTML actions. Signoff is read-only and has no producer actions.

Settings live at `RUN/signoff/<stage>/<itf>/<analysis>/settings.json`, adding
`<test>/` before settings for GLS, Power Analysis and Fusion. Numeric attempts
are under `attempts/`. The owning task records execution Evidence separately
from accepted settings, with actual source, external tool and technology
fingerprints. A new accepted setting or upstream change may make existing
results stale. Preserve important results in a separate workspace rather than
assuming a retained attempt is still the current Evidence.

The typed concrete API invokes the existing LocalExecutor once. Tasks under
`src/flexsoc/tasks/signoff/` own technical work; `common.py` owns shared
analysis input resolution, reuse and recording; `opensta.py` and `power.py`
share native context and parsing. The CLI renders the structured Result.

<a name="timing-engineering-before-optimization"></a>

## 📊 Timing engineering before optimization

For a same-clock register-to-register path, the setup budget is approximately
`Tperiod - Tsetup - uncertainty + capture_clock_arrival - launch_clock_arrival`.
Clock-to-Q and combinational cell/interconnect delay consume that budget.
Setup slack is required arrival minus actual arrival. Hold checks the minimum
delay against the capture hold requirement; increasing the period does not
normally repair a same-edge hold violation. Real STA includes edge selection,
clock latency, derating and exception semantics; inspect native reports rather
than using this simplified equation as a timing engine.

WNS is worst negative slack (zero if there is no negative slack); TNS is the
sum of violating endpoint slacks. Neither is the worst positive slack. Review
constraint completeness before interpreting timing.

An unconstrained path is
not evidence of a passing path. For a clock of 20 ns the nominal frequency is
50 MHz, but a negative setup slack is still a failure at that requirement.

Power has internal, switching and leakage components. The approximation
`P_switching = alpha * C * V^2 * f` illustrates the effect of activity,
capacitance, voltage and frequency; actual Liberty tables and OpenSTA
annotation govern reported power. Dynamic power is internal plus switching.
Vectorless estimates and average workload activity are different observations.

## 🧮 Interpret a timing observation

For an illustrative setup check with required arrival at 10 ns and actual arrival at 10.3 ns, setup slack is −0.3 ns. If the required arrival is unchanged and the observed arrival improves to 9.8 ns, slack becomes +0.2 ns.

These are teaching values, not a FlexSoC run. A real report must retain the launch/capture clocks, path, corner and constraint context. Hold checks use their own early-arrival requirement and must be inspected separately.

<a name="sta"></a>

## ⏱️ STA

The [common lifecycle](#independent-analysis-lifecycle) applies to both mapped and routed netlists.
The concrete `StaTask` owns timing settings and corner execution; shared OpenSTA
context and native script invocation are not separate public tasks.

### Static timing analysis and QoR

STA reads the accepted SDC generated from the Slang structural Graph and
configuration, not a second independently inferred set of clocks or resets.
Review authored clock relationships, generated clocks, reset exceptions and
I/O constraints before accepting the SDC.

A timing exception is not a CDC/RDC
waiver. Post-synthesis uses ideal clocks and no extracted interconnect;
post-implementation uses propagated clocks and the final extracted SPEF.
The parasitic annotation report is retained for review; a report alone does
not certify complete extraction coverage.

Each catalogue and explicitly accepted extra STA corner runs setup and hold
in one sequential OpenSTA process. IHP covers typical, slow and fast even
if mapping/physical optimization selects only typical.

SKY130 uses its
typical ORFS Liberty plus any accepted additional views from the PDK selection.
Every timing view is analyzed for both delay senses. This is multi-corner analysis of one accepted mode,
not full multi-mode/multi-RC closure.

```json
{"path_limit": 10, "sdf": false}
```

`path_limit` is the maximum detailed paths per group (1–1000); one path per
endpoint is exported. Worst paths include positive slack. Global worst slack,
WNS, TNS and violating endpoint counts are obtained from the native engine,
not inferred from the bounded report. Counts are per corner, not summed
across corners. Missing constrained paths have no meaningful worst slack
and require review. Core constraint errors fail; additional setup diagnostics
require review, except for a complete verbose diagnostic listing only reset
ports explicitly declared in Config and documented as exempt from data I/O
delay in the accepted SDC. No additional settings or Graph run are needed.
Manual SDC without matching intent notes retains normal review. The native
warning and return status are preserved; the effective constraint review is
ADVISORY when only those ports are reported. Any additional, unknown or
incomplete diagnostic remains REVIEW. This policy neither modifies SDC nor
waives recovery/removal or core constraint checks. Reset release timing must
be established separately.
Setup violations fail at both stages. Post-synthesis hold
violations are reported as ADVISORY with their signed slack and endpoint
counts intact. Measured advisory hold violations do not lower the overall STA
status when all other checks pass. Missing constrained paths, additional
constraint diagnostics and electrical findings retain their existing policy.
Post-implementation hold violations fail. Electrical violations require review before implementation
and fail after implementation. Recovery/removal, clock gating, pulse width
and minimum period diagnostics are reported for inspection; dedicated gating
policies for those checks remain to be completed.

```text
sta/attempts/0001/
  qor.json
  summary.rpt
  typical/
    sta.tcl
    sta.log
    qor.json
    metrics.rpt
    setup.rpt
    hold.rpt
    setup_paths.json
    hold_paths.json
    checks.rpt
    clocks.rpt
    electrical.rpt
```

`--show` displays the corner QoR and recorded worst paths and references the
rendered script and reports. The native JSON preserves detailed pin and cell
identities (time in seconds); normalized QoR reports time in ns. Read the
script with `less` or a text editor. No tool is executed by `--show`. Set
`sdf: true` and validate to request SDF. Back-annotation is not implemented.

#### Compact critical paths

`--summary` reports global timing metrics; `--show` additionally displays the
bounded worst data paths with arrival, required time, slack, clock pair and
number of distinct intermediate data-path instances. This count excludes the
launch/capture instances and does not imply a count of all possible paths or
combinational gates (e.g. latches may be present). Native JSON timings have
native report precision. Optional missing detail is shown as unavailable.
`summary.rpt` also retains concise path lines; the original `setup.rpt`,
`hold.rpt` and native JSON are preserved unchanged for pin-level debugging.

For post-synthesis, exact scalar mapped pin connections can resolve multiple
visible Yosys net aliases. These are mapped-net identities, not guaranteed
original RTL source names. The native path net is also retained.

No heuristic
hierarchical or post-route source mapping is attempted. The show view reads
recorded data only; rerun STA after updating the producer to populate the new
fields. Stale results must not be used for qualification.

<a name="power-estimate"></a>

## 📊 Power Estimate

Use `fx power_estimate --stage post_syn --itf tlul` with the explicit
`--setup`, `--validate`, `--run` and read-only `--show` actions from the
[common lifecycle](#independent-analysis-lifecycle). Post-implementation consumes the routed
netlist, final constraints and SPEF. `PowerEstimateTask` owns the authored
`activity` and `duty` assumptions (default 0.1 and 0.5). It renders the
`power_estimate.tcl.j2` body with the common OpenSTA context. Power is reported
in watts as internal, switching, dynamic, leakage and total. This is a
vectorless estimate, not a workload measurement or power-budget acceptance.
Native `analysis.tcl`, `sta.log`, `power.rpt` and `qor.json` remain available.

For exact mapped-instance attribution, set the optional Boolean
`instance_power` to `true` before validation. Its default is `false`; old
settings containing only `activity` and `duty` remain valid. The analysis
records `instance_power.rpt` and its parsed row count when enabled. Signed
Liberty internal-energy corrections are retained. The report is still
vectorless and does not establish workload or hierarchical RTL power.

```json
{"activity": 0.1, "duty": 0.5, "instance_power": false}
```

Activity and duty are finite numbers in [0, 1]; instance_power is Boolean.

<a name="power-analysis"></a>

## 📊 Power Analysis

`PowerAnalysisTask` requires a current passing GLS workload in the selected
netlist context. Use the [common lifecycle](#independent-analysis-lifecycle) with
`fx power_analysis --stage post_syn --itf tlul --test smoke`. It renders
activity annotation and power reporting templates; the common OpenSTA code
performs native execution. The measured native annotated/unannotated pin
counts and percentage are recorded; propagated activity is not equivalent to
directly annotated activity. Leaf-instance power is retained in bounded
batches. This is static average power, not a transient power waveform.
The trace-window energy estimate is average power times actual VCD duration.

#### Signed instance-power terms

Preserve finite signed internal-power contributions from the Liberty model.
Negative instance totals are explicitly counted and flagged for model review,
not clipped. Switching and leakage must remain nonnegative and nonfinite rows
are rejected with the offending values. The design-level total remains subject
to the existing nonnegative power checks. A generated power report is not a
power-budget or model-qualification decision.

#### Trace declaration diagnostics

`fx power_analysis --show` also reads the VCD header referenced by the
recorded native power report. It counts declarations at and below the recorded
DUT scope, unique value identifiers (aliases share identifiers), and exact
leaf-instance scope matches against the native instance-power report. These
counts are not pin annotation coverage, and do not establish activity accuracy.
No waveform is rewritten and no missing activity is fabricated.

Verilator 5.050 normally omits underscore-prefixed signals and modules unless
`--trace-underscore` is requested. This is relevant to Yosys-generated cell
names such as `_41099_`. Inspect existing traces before changing trace options;
expanded tracing can substantially increase native compilation and trace size.
See the [pinned Verilator 5.050 argument reference](https://github.com/verilator/verilator/blob/v5.050/docs/guide/exe_verilator.rst)
and [OpenSTA command documentation](https://opensta.readthedocs.io/en/latest/Commands/).
A controlled comparison with expanded tracing is a separate native experiment.

The generated gate VCD harness requests underscore tracing (see the [GLS reference](11_gate_verification_and_signoff.md#gate-activity-tracing)). Compare actual annotation
counts with the previous workload, not declaration counts alone. Signed
negative internal/total instance terms are retained; they are not fixed by
tracing, and their Liberty/model provenance requires separate investigation.

The authored settings object has no additional fields:

```json
{}
```

<a name="fusion"></a>

## ⏱️ Fusion

`FusionTask` consumes current constrained STA and workload Power Analysis
at the same setup corner, stage, technology and design context. The
[common lifecycle](#independent-analysis-lifecycle) applies to `fx fusion --stage post_syn
--itf tlul --test smoke`. It joins sealed native path JSON to measured
leaf-instance power by exact instance identity. It retains unmatched instance
names and unique matched power; it never sums overlapping paths into total
design power. The result covers the bounded reported paths, not all endpoints.
No external tool or Tcl script belongs to Fusion; the correlation is Python
work using recorded inputs. Missing or stale upstream results block it.

The authored settings object has no additional fields:

```json
{}
```

<a name="controlled-single-clock-timing-investigation"></a>

## 📊 Controlled Single Clock timing investigation

Continue from the [selected synthesis candidate](08_technology_and_synthesis.md#ppa)
using its actual workspace. The following assumes current accepted inputs and
SYN for TL-UL. It does not choose or promote a candidate for you.

```bash
fx sta --setup --stage post_syn --itf tlul --isolated
fx sta --validate --stage post_syn --itf tlul --isolated
fx sta --run --stage post_syn --itf tlul --new-attempt --isolated
fx sta --show --stage post_syn --itf tlul --json --isolated
fx sta --show --stage post_syn --itf tlul --log --isolated
```

A failing run is diagnostic evidence; inspect the reports even on a nonzero
exit. First examine clocks, reset exceptions, I/O delay, missing constraints
and electrical violations. Then examine the worst setup paths for each
accepted corner: launch/capture endpoints, actual arrival, required arrival,
slack and the intermediate cells. Compare profiles at fixed RTL, parameters,
PDK, SDC and toolchain.

A faster ABC target is useful only if measured STA
improves. Do not relax the 20 ns requirement or introduce false/multicycle
paths just to make STA pass. If mapping cannot meet timing, locate the RTL
logic behind the mapped paths and consider pipelining, arithmetic restructuring
or fanout reduction. A pipeline change may alter latency and requires new
functional and applicable formal verification.

For a current mapped candidate, run independent vectorless estimation:

```bash
fx power_estimate --setup --stage post_syn --itf tlul --isolated
fx power_estimate --validate --stage post_syn --itf tlul --isolated
fx power_estimate --run --stage post_syn --itf tlul --isolated
fx power_estimate --show --stage post_syn --itf tlul --isolated
```

After a current passing GLS workload named smoke in the same context:

```bash
fx power_analysis --setup --stage post_syn --itf tlul --test smoke --isolated
fx power_analysis --validate --stage post_syn --itf tlul --test smoke --isolated
fx power_analysis --run --stage post_syn --itf tlul --test smoke --isolated
fx power_analysis --show --stage post_syn --itf tlul --test smoke --isolated
fx fusion --setup --stage post_syn --itf tlul --test smoke --isolated
fx fusion --validate --stage post_syn --itf tlul --test smoke --isolated
fx fusion --run --stage post_syn --itf tlul --test smoke --isolated
fx fusion --show --stage post_syn --itf tlul --test smoke --isolated
```

Fusion uses the setup-corner bounded paths, can correlate constrained timing
with violations, and requires at least one exact instance match. It reports
unique matched instances, match percentage, unique matched power and the
highest ten instance totals. Summing overlapping path totals would double
count cells.

An average workload power multiplied by the measured VCD duration
estimates window energy, not energy per operation unless completed operations
are independently counted. Positive annotation is required by the parser;
there is no universal annotation percentage or power budget that establishes
qualification. Review unannotated pins and signed instance totals.

Repeat with post_impl only after successful current implementation; use the
same workload and corner when comparing models. This is a controlled native
exercise, not a reported timing or power closure result.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why does improving setup slack not establish hold closure?
2. What assumptions distinguish a vectorless estimate from VCD-based analysis?
3. How would you detect unmatched activity or incomparable timing corners?
4. Why must path-correlated power not be summed as if every path owned disjoint cells?

[↑ Return to the chapter index](readme.md)
