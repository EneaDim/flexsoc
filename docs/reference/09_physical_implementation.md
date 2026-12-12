<a name="09--physical-implementation"></a>

# 🏗️ 09 — Physical implementation

[📚 Documentation](../readme.md) · [📖 Reference](readme.md)

*Floorplanning · Placement · CTS · Routing*

**🎯 At a glance.** Turn a recorded mapped netlist into a physical implementation using the native ORFS flow.

**🎓 Learning objectives.** Explain the purpose of each physical phase; distinguish placement density from utilization; diagnose a native failure and interpret extracted outputs.

## 🧭 In this chapter

- [🏗️ Engineering foundations](#engineering-foundations)
- [🏗️ Inputs, settings and operations](#inputs-settings-and-operations)
  - [Public CLI and configuration](#public-cli-and-configuration)
- [📊 Physical QoR](#physical-qor)
- [🏗️ Observable physical phases](#observable-physical-phases)
- [🩺 Interrupted-run diagnostics](#interrupted-run-diagnostics)
- [🏗️ Physical headroom and routing policy](#physical-headroom-and-routing-policy)
- [🏗️ Controlled physical experiment after PPA](#controlled-physical-experiment-after-ppa)
- [💻 Public Python contract and templates](#public-python-contract-and-templates)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **Floorplan** | Core geometry, utilization and pin/power-grid intent. |
| **Placement** | Cell locations, congestion and estimated timing. |
| **CTS** | Clock distribution, insertion delay and skew. |
| **Routing and finalization** | Wires, extracted parasitics, final netlist and layout. |
| **Independent post-IMPL analysis** | STA and other scoped checks on the final implementation, not merely a successful Make exit. |

> [!IMPORTANT]
> Each operation has its own inputs, result and acceptance boundary. Follow the actual lifecycle and inspect Evidence; the map does not imply automatic execution or qualification.

Consume the current recorded synthesis netlist and accepted timing intent.
The native ORFS flow owns floorplanning, placement, CTS, routing, extraction
and layout output. It does not silently synthesize the original RTL again.

```bash
fx impl -h
fx impl --setup --itf tlul
# Edit impl/tlul/settings.json in the workspace.
fx impl --validate --itf tlul
fx impl --run --itf tlul
fx impl --show --itf tlul
```

<a name="engineering-foundations"></a>

## 🏗️ Engineering foundations

A logical netlist describes cells and connectivity; physical implementation
assigns geometry, builds the clock network and wires the connections. The
physical path includes placement delay, estimated/routed parasitics and real
clock insertion/skew. Setup and hold are different constraints: setup limits
the late arrival of data, while hold prevents data changing too early at the
capture register.

A positive pre-placement setup slack does not guarantee
routed timing. Buffer insertion, resizing and routing can affect both area
and timing; reducing utilization may improve routability at the cost of a
larger die and longer wires.

```mermaid
flowchart TD
    S[Current mapped SYN netlist] --> I[Import mapped netlist]
    D[Accepted SDC and PDK] --> I
    C[Accepted physical settings] --> F[Floorplan and power grid]
    I --> F
    F --> P[Global and detailed placement]
    P --> K[Clock tree synthesis]
    K --> R[Global and detailed routing]
    R --> X[Finalization and extraction]
    X --> Q[Netlist SDC SPEF ODB GDS and native QoR]
    Q --> T[Independent post-IMPL STA and analyses]
```

The native `1_synth` ORFS target imports the mapped netlist supplied via
`SYNTH_NETLIST_FILES`; it does not ask FlexSoC to elaborate and synthesize the
original RTL again. Review the consumed netlist and accepted timing intent.
The first scope is a standard-cell IP; hard macros and foundry signoff require
additional physical contracts beyond this stage.

<a name="inputs-settings-and-operations"></a>

## 🏗️ Inputs, settings and operations

The scaffold selects core utilization, placement density, hold margin,
slew/capacitance margins and build jobs. Technology is inherited from the
accepted [PDK selection](08_technology_and_synthesis.md#pdk), shared with synthesis and signoff. The first target is a single standard-cell
technology without hard macros. The generated `config.mk` supplies
`SYNTH_NETLIST_FILES` and `SDC_FILE` to ORFS.

A successful native finish must produce nonempty `6_final.v`, `6_final.sdc`,
`6_final.spef`, `6_final.odb`, `6_final.gds`. See `--show --json` for actual
paths in the attempt's native `results`, `reports` and `logs` directories.
The GDS is not physical-signoff evidence.

The current attempt is a numeric directory, and the recorded accepted-input
fingerprint and external content hashes determine compatibility. A recorded
attempt can resume verified compatible native Make checkpoints.

A plain run
can replace an incompatible or unrecorded latest numeric attempt; preserve
it explicitly using `--new-attempt` before rerunning. Do not edit native
checkpoints in place. Only `--run --reuse` returns a current successful result
without invoking the physical producer.

Continue with [post-implementation Signoff](11_gate_verification_and_signoff.md#signoff).

The canonical implemented netlist is `<top>.v` in the numeric attempt. ORFS
retains its native checkpoint names and paths. Historical hash-named attempts are not deleted by the numeric attempt policy.

### Public CLI and configuration

| Option | Behavior |
|---|---|
| `--setup` | Create the stage-owned editable settings; preserve authored edits. |
| `--validate` | Validate and accept settings; no native producer execution. |
| `--run` | Require current SYN, accepted PDK, current Filelist/SDC and accepted IMPL settings; run native targets. |
| `--summary` / `--show` | Read current recorded outcome; show also reads raw latest-attempt diagnostics. |
| `--ws` | Select workspace. |
| `--itf` | Select `reg_iface`, `tlul`, `axi_lite`; default `reg_iface` before remembered preferences. |
| `--new-attempt` | Run-only; preserve current numeric attempt. |
| `--reuse` | Run-only; return current successful matching result, otherwise execute. |
| `--json` | Emit structured Result. |
| `--isolated` | Ignore remembered CLI preferences. |
| `--all` | Ignore saved scope filters for views. |
| `--rich` / `--plain` | Select presentation. |
| `--log` | Read the latest recorded command transcript for the selected scope; no native tools. |
| `-h` / `--help` | Display public help. |

Only one lifecycle action is selected, with summary as the default. The two
run policies are mutually exclusive. Native execution requires Make, Yosys,
OpenROAD and KLayout as well as a matching ORFS platform; none is installed
implicitly. `impl/<interface>/settings.json` contains exactly these current
settings (example with two jobs):

```json
{
  "core_utilization": 40,
  "place_density": 0.58,
  "hold_slack_margin": 0.05,
  "slew_margin": 30,
  "cap_margin": 30,
  "jobs": 2,
  "place_density_lb_addon": null,
  "routing_layer_adjustment": null,
  "routing_iterations": null,
  "global_padding": 0,
  "detail_padding": 0,
  "setup_slack_margin": 0,
  "cts_cluster_size": null
}
```

| Setting | Range / default | Engineering meaning |
|---|---|---|
| `core_utilization` | 1..99%, default 40 | Initial target ratio of cell area to core area. |
| `place_density` | 0.01..1, default 0.58 | Global placement density target, not measured utilization. |
| `place_density_lb_addon` | null or 0..0.99 | Optional lower-bound-based density mode instead of explicit density. |
| `hold_slack_margin` | Nonnegative finite, default 0.05 | Native hold-repair margin in platform timing units. |
| `setup_slack_margin` | Nonnegative finite, default 0 | Native setup-repair margin in platform timing units. |
| `slew_margin` | 0..100, default 30 | Native slew repair margin. |
| `cap_margin` | 0..100, default 30 | Native capacitance repair margin. |
| `jobs` | Integer 1..128 | Setup budget from `FLEXSOC_JOBS` (normally 2); effective workers bounded by CPU affinity. |
| `routing_layer_adjustment` | null or 0..0.95 | Reduce modeled routing capacity through the native hook. |
| `routing_iterations` | null or integer 1..1000 | Optional global-router congestion iteration budget. |
| `global_padding` | Integer 0..32, default 0 | Global placement padding in sites. |
| `detail_padding` | Integer 0..32, default 0 | Detailed placement padding in sites. |
| `cts_cluster_size` | null or integer 1..1024 | Optional CTS clustering override. |

A null override retains the relevant platform/native policy, except
`place_density_lb_addon: null`, which selects the explicit placement density. The legacy
six-field schema is explicitly expanded by the active parser with lower-bound
addon 0.20 and CTS cluster size 8; it retains authored geometry. New settings
use the complete current schema. Unknown fields and invalid values are rejected.
Changing accepted settings does not implicitly rerun implementation or STA.

## 🔎 Read the physical design as an experiment

When investigating congestion or timing, compare one controlled change against a preserved native attempt. The selected netlist, platform and timing intent must be known before comparing the geometry.

- Inspect the floorplan and pin distribution before attributing congestion to placement.
- Inspect placement density and clock-tree observations before interpreting routed timing.
- Inspect the final extracted view before reporting post-route metrics.

A successful earlier phase is useful diagnostic evidence but does not replace the required final artifacts.

<a name="physical-qor"></a>

## 📊 Physical QoR

`qor.json` collects native ORFS checkpoint JSON metrics from the current
attempt, including final area, utilization, timing, wirelength and routed
DRC errors when available. It retains each source metric and report path;
missing or conflicting values remain unavailable rather than becoming zero.
`fx impl --show` lists the checkpoints and coverage without executing tools.
Routing DRC metrics are not foundry-qualified DRC/LVS evidence. Post-Impl
Signoff Show compares matching current STA corner results to Post-Syn.


<a name="observable-physical-phases"></a>

## 🏗️ Observable physical phases

| Native target | Observable engineering phase |
|---|---|
| `1_synth` | Mapped-netlist import |
| `2_1_floorplan` | Die/core and initial floorplan |
| `2_2_floorplan_macro` | Macro placement boundary |
| `2_3_floorplan_tapcell` | Tapcells/endcaps |
| `2_4_floorplan_pdn` | Power distribution grid |
| `3_1_place_gp_skip_io` | Initial global placement |
| `3_2_place_iop` | I/O pin placement |
| `3_3_place_gp` | Timing-driven global placement |
| `3_4_place_resized` | Electrical repair |
| `3_5_place_dp` | Detailed placement/legalization |
| `4_1_cts` | Clock tree and timing repair |
| `5_1_grt` | Global routing and congestion |
| `5_2_route` | Detailed routing |
| `5_3_fillcell` | Filler insertion |
| `6_1_fill` | Density-fill boundary |
| `finish` | Extraction, final reports and stream-out |

Implementation invokes the pinned ORFS dependency-aware targets in order:
`1_synth` (mapped-netlist import), four floorplan phases, five placement
phases, CTS, global/detailed routing, filler insertion, density-fill stage,
and `finish` (extraction, final reports and GDS). A disabled native operation
may pass through its checkpoint; the label describes the native target, not
an assertion that a particular optimization was applied. No `do-*` forcing
recipes or additional STA runs are used. Each target has a separate driver
log in `attempts/<number>/logs/driver/` and native ORFS logs in its normal
`logs/<platform>/<top>/base/` directory.

The execution Result records target outcome, elapsed time, verified
checkpoint paths and the first failure. `REUSED` means that a checkpoint in
an already verified compatible attempt remained unchanged after Make checked
its dependencies.

A native exit of zero without the required checkpoint is
still a failure. `--show` lists the recorded phase history; JSON retains
relative native paths and full structured QoR. An abruptly interrupted,
unrecorded attempt is not a trusted resume source. Preserve existing attempts
with `--new-attempt` before retrying, including after producer changes.

<a name="interrupted-run-diagnostics"></a>

## 🩺 Interrupted-run diagnostics

`fx impl --show` also reads the latest numeric attempt's raw native logs,
including attempts interrupted before publication. `--show --json` exposes
these separately as `observed_attempt`, not in the sealed result details.
Absolute driver/native log paths, reported elapsed time and peak memory,
global routing overflow, and TritonRoute optimization iterations/violation counts are shown when present.
Missing observations remain unknown. A native completion message alone does
not establish success or a trusted resume source. No native tool is executed.
See the [ORFS tutorial](https://openroad-flow-scripts.readthedocs.io/en/latest/tutorials/FlowTutorial.html)
and [OpenROAD detailed routing](https://openroad.readthedocs.io/en/latest/main/openroad/drt/README.html)
for interpretation. Preserve the interrupted directory; diagnose before changing
physical settings or running another attempt.

<a name="physical-headroom-and-routing-policy"></a>

## 🏗️ Physical headroom and routing policy

New settings start at 40% core utilization, with explicit placement density
0.58. These are engineering starting points, not universally optimal values.
The lower utilization leaves room for clock buffers, resizing and hold repair;
actual area and utilization are measured at each checkpoint. The optional
`place_density_lb_addon` (null by default) selects the ORFS lower-bound mode
instead of the explicit density. Old six-field authored settings retain their
authored geometry, with the historical lower-bound addon and CTS clustering defaults.

An explicit routing adjustment is applied at the global-routing boundary via
a generated `PRE_GLOBAL_ROUTE_TCL` hook, preserving platform routing layers.
This override is not a waiver and never sets `-allow_congestion`. Native
routing failure and known nonzero final routing violations remain failures.
The effective settings, hook, worker count and native diagnostics are recorded.
The native JSON and logs are retained, including a failed router's congestion
table. The intermediate QoR table includes only verified completed/reused
checkpoints; it does not substitute for final extracted STA or DRC/LVS.
Changed settings or producers require a new compatible attempt; use
`--new-attempt` to preserve the existing one.

<a name="controlled-physical-experiment-after-ppa"></a>

## 🏗️ Controlled physical experiment after PPA

Use the candidate selected and verified in the [technology and synthesis
chapter](08_technology_and_synthesis.md#ppa). Select its existing workspace,
not the source or a copied report directory. Inspect post-SYN setup and
constraint results first. This is a recommended engineering preflight, not
an extra artificial producer prerequisite. Start with accepted physical settings.

```bash
fx syn --show --itf tlul --isolated
fx sta --show --stage post_syn --itf tlul --isolated
fx impl --setup --itf tlul --isolated
# Review impl/tlul/settings.json before accepting the geometry.
fx impl --validate --itf tlul --isolated
fx impl --run --itf tlul --new-attempt --isolated
fx impl --show --itf tlul --json --isolated
```

Only after a current `GENERATED` implementation result, run STA explicitly
on the implemented abstraction. Setup prepares editable settings; review and
validate them before execution.

```bash
fx sta --setup --stage post_impl --itf tlul --isolated
fx sta --validate --stage post_impl --itf tlul --isolated
fx sta --run --stage post_impl --itf tlul --new-attempt --isolated
fx sta --show --stage post_impl --itf tlul --isolated
fx signoff --show --stage post_impl --itf tlul --isolated
```

Review setup and hold across accepted corners, extracted SPEF, final
checkpoints, routing metrics and actual native log diagnostics. Use matching
post-SYN and post-IMPL corner comparisons, not unrelated historical QoR.
Known nonzero native routing overflow or final routing violations makes
implementation fail even when final files exist. Missing metrics are not zero.

If congestion persists, compare a separate attempt changing one physical
control (for example 40 to 35 percent utilization) while holding the selected
netlist and SDC fixed. If a valid design still misses setup, evaluate actual
critical paths and consider architecture/RTL changes only with an explicit
requalification plan. Never waive timing or routing checks to claim closure.

L4 also requires the remaining scoped qualification gates. A GDS, verified
native checkpoint or passing setup result alone is not L4 or foundry signoff.

<a name="public-python-contract-and-templates"></a>

## 💻 Public Python contract and templates

`ImplRequest`, `ImplResult` and `ImplTask` live in `tasks/impl/impl.py`.
Import `ImplAPI`, `ImplRequest` and `ImplResult` from `flexsoc.api.impl`.
The API invokes the existing LocalExecutor once. The Result exposes the
current technical outcome, accepted inputs, freshness, integrity and native artifacts. Shared
ASIC lifecycle helpers live in `tasks/core/asic.py`, not another producer.

`templates/impl/orfs/config.mk.j2` owns the native Make configuration and
`pre_global_route.tcl.j2` owns the optional routing hook. They are populated
from accepted physical settings, technology views, mapped netlist and SDC.
The pinned ORFS backend itself owns the native per-phase Tcl scripts. FlexSoC
does not copy or generate competing implementations of those scripts.
The task executes explicit native targets; all native scripts and generated
configuration that FlexSoC owns are kept in package templates.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why may setup slack change after clock-tree synthesis?
2. What is the trade-off between a larger core and shorter routes?
3. Which recorded inputs must match before an interrupted attempt can resume?
4. Why is a generated GDS not evidence of physical signoff?

[↑ Return to the chapter index](readme.md)
