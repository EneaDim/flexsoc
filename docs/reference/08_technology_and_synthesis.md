<a name="08--technology-synthesis-and-ppa-exploration"></a>

# 🏭 08 — Technology, synthesis and PPA exploration

[📚 Documentation](../readme.md) · [📖 Reference](readme.md)

*Technology views · Logical synthesis · PPA*

**🎯 At a glance.** Understand how technology selection and mapping change the implementation without changing its intended behavior.

**🎓 Learning objectives.** Distinguish logical and physical library views; interpret mapped QoR and timing constraints; design a fair multi-candidate experiment.

## 🧭 In this chapter

- [🏭 PDK](#pdk)
  - [Engineering meaning of the technology views](#engineering-meaning-of-the-technology-views)
  - [Public actions and options](#public-actions-and-options)
  - [Locate the installation](#locate-the-installation)
  - [Acquire and discover additional technology distributions](#acquire-and-discover-additional-technology-distributions)
  - [Select, validate and inspect](#select-validate-and-inspect)
  - [Migrate a workspace created before centralized PDK selection](#migrate-a-workspace-created-before-centralized-pdk-selection)
- [🏭 SYN](#syn)
  - [Synthesis theory and actual execution](#synthesis-theory-and-actual-execution)
  - [Mapped QoR](#mapped-qor)
  - [Timing exploration](#timing-exploration)
  - [Public Python contract and templates](#public-python-contract-and-templates)
  - [ABC optimization recipes](#abc-optimization-recipes)
- [🏭 PPA](#ppa)
  - [Experiment contract](#experiment-contract)
  - [Controlled Single Clock DSP exercise](#controlled-single-clock-dsp-exercise)
  - [Public options](#public-options)
  - [Extending activity scenarios](#extending-activity-scenarios)
  - [Handoff](#handoff)
  - [Troubleshooting setup timing before changing RTL](#troubleshooting-setup-timing-before-changing-rtl)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **PDK / technology** | Choose compatible logical, physical and timing views; record the selected corner. |
| **SYN / mapping** | Inspect the accepted RTL and SDC, mapped netlist and native QoR. |
| **PPA / exploration** | Compare feasible candidates using a fixed experiment contract; retain the selected native attempt. |

> [!IMPORTANT]
> Each operation has its own inputs, result and acceptance boundary. Follow the actual lifecycle and inspect Evidence; the map does not imply automatic execution or qualification.

Technology selection, logical synthesis and controlled mapping experiments
turn an accepted RTL design into independently measurable mapped candidates.
Use the [RTL reference](04_rtl_design.md) for accepted Filelist and SDC intent,
the [lifecycle reference](01_lifecycle_and_evidence.md) for Evidence semantics,
and [physical implementation](09_physical_implementation.md) after selection.
None of these operations implies L2, L3 or L4 qualification.

```mermaid
flowchart LR
    T[PDK selection and acceptance] --> S[SYN]
    R[Current RTL and accepted SDC] --> S
    S --> Q[Independent STA and power]
    Q --> C[Candidate review]
    C --> I[Physical implementation]
```

<a name="pdk"></a>

## 🏭 PDK

Select one digital technology for the ASIC stages. RTL and its verification
remain independent of PDK installation. No synthesis, implementation or
signoff command installs technology files implicitly.

### Engineering meaning of the technology views

A standard-cell library describes a finite set of characterized gates, sequential
cells and physical implementations. Liberty supplies Boolean functions, pin
capacitance, timing arcs, slew/load-dependent delay tables, leakage and internal
power. LEF supplies abstract cell geometry, pin access and routing obstructions;
GDS supplies layout geometries; RC extraction views describe interconnect.

These are complementary views, not interchangeable files. Mapping needs a
consistent logical library; routing and extraction need a matching physical
platform. A PVT corner denotes a characterized process, voltage and temperature
condition, not a simulator parameter that changes the design logic.

```mermaid
flowchart LR
    C[Authored technology settings] --> V[PDK validation]
    L[Liberty mapping and timing views] --> V
    P[LEF GDS RC and ORFS flow] --> V
    V --> E[Accepted PDK and views inventory]
    E --> S[SYN mapping]
    E --> T[STA and power]
    E --> I[Physical implementation]
    E --> G[GLS cell models]
```

The selected technology is workspace-wide. Synthesis and implementation do not
own alternative copies of its library names or corner settings. A PDK `ACCEPTED`
result checks the selection and content identity; it is not cell characterization,
functional equivalence, routing closure or foundry DRC/LVS.

### Public actions and options

| Action | Contract |
|---|---|
| `--list` | List catalogue entries and local availability; no workspace required. |
| `--show --name NAME` | Inspect catalogue details, standard-cell identities and installed revisions. |
| `--revisions --name NAME` | Explicit remote Ciel version or Git tag discovery. |
| `--fetch --name NAME --revision COMMIT` | Acquire an exact version through a supported provider; no EDA build. |
| `--views --name NAME --revision COMMIT` | Inventory an installed Ciel or Git revision without downloading. |
| `--setup [--name NAME]` | Create `pdk/settings.json` in an initialized workspace; preserve existing selection. |
| `--validate` | Validate settings and required views; publish acceptance and `pdk/views.json`. |
| `--summary` / `--show` | Inspect workspace acceptance and external freshness without regeneration. Summary is the default. |

Select at most one action. `--name` is a catalogue choice, not a library path.
`--provider` accepts `orfs`, `ciel` or `git`; support depends on the selected
operation and technology. Fetch defaults to ORFS; revisions/views default to
Ciel. `--revision` is allowed only with fetch/views, and the native acquisition
requires a full lowercase 40-character commit. `--ws` selects the workspace;
`--json` returns `PDKResult`. `-h` / `--help` describes the command. The common
`--isolated` option disables remembered CLI preferences; it does not isolate a
technology installation. `--all` ignores saved scope filters for views;
`--rich` / `--plain` choose presentation, and `--log` reads an existing
command transcript for the selected scope (when available). Inspect `status`, `freshness`, `integrity` and
`details`, not only the command's exit code.

| Provider | Supported catalogue families | Operations |
|---|---|---|
| ORFS | Nangate45, SKY130, IHP with configured digital views | Exact source fetch to a new `ORFS_ROOT`; catalogue inspection uses the installed platform. |
| Ciel | SKY130, GF180MCU, IHP | Remote revisions, exact fetch and installed views. |
| Git | IHP, ASAP7 | Remote tags, exact source fetch and installed views. |

Acquiring GF180MCU or ASAP7 sources does not implement their digital mapping
contract. No producer implicitly downloads or activates a technology revision.

### Locate the installation

Set `ORFS_ROOT` to an existing OpenROAD-flow-scripts installation containing
`flow/Makefile` and the selected `flow/platforms/<platform>` directory.
The deployment image already sets this variable; on a host, use its actual
installation path. For example, on WSL:

```bash
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
fx pdk --list
fx pdk --show --name nangate45
```

Optional authored functional cell models can be selected by root-relative
references such as `PDK_ROOT:models/cells.v` or `ORFS_ROOT:flow/platforms/.../cells.v`.
Set `PDK_ROOT` for external PDK installs, discovery or `PDK_ROOT:` references. Absolute filenames,
relative traversal and unknown corner names are rejected. Tool executables
are resolved via PATH, independently of PDK location.

| PDK | ORFS platform | Configured Liberty corners | Status |
| --- | --- | --- | --- |
| `nangate45` | nangate45 | typical | Academic reference; availability is not qualification |
| `sky130` | sky130hd | typical | Open PDK preview; availability is not qualification |
| `ihp-sg13g2` | ihp-sg13g2 | typical, slow, fast | Open PDK preview; availability is not qualification |
| `gf180mcu` | gf180 | none | Catalogue only; multi-library mapping not ported |
| `asap7` | asap7 | none | Catalogue only; predictive technology |

Catalogue availability means required default views exist, not qualification.
The configured paths and standard-cell identities follow the ORFS platform
configuration at the revision pinned in `deploy/runtime.lock`. No guessed
corner or silent typical substitution is permitted.

To fetch an ORFS source/platform bundle into a **new** installation, use a
full commit. This does not build tools or install a separate foundry/Ciel PDK.
Never fetch over an existing installation. For example:

```bash
# Only when a new source installation is required:
export ORFS_ROOT="$HOME/flexsoc-orfs-source"
fx pdk --fetch --name nangate45 --revision 6101364b2d7909dd797e1e3e7f80695401cfa4e4
```

The fetch verifies the exact checked-out commit and required views before
publishing the directory. Host tools and their own version pins remain the
responsibility of the toolchain installation.

### Acquire and discover additional technology distributions

An ORFS platform is a curated implementation view, not the complete PDK.
The separately installed PDK may contain many more Liberty corners, transistor
models, verification decks and physical views. The existing pinned Ciel 2.6.1
(from `uv.lock`) can fetch SKY130, IHP SG13G2 and GF180MCU.

Fetch requests all
available libraries for the explicitly selected build, without changing Ciel's
active aliases. Source-only exact Git checkouts are available for IHP and ASAP7.
Git acquisition does not build the PDK or initialize submodules. Inspect the
actual available files; a source checkout does not imply usable digital views.

```bash
export PDK_ROOT="$HOME/flexsoc-pdks"
fx pdk --revisions --name sky130 --provider ciel
read -r -p 'Exact SKY130 Ciel commit: ' SKY130_REV
fx pdk --fetch --name sky130 --provider ciel --revision "$SKY130_REV"
fx pdk --views --name sky130 --provider ciel --revision "$SKY130_REV"

fx pdk --revisions --name ihp-sg13g2 --provider ciel
read -r -p 'Exact IHP Ciel commit: ' IHP_REV
fx pdk --fetch --name ihp-sg13g2 --provider ciel --revision "$IHP_REV"
fx pdk --views --name ihp-sg13g2 --provider ciel --revision "$IHP_REV"
```

`--revisions` is the explicit remote query. `--list` and `--show --name NAME`
inspect local availability. `--views` is read-only, listing Liberty references
and counts of other view kinds; `--json` includes the full discovered inventory.
Ciel paths include `ciel/<family>/versions/<revision>/...`; exact Git checkouts
live under `git/<name>/<revision>/`. Multiple revisions can coexist. No
implicit latest release selection, network access, activation or deletion occurs
when accepting PDK settings. Full distributions can consume substantial disk
space. Git tags are discovery references, not accepted commit arguments.

#### Additional STA corners

Select only actual compatible standard-cell Liberty files discovered above.
In `pdk/settings.json`, `extra_sta_corners` maps a new descriptive corner name
to the exact `PDK_ROOT:` (or `ORFS_ROOT:`) Liberty reference. Existing settings
without this optional field have no additional views. Copy a real path from
`--views --json`; do not use mutable Ciel aliases. Compressed `.lib.gz` is
supported for the extra timing view. For example, edit the object by adding
an actual `ss_...` or `ff_...` key with a discovered file reference, then run:

```bash
fx pdk --validate
fx pdk --show --json
```

Validation checks that all mapping-library cells have matching signal pin
names/directions in each extra Liberty, and seals the actual file bytes in
PDK Evidence. This is a conservative structural check, not characterization,
functional equivalence, or a full physical library compatibility proof. The
native timing engine must also link the actual mapped/implemented netlist.

The original ORFS corner names cannot be overridden. Additional STA corners
are not passed into the ORFS physical configuration; physical and RC corners
need a coherent technology-specific platform contract before use. GF180 and
ASAP7 source downloads do not enable their unported mapping platforms.

#### Container use

The existing toolchain image carries the pinned ORFS `flow` tree, including
its SKY130 and IHP digital platforms. A separate writable, persistent PDK
volume allows users to add complete PDK distributions without rebuilding
native EDA tools:

```bash
IMAGE=$(bash deploy/scripts/image.sh resolve)
docker run --rm -it -v "$PWD:/workspace" \
    -v flexsoc-pdks:/pdks -e PDK_ROOT=/pdks "$IMAGE" bash
# In the container:
cd /workspace
uv sync --locked
fx pdk --list
```

Use the explicit acquisition commands above inside the container. A complete
preloaded Ciel image layer with chosen verified revisions is a separate
deployment concern; this stage does not change or publish the image.

### Select, validate and inspect

In an initialized workspace:

```bash
fx pdk -h
fx pdk --setup --name nangate45
fx pdk --validate
fx pdk --summary
fx pdk --show --json
```

`pdk/settings.json` is authored. Setup preserves it. Example:

```json
{
  "pdk": "nangate45",
  "library": "NangateOpenCellLibrary",
  "mapping_corner": "typical",
  "setup_corner": "typical",
  "hold_corner": "typical",
  "cell_models": [],
  "extra_sta_corners": {}
}
```

| Setting | Default and validation |
|---|---|
| `pdk` | `nangate45` if setup omits a selection; one configured digital platform. |
| `library` | Exact catalogue library; NangateOpenCellLibrary, sky130_fd_sc_hd or sg13g2_stdcell. |
| `mapping_corner` | `typical` for each implemented catalogue platform. |
| `setup_corner` | `slow` for IHP, otherwise `typical`. |
| `hold_corner` | `fast` for IHP, otherwise `typical`. |
| `cell_models` | `[]`; distinct root-relative `.v`/`.sv` references when explicit models are needed. |
| `extra_sta_corners` | `{}`; optional distinct names matching `[A-Za-z0-9_][A-Za-z0-9_.-]*`, with distinct compatible root-relative Liberty references. |

Unknown settings and unsupported corner names are rejected. The catalogue owns
the technology-specific driving, tie and buffer cells.
An empty `cell_models` list uses the existing Liberty-derived functional
models where supported. Explicit models must be complete inputs for the
selected technology. Validation checks required Liberty/LEF/GDS/RC views,
records hashes of the selected platform and native ORFS flow files, and
seals the selection and `pdk/views.json` through the shared Evidence store.

It records the observed source revision from a normal Git checkout or the
frozen toolchain's ORFS provenance marker, if available. A missing revision
is reported as null, not inferred. This validates inputs and content identity;
it is not a native library correctness or physical signoff test.

The inventory uses logical root-relative names, not host-specific paths.
Changing a view or source inventory makes PDK inspection and downstream ASIC
results stale. An identical installation at a different root can have the
same accepted PDK identity. Native attempts retain absolute execution paths
and require new execution on relocation, even if the old root still exists.

Do not edit `views.json` or native attempt files. Review changes and explicitly
validate new inputs before running downstream stages again. A plain shared
Evidence inspection checks the sealed workspace manifest; `fx pdk --show`
also compares the current external bytes.

Synthesis uses the mapping Liberty. Physical implementation uses the same
mapped library and selected ORFS corners. STA independently analyzes every
configured catalogue Liberty, plus explicitly accepted additional corners.

For new IHP selections, mapping defaults to typical, setup to slow and hold
to fast. Existing authored selections are preserved. Power uses the selected
setup corner. Stage settings contain only their own optimization, geometry or
workload options. See [the full ASIC example](../development/02_testing_and_regression.md#asic-ip-workflow-through-post-implementation-analysis).

### Migrate a workspace created before centralized PDK selection

Existing L1/L2 artifacts and native logs can be retained. Do not remove the
workspace. Move technology intent to `pdk/settings.json`, check catalogue
cells, then remove only obsolete technology fields from the old stage
settings. The following explicit migration is for the default Nangate45
workspace only; inspect any customized values before proceeding.

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/single-asic"
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
fx pdk --setup --name nangate45
fx pdk --validate
```

Back up the old `synthesis/tlul/settings.json`, or `syn/tlul/settings.json` in
a newer workspace. Follow the [ASIC migration guide](../development/02_testing_and_regression.md#asic-ip-workflow-through-post-implementation-analysis) for
the directory name change. Preserve `profile`, `repair_jobs`,
and `parameters`, and remove `technology`, `driving_cell`, `tie_hi`, `tie_lo`,
and `min_buffer` after confirming they match the selected catalogue. If
Signoff settings already exist, back them up, preserve `test`, `seed`,
`proof_depth`, `activity`, and `duty`, and remove `corners`, `setup_corner`,
and `hold_corner` after transferring their intent to the PDK selection.
Revalidate each edited stage. No automatic migration or old-schema fallback
is provided. Run only the required native stages explicitly after reviewing and accepting the new settings.

The pinned Yosys 0.69 includes `read_slang` directly. Do not use `-m slang`:

```bash
yosys -p 'slang_version; help read_slang'
```

If the installed executable lacks the frontend, correct that installation;
do not silently choose another RTL frontend.

<a name="syn"></a>

## 🏭 SYN

Map the current RTL source closure to a technology netlist. Pre-placement
electrical repair is an explicit optional strategy, not the default. Synthesis does not implicitly execute RTL,
Filelist, SDC or Signoff.

```bash
fx pdk --setup --name nangate45
fx pdk --validate
fx syn -h
fx syn --setup --itf tlul
# Edit syn/tlul/settings.json in the workspace.
fx syn --validate --itf tlul
fx syn --run --itf tlul
fx syn --show --itf tlul
```

Inputs: recorded current Filelist, accepted SDC, accepted
[PDK](#pdk) and authored synthesis settings. PDK owns the
mapping and repair Liberty, optional cell models, and driving/tie/buffer cells.
Synthesis settings select `strategy` (`logical` by default, or `electrical`),
the ABC profile (`area3` for newly created settings), repair jobs and integer specialization.

The specialization must agree with the selected DV Scenario. The ABC target
uses the fastest configured clock period (with the existing SDC default).
The baseline uses ideal clocks and no extracted interconnect.

The native flow uses the built-in Yosys 0.69 `read_slang` frontend (no plugin load), reset distribution preservation, Liberty
clock-gate mapping when applicable and ABC. Only `electrical` invokes
OpenROAD repair in an ORFS floorplan context. Logical synthesis still uses the
ORFS-backed technology resolver and requires its accepted physical views.

It records `<top>.v`, `<top>.json`, `<top>_gold.json`, scripts,
logs and a reference to the exact accepted SDC consumed. `--show --json` exposes the recorded artifact
paths under `syn/<interface>/attempts/<number>/`. Intermediates are in `work/`,
scripts in `scripts/` and logs in `logs/`. `GENERATED` is not a proof.

Reuse is explicit: `--run --reuse` returns a current successful result only
when the accepted input fingerprint and external provenance match. A plain
`--run` executes and can replace the latest numeric attempt, even if inputs
are unchanged; `--new-attempt` preserves it and allocates the next number.
The two run-only options are mutually exclusive. Changed inputs invalidate
reuse; they do not automatically preserve the old numeric attempt. A failed native command retains diagnostics; inspect the reason
and logs before correcting inputs and running again. Summary and Show never
execute a producer. Use [Signoff](11_gate_verification_and_signoff.md#signoff) next.

### Synthesis theory and actual execution

Elaboration fixes the top, parameter values, generate branches and widths.
Process lowering converts RTL control and assignments to a network of storage
and Boolean/arithmetic operators. Technology-independent optimization removes
redundant logic; technology mapping covers the resulting network with legal
library cells. Sequential cells require compatible reset, enable and clock
behavior. The logical candidate is not yet a placed design.

```mermaid
flowchart TD
    F[Recorded Filelist and Config] --> A[Yosys read_slang and process lowering]
    A --> G[Gold JSON]
    G --> R[Reset distribution preservation]
    R --> Y[Yosys synth noabc and FF preparation]
    L[Mapping Liberty] --> Y
    Y --> B[ABC logic mapping]
    P[Selected recipe and drive load] --> B
    B --> M[Final FF mapping and connectivity checks]
    M --> D{Strategy}
    D -->|logical| N[Mapped netlist and JSON]
    D -->|electrical| O[ORFS floorplan and OpenROAD repair]
    O --> N
    N --> Q[Mapped QoR and execution Evidence]
    Q --> T[Independent post-SYN STA]
```

The native `read_slang` frontend is built into the pinned Yosys. The pre-synthesis
JSON is retained as a logical reference, not a formal proof. Reset-distribution
preservation first identifies structural reset distribution; when no cells are
identified, it falls back to asynchronous sequential preservation. Explicit
clock-gating intent uses compatible Liberty integrated clock-gate metadata where
applicable.

These transformations do not authorize a change in RTL behavior.
The Yosys mapping template prepares flip-flops, invokes `abc -keepff`, maps
prepared FFs, checks connectivity, inserts catalogue tie cells/minimum buffers
where configured, normalizes escaped identifiers, verifies mapped connectivity
and writes both Verilog and JSON. It does not request ABC sequential retiming.

#### Lifecycle, settings and attempts

`--setup` creates only `syn/<interface>/settings.json`, `--validate` accepts
its schema, and `--run` requires current recorded Filelist, accepted SDC,
accepted PDK and accepted SYN settings. `--summary` (default) and `--show`
inspect the recorded result; `--json` exposes the same technical result.
`--ws` selects the workspace, `--itf` selects `reg_iface`, `tlul` or `axi_lite`
(default `reg_iface` before remembered preferences), and `--new-attempt` /
`--reuse` are mutually exclusive run-only options. `-h` / `--help` describes
these options; the common `--isolated` bypasses saved preferences.
`--report` generates an independent offline HTML snapshot, `--view` also
requests browser opening, and `--report-output` chooses its new destination.
These are report actions, not combinations with setup, validation or native
execution. `--all` ignores saved scope filters for views/reports;
`--rich` / `--plain` select presentation and `--log` reads the last
recorded command transcript, without running Yosys.

Example authored settings for a logical comparison with two repair workers
(the latter are unused by the logical strategy):

```json
{
  "strategy": "logical",
  "profile": "area3",
  "repair_jobs": 2,
  "parameters": {}
}
```

| Setting | Default | Contract |
|---|---|---|
| `strategy` | `logical` | `logical` or `electrical`; the latter explicitly adds native floorplan and electrical repair. |
| `profile` | `area3` | One of the 18 ABC recipes below. |
| `repair_jobs` | Worker budget, normally 2 | Integer 1..128; effective native worker count is limited by CPU affinity. `FLEXSOC_JOBS` supplies the setup budget. |
| `parameters` | `{}` | Public SystemVerilog integer parameter names mapped to integer values (not booleans); ensure specialization matches downstream DV. |

All four fields are required by the current schema; no additional technology
or arbitrary script fields are accepted. Validation does not execute Yosys.
Do not confuse `parameters` with CSR values or Python Model controls.

A successful producer publishes `GENERATED`; a native failure records `FAIL`
with diagnostics when the input provenance permits publication. The result
contains separate `authored`, `freshness` and `integrity` dimensions, with
`details.attempt`, `artifacts`, `parameters`, `qor_metrics`, and external file
hashes. The execution summary is in `syn/<interface>/execution/summary.json`.
The producer fingerprints input Evidence, RTL sources, technology files,
executables, Python producer and templates. Do not edit the native outputs.
`GENERATED` is not a timing, simulation or equivalence claim.

### Mapped QoR

`qor.json` records actual leaf instance counts, sequential and clock-gating
categories, cell distribution and Liberty area for the selected strategy.
Repeated design hierarchy is counted at each instantiation. Unknown or
missing cell areas are explicit and total area is unavailable when coverage
is partial. Liberty area is technology-defined; do not compare unlike
area units or interpret this as placed die area. `fx syn --show` renders
these quantities without re-running synthesis.

### Timing exploration

Use the default logical strategy first. Inspect setup paths and electrical checks
with `fx sta --show --stage post_syn --itf tlul`. If load-driven problems justify
repair, edit `syn/tlul/settings.json` to select `electrical`, validate explicitly,
and run `fx syn --run --itf tlul --new-attempt`.

Re-run STA and downstream
analyses on the new candidate. Synthesis does not select a winning candidate automatically. Existing settings are preserved: changing the default does not
change an already authored profile. Existing synthesis settings need an explicit `strategy` field.

### Public Python contract and templates

`SynRequest`, `SynResult` and `SynTask` live in `tasks/syn/syn.py`.
Import `SynAPI`, `SynRequest` and `SynResult` from `flexsoc.api.syn`.
The API invokes the existing LocalExecutor once. The Request selects one
operation, workspace and interface; Result exposes the technical and Evidence dimensions. Shared
ASIC lifecycle helpers live in `tasks/core/asic.py`, not another producer.

The complete native Yosys/ABC/OpenROAD scripts are owned by templates.
`templates/syn/abc/` contains the original nine independent `area0`–`area3` and
`delay0`–`delay4` recipes, nine experimental recipes (`area4`–`area9`,
`nf0`, `nf1`, `power0`), and the I/O constraint template. Experimental recipes
are not native-qualified by template tests. See the [ABC reference](../../agents/syn/synthesis-engineer/kb/abc.md)
for upstream sources, experiment intent and validation. Select a recipe
through the existing `profile` setting; the renderer supplies only the
clock target and accepted technology data. Yosys command syntax, including
ABC invocation, tie cells and buffer insertion, belongs to its template.
The reset preservation and Liberty clock-gate discovery remain real Python
algorithms, not generated shell scripts. `profile.abc` in an attempt is the
selected rendered recipe. Optional electrical repair uses the ORFS backend
configuration template and the synthesis repair Tcl template.

### ABC optimization recipes

ABC operates on extracted Boolean networks, not necessarily one network for
all RTL. Structural hashing (`strash`) forms a shared AND-inverter graph (AIG).
`balance` changes logic depth, `rewrite` and `refactor` explore alternative
local decompositions, `resub` reuses existing nodes, and `dch` computes choices.
The mapper selects a technology-cell covering; `buffer`, `upsize` and `dnsize`
trade loading, delay and area. ABC timing estimates are not OpenSTA analysis.

The clock target for parameterized recipes comes from the fastest authored
Config clock period (falling back to `sdc_defaults.clock_period_ns`, then
10 ns where absent). `delay_ps = round(period_ns * 1000)`; a 20 ns period
renders 20000 ps. This is a mapping target, not a new SDC constraint.

The
constraints file provides the catalogue input driving cell and a load derived
from Config `sdc_defaults.output_load` (default 0.1) converted from the
Liberty capacitance unit into fF. ABC does not consume complete SDC timing
exceptions, per-port delays or clock uncertainty. The `area3` recipe does not
use an explicit `map -D` delay target.

| Profile | Native recipe intent |
|---|---|
| `area0` | AIG balance/rewrite/refactor, `map -a`, downsizing. |
| `area1` | Additional rewrite/refactor sequence before `map -a`. |
| `area2` | Resubstitution at K=6/8, `map -a`, buffering N=32 and downsizing. |
| `area3` | Reference `map -B 0.9`, buffer N=24, upsize and downsize. |
| `area4` | Area3 with buffer N=16. |
| `area5` | Area3 with buffer N=32. |
| `area6` | Area3 with buffer N=48. |
| `area7` | Area3 with `map -B 0.8`. |
| `area8` | Area3 with `map -B 1.0`. |
| `area9` | Area3 without final downsizing. |
| `delay0` | Balance/rewrite/refactor and `map -D` plus targeted upsizing. |
| `delay1` | Targeted map, buffer N=32, upsize and downsize. |
| `delay2` | Targeted map, timing diagnostic, buffer N=32 and upsize. |
| `delay3` | Extra rewrite/refactor, targeted map, buffer N=24, upsize and downsize. |
| `delay4` | Extra rewrite/refactor, targeted map, buffer N=16 and upsize. |
| `nf0` | GIA choices and `&nf`, no explicit delay target; Area3 finishing sequence. |
| `nf1` | GIA choices and `&nf -D`, explicit delay target; Area3 finishing sequence. |
| `power0` | Area3 with `map -B 0.9 -p`, experimental power-oriented mapping. |

These are recipe identities, not guaranteed performance rankings. Inspect
`scripts/profile.abc`, `scripts/abc.constr`, `scripts/synth.ys` and
`logs/synth.log` for each measured attempt. The [ABC engineering knowledge
base](../../agents/syn/synthesis-engineer/kb/abc.md) contains upstream
references and command interpretation. The native tool's local help and
pinned version determine exact flag semantics.

Use [PPA](#ppa) to compare independently measured candidates. Do not
change the clock period merely to obtain a passing timing result.

## 🧪 Plan a controlled mapping experiment

Use the existing PPA exercise below to practice experimental design. Before running candidates, record the accepted design, selected interface, technology, timing target and workload. Change one recipe or one constraint at a time when investigating causality; a multi-dimensional sweep is useful for exploration but harder to interpret.

| Record | Why it matters |
| --- | --- |
| Independent variable | Identifies the recipe or constraint deliberately changed. |
| Fixed inputs | Prevents accidental comparison of different designs, libraries or workloads. |
| Measured outputs | Area, slack and power are observations of the selected implementation context. |
| Eligibility and limitations | Prevents an incomplete or infeasible result from being promoted. |

Do not invent values for candidates that did not produce the required observations.

<a name="ppa"></a>

## 🏭 PPA

This explicit workflow compares ABC profiles before physical implementation.
It invokes the existing public SynAPI, StaAPI and PowerEstimateAPI. No Task
executes another Task. It does not execute IMPL, GLS, EQY or Power Analysis.

### Experiment contract

```mermaid
flowchart TD
    A[Accepted source inputs] --> B[Sealed prerequisite snapshot]
    B --> C[Independent profile workspace]
    C --> S[SYN]
    S --> T[Post-SYN STA]
    S --> P[Vectorless Power Estimate]
    T --> Q[Measured report]
    P --> Q
    Q --> R[Review feasible Pareto candidates]
    R --> H[Explicit selected workspace]
```

The orchestration is a public command, not a stage Task that implicitly runs
another Task. Each trial invokes independent public stage lifecycles. The
source's technical inputs and native attempts remain unchanged. No producer
executes on the source to prepare missing Evidence. An optional CLI preference
update is separate from the technical inputs.

From the repository root in the active environment, use an existing workspace
with current recorded Filelist, accepted SDC and PDK, and accepted SYN
settings. The selected interface, hardware specialization, timing intent and
technology stay unchanged for every profile. Explicitly set the source SYN
strategy to `logical` if pre-placement repair is not wanted. Existing SYN
results are not required and are never overwritten.

### Controlled Single Clock DSP exercise

Use the authored Single fixture from the repository root in the active
pinned environment. This is a new, independent TL-UL/SKY130 experiment with
the fixture's authored 20 ns clock. It does not require Model execution,
L2 qualification, a previous mapped netlist, GLS or IMPL.

The commands
below create and accept the consumed prerequisites and the structural inputs
needed to produce them. Inspect any error
before continuing; do not copy existing generated outputs or Evidence.

```bash
source .venv/bin/activate
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
export PDK_ROOT="$HOME/flexsoc-pdks"
export FLEXSOC_JOBS=2
mkdir -p "$HOME/flexsoc-workspaces"
LAB=$(mktemp -d "$HOME/flexsoc-workspaces/single-ppa.XXXXXX")
export FLEXSOC_WS="$LAB/run"
FIXTURE="$PWD/tests/fixtures/single"
(
    set -e
    fx config --init --name demo --version 1.0.0 --isolated
    cp "$FIXTURE/config/settings.json" "$FLEXSOC_WS/.fx/settings.json"
    fx config --validate --isolated
    fx csr --setup --isolated
    cp -a "$FIXTURE/design/rtl/csr/." "$FLEXSOC_WS/design/rtl/csr/"
    fx csr --validate --isolated
    fx csr --rtl --isolated
    fx rtl --setup --isolated
    cp -a "$FIXTURE/design/rtl/core/." "$FLEXSOC_WS/design/rtl/core/"
    fx rtl --validate --isolated
    fx rtl --top --itf tlul --isolated
    fx flist --run --itf tlul --isolated
    fx flist --validate --itf tlul --isolated
    fx graph --run --itf tlul --isolated
    fx graph --validate --itf tlul --isolated
    fx sdc --run --itf tlul --isolated
    fx sdc --validate --itf tlul --isolated
    fx pdk --setup --name sky130 --isolated
    fx pdk --validate --isolated
    fx syn --setup --itf tlul --isolated
    fx syn --validate --itf tlul --isolated
)
```

Graph is needed here to generate SDC; it is not an independent synthesis or
PPA prerequisite once current Filelist and accepted SDC are available. Inspect
Config and SDC for the actual clock and constraints. A 20 ns clock
means a 50 MHz design requirement, not a measured maximum frequency. Start
with the reference and a few alternative mapping recipes:

```bash
PPA="$LAB/ppa-first"
fx ppa --run --itf tlul --profile area3 --profile area8 --profile delay0 \
    --profile delay3 --profile nf1 --require-complete --output "$PPA" --view --isolated
```

To compare all 18 recipes in a second independent experiment:

```bash
fx ppa --run --itf tlul --require-complete --output "$LAB/ppa-all" --view --isolated
```

For an existing accepted source, use its actual workspace rather than the
fresh setup above. Keep the same RTL, parameters, PDK, clock, SDC and power
assumptions across the comparison. A timing FAIL is a measured outcome, not
an invalid experiment when all necessary numerical metrics are available.

Run each preparation command only after the previous one succeeds. Reuse an
existing accepted workspace by selecting its actual path instead. PPA never
initializes or accepts the source implicitly. An omitted `--itf` uses the remembered interface or the
sole interface with SYN settings; if none or several exist, prepare/select
an explicit interface.

The default profile set is the complete catalogue,
with activity 0.1, duty cycle 0.5, and path limit 10. Explicit `--profile`
values are repeatable and remembered. Clear `ppa.profiles` to restore all
profiles; `--no-require-complete` disables the saved strict policy. All trials run sequentially to bound resource usage.

### Public options

| Option | Contract |
|---|---|
| `--run` | Create a new experiment and execute selected sequential trials. |
| `--view` | Open the offline report; can accompany run or refresh. |
| `--refresh` | Re-render saved HTML from existing JSON; cannot accompany run. |
| `--select PROFILE` | Independently verify a feasible existing candidate and print its path only. |
| `--ws` | Source workspace; defaults to `FLEXSOC_WS`. |
| `--project-root` | Repository root; defaults to the enclosing FlexSoC checkout, otherwise the current directory. |
| `--output` | New independent output directory for run; existing report for inspection. |
| `--itf` | One IP interface; explicit/remembered, otherwise inferred only if unambiguous. |
| `--profile` | Repeatable unique catalogue entries; default complete catalogue if no remembered selection. |
| `--activity` | Primary-input activity 0..1, default 0.1. |
| `--duty` | Duty cycle 0..1, default 0.5. |
| `--path-limit` | Integer 1..1000 paths per mode/corner, default 10. |
| `--require-complete` / `--no-require-complete` | Strict measurement completeness policy; default false. |
| `--isolated` | Ignore saved preferences and do not remember overrides. |
| `-h` / `--help` | Show the public workflow and options. |

Trial settings are run-only. Selection cannot accompany run/view/refresh.
`--view` with explicit output does not require source workspace or project root;
selection uses the current project root unless explicitly selected. There is
no PPA `--json` flag: the saved `report.json` is the structured output.

Omit `--output` to create a timestamped snapshot in the workspace's sibling
`<workspace>-reports/ppa/` (or outside the project when the workspace is
inside the repository). `fx ppa --view` reopens the last remembered run (including explicit output),
or the latest available automatic snapshot for that source. Explicit
`--output PATH` still selects a new independent destination for `--run` or
an existing destination for `--view`. It must be outside the source and
repository for production. The command prints the selected workspace,
interface and output before running. Each candidate's SYN, STA and Power Estimate
operations use the standard CLI native progress display: producer phase, actual
engine, elapsed time and native exit status. Non-terminal output uses plain
start/completion lines. Native logs stay in the individual trial workspaces;
a successful child process is not a timing or PPA acceptance decision.

It contains the sealed prerequisite copy `inputs/`,
independent `trials/<profile>/` workspaces with native attempts and raw
`trial.json`, plus `report.json` and `index.html`. The report is rewritten
atomically after each completed candidate, including failed candidates. Exit
0 means at least one setup-feasible candidate with valid vectorless power
(and all measurements valid when `--require-complete` is selected). Nonzero
indicates a rejected request, failed execution or unmet acceptance criteria. A technical STA failure
does not stop the remaining profiles or power estimation.

#### Interpreting feasibility, completeness and Pareto membership

For each candidate, area is valid only with current SYN Evidence, `GENERATED`,
matching profile, complete mapped area coverage and a finite cell-area value.
Timing completeness requires current STA Evidence for every accepted timing
corner and finite setup/hold slack, WNS, TNS and endpoint counts. Feasibility
requires core constraint checks and setup PASS at every corner, nonnegative
worst setup slack, zero WNS/TNS and zero violating endpoints.

Hold/electrical
review remain visible. Vectorless power must have a current generated result,
matching scenario context and finite nonnegative component/total values.
Strict completeness checks every requested candidate; it does not require
every candidate to be feasible. At least one feasible candidate with valid
vectorless power is required for exit 0 in either policy.

A point dominates another if it is no worse on all chosen comparable
objectives and strictly better on at least one. Minimize mapped area and
selected power while maximizing worst setup slack. Do not use incomparable
corners, activity models or incomplete candidates in the same ranking.
No fixed recipe is automatically promoted.

Open `index.html` in a browser. It works offline and uses FlexSoC's shared
palette, interactive axes and filters, sortable candidate matrix, synchronized profile selection, reference-relative
QoR details, corner and critical path details, power decomposition and mapped
hierarchy. The plot supports wheel/button zoom, pan controls and reset; changing
axes or filters restores the full data extent.

Pareto
membership is based on area and selected power minimization and worst setup
slack maximization, with feasible setup and current verified metrics only.
Hold and electrical review remain visible, not evidence of physical closure.
Cell area uses Liberty units; power is reported in watts in JSON and displayed
in mW; timing is in ns. No metric is silently substituted with zero.

The native netlist is often flat. Hierarchy is reported only where the mapped
JSON actually contains instantiated design modules. Instance power uses exact
native leaf names, with coverage; a partial sum is not full module power.
The child timing view groups the bounded reported paths by capture instance,
not all endpoint timing. Top-level STA and power are the authoritative totals.

### Extending activity scenarios

The report schema separates `trials[].power_scenarios` by scenario ID. The
first producer supplies `vectorless` with input activity, duty and corner.
A future workload producer must execute the existing GLS and Power Analysis
APIs explicitly on each candidate. Require a passing candidate-specific GLS
record; record workload/test and activity artifact identity (path, SHA-256,
scope, trace window, annotation coverage and exact netlist hash).

Do not use
one gate VCD for different mapped netlists, or compare VCD and vectorless
power as one Pareto scenario. The result model and report already accept
multiple scenario IDs, but automatic workload execution is not implemented.

### Handoff

Select explicitly from a completed exploration without moving or copying the
netlist or invoking SYN, STA or power producers. The profile below is an
example; substitute a candidate that actually satisfies the measured gates:

```bash
# PPA is the original exploration directory, not an exported dashboard copy.
fx ppa --refresh --view --output "$PPA"
CANDIDATE=$(fx ppa --select area8 --output "$PPA") || exit 1
```

`--refresh` rewrites only the derived HTML from the saved JSON. It never
updates the recorded trial measurements. `--select` prints only the absolute
path of the existing candidate workspace after verifying current SYN, STA and
vectorless Power Estimate results through their read-only APIs and matching
those results to the saved trial. It rejects incomplete, stale, changed or
setup-infeasible trials. No workspace pointer is persisted and no files are
promoted into the original source. After checking the command exit status,
set `FLEXSOC_WS` to the returned path. Keep the candidate in place, because
recorded native artifact paths may be absolute. Continue explicitly with the
other signoff stages and IMPL. The trial is a minimal synthesis snapshot,
not a complete L2/DV workspace; prepare missing reference model, CSR Python
map, structural Graph, testbench and workload inputs separately. Do not
regenerate RTL, Filelist, accepted SDC or SYN just to run GLS. Recheck the
selected candidate after adding DV inputs. Full functional and equivalence
verification, routed timing, power and physical closure remain separate
requirements. This comparison is not L3/L4 qualification.


#### Verified Model vector handoff for a selected DSP candidate

Prepare a source with accepted Model Tests and identical Config using the
[Model reference](03_model_and_model_tests.md) and the [Single DSP tutorial](../tutorials/02_single_clock_dsp.md).
The selected PPA workspace contains only the synthesis prerequisite closure,
not a complete L2/DV project.

The explicit `transfer_verified_vectors` helper
copies only the verified Model closure for the case and seed; it refuses
nonidentical Config or conflicting destination files, and does not execute a
Model or create qualification Evidence. Use the actual selected profile and
original report path.

```bash
export SOURCE_WS="$FLEXSOC_WS"
# Set PROFILE to the candidate that actually passed the review.
PROFILE=area8
CANDIDATE=$(fx ppa --select "$PROFILE" --output "$PPA") || exit 1
export CANDIDATE
python - <<'PYTHON'
import os
from pathlib import Path
from flexsoc.tasks.dv.rtl.functional.scenario import transfer_verified_vectors

transfer_verified_vectors(Path(os.environ["SOURCE_WS"]),
                          Path(os.environ["CANDIDATE"]), "impulse_response", 1)
PYTHON
```

Stop if selection or transfer fails. Prepare compatible authored CSR and DV
inputs using the original fixture or reviewed project sources, never unrelated
generated Evidence. Select the candidate workspace; regenerate only missing
CSR Python map and structural Graph as needed, then explicitly prepare and
accept TB/RTest using the [functional reference](06_functional_verification.md).

Verify that the original accepted RTL, Filelist, SDC and SYN remain current;
do not rebuild them merely to run GLS. Run the independent GLS, Power Analysis
and Fusion lifecycle and evaluate the selected workload. Keep the candidate in
place and retain the saved PPA report as the historical comparison.

### Troubleshooting setup timing before changing RTL

1. Inspect actual clock periods, I/O delays, timing uncertainty, endpoint
   coverage and the selected Liberty views. Correct genuine constraint errors;
   do not relax valid constraints to hide failures.
2. Compare logical mapping profiles with identical inputs. Inspect native SYN
   diagnostics, complete area coverage and STA path startpoints/endpoints,
   arrival and required times. A high cell count alone is not a timing cause.
3. If loading, slew or fanout dominates, compare `electrical` in a separate
   attempt or experiment with accepted settings. Do not confuse estimated
   pre-placement repair with routed closure.
4. If the same functional datapath remains critical across reasonable
   candidates, inspect the authored RTL and the actual register-to-register
   path. In the Single DSP, consider folded arithmetic, signed multiply/add
   widths, saturation/rounding and control mux depth only after identifying
   the measured critical path. Preserve the bit-exact and handshake contract;
   changing latency, throughput or parameter behavior requires corresponding
   specification and verification review. Repeat RTL, Filelist, SDC and affected
   verification acceptance before executing SYN and STA again.
5. A selected setup-feasible netlist is only a starting point for physical
   implementation, GLS, equivalence and post-route STA. Do not claim L3 or L4
   merely because PPA exits zero.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why is a Liberty file not sufficient for physical routing?
2. Why can two candidates at different clock targets have incomparable slack?
3. What must remain constant when comparing area and workload power between mapping recipes?
4. Can a Pareto-optimal candidate fail an acceptance constraint? Explain.

[↑ Return to the chapter index](readme.md)
