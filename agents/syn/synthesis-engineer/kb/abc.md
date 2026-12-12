# ABC and Yosys synthesis reference

## Model and boundaries

Yosys elaborates and lowers RTL, prepares sequential cells, extracts logic
for ABC, maps the prepared FFs, checks connectivity and exports the netlist.
ABC optimizes Boolean networks and maps them to standard cells from Liberty.
FlexSoC owns its native templates, not the upstream executables. Its `abc`
invocation uses `-keepff`, `-liberty`, `-script` and `-constr`; it does not
request sequential retiming with `-dff`. Inspect the actual extracted logic
partitions and do not assume one ABC network equals the entire RTL design.
Do not add sequential transformations without reviewing reset, clock domains,
latency and equivalence requirements.

| Operation | Purpose / practical use |
| --- | --- |
| `strash` | Structural hashing into an AIG; merges structurally identical nodes. |
| `balance` | Reorganize AND trees for depth; measure actual mapped timing. |
| `rewrite`, `rewrite -z` | Local AIG transformations; zero-cost alternatives can expose later gains. |
| `refactor`, `resub` | Alternative logic decompositions and reuse of existing logic. Can trade depth for size. |
| `dch`, `&dch -f` | Generate structural choices for mapping; not interchangeable with full-design formal verification. |
| `map` | Classic standard-cell mapper; experiments may change `-D` or `-B`. Check local help for the exact library model and flag semantics. |
| `amap` | Alternative area-oriented mapper; check the current script and supported flags. |
| `&get -n; &dch -f; &nf; &put` | Transfer into GIA, compute choices, perform cut-based standard-cell mapping and transfer back. Yosys uses a related sequence by default. |
| `topo`, `stime` | Topological ordering and mapped timing diagnostics. ABC estimates are not OpenSTA signoff. |
| `buffer`, `upsize`, `dnsize` | Mapped-netlist load/drive and area recovery trade-offs. `-N` is a buffering control, not a proof of electrical closure. |
| `print_stats -m` | Record mapped-network statistics in the native log. |

## Timing, power and physical context

Yosys `abc -D` uses picoseconds; FlexSoC renders its own target from the
fastest authored clock period (ns × 1000). The Yosys constraints file supplies
input drive and output load; ABC does not consume all SDC paths, clock
uncertainty, exceptions, or per-port timing constraints. `area3` does not use
an explicit `map -D` target. Changing the ABC optimization target must not
change the STA requirement. Check `abc -h` in Yosys and `map -h`, `&nf -h`,
`buffer -h`, `upsize -h`, `dnsize -h` in the matching ABC executable. Flags,
units and support can differ across versions. Do not copy upstream commands
without checking the actual tool's diagnostics and mapped outputs.

Post-synthesis power estimation uses Liberty, clock and input activity/duty
assumptions, without routed parasitics. Workload power analysis requires
activity matching the exact candidate netlist and workload; never reuse an
unrelated gate VCD. Separate switching, internal and leakage power. Compare
only identical activity models, corners, periods and workloads. Flat netlists
cannot provide exact RTL module power or path attribution by name guessing.
Use explicit provenance when grouping by logical scope; label incomplete
coverage and never invent missing measurements.

## Recipe catalog and experiment intent

| Profile | Experiment |
| --- | --- |
| `area0`–`area2`, `delay0`–`delay4` | Existing alternative recipes; retain unchanged for comparisons. |
| `area3` | Default reference; classic mapper, buffering and sizing. |
| `area4`, `area5`, `area6` | Change only `area3` buffering `-N` to 16, 32, 48. |
| `area7`, `area8` | Change only `area3` mapping `-B` to 0.8, 1.0; do not assume monotonic behavior. |
| `area9` | Omit `area3` final downsizing; test slack/area trade-off. |
| `nf0`, `nf1` | GIA mapping with implicit vs explicit period target; same finishing sequence as `area3`. |
| `power0` | Classic mapper `-p` experiment, motivated by upstream OpenLane scripts; verify local flag semantics and measure actual power, not a guaranteed low-power result. |

All new recipes are experimental until native qualification. Defaults are not
universal optima. Select a winner from comparable measured candidates, with
valid evidence, complete area coverage and all required setup checks passing.
Post-synthesis hold is advisory in the current flow; post-CTS hold is not.
Avoid choosing an infeasible point by an arbitrary weighted score. Compare
non-dominated points (minimize area/power, maximize worst setup slack), retain
failed trials, and qualify equivalence and physical implementation separately.

## Sources and upstream practice

- [Yosys technology mapping reference](https://yosyshq.readthedocs.io/projects/yosys/en/stable/cmd/index_passes_techmap.html): ABC extraction, default GIA recipe, custom scripts, delay/constraint units.
- [ABC upstream repository](https://github.com/berkeley-abc/abc) and [ABC project](https://people.eecs.berkeley.edu/~alanmi/abc/): AIG, GIA, mapping, implementation and tool help.
- [LibreLane flow reference](https://librelane.readthedocs.io/en/stable/reference/flows.html) and [step configuration](https://librelane.readthedocs.io/en/latest/reference/step_config_vars.html): synthesis exploration, custom strategy scripts and experimental mapping controls.
- [OpenLane 2 flow reference](https://openlane2.readthedocs.io/en/latest/reference/flows.html) and [step configuration](https://openlane2.readthedocs.io/en/latest/reference/step_config_vars.html): alternative strategy selection and measured area/slack comparisons.
- [OpenLane historical synthesis implementation](https://github.com/The-OpenROAD-Project/OpenLane/blob/superstable/scripts/yosys/synth.tcl): inspiration for mapping and recovery sequences, not a drop-in FlexSoC backend.
- [OpenSTA examples](https://opensta.readthedocs.io/en/latest/Examples/) and [commands](https://opensta.readthedocs.io/en/latest/Commands/): activity assumptions, VCD/SAIF annotation and power reporting.

These are upstream references, not claims about the installed revision.
Record exact tool identity and rendered script hashes in qualification runs.
