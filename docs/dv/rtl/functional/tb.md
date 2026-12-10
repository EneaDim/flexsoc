# 🧰 TB Structure (Cocotb)

`fx tb` owns only the editable testbench structure: the DUT wrapper, clock/reset
bindings, Python scaffold and Makefile. It never invokes Make, Verilator or
Cocotb. Functional tests and waveform viewing belong to `fx rtest`.

```bash
fx config --itf reg_iface
fx flist --run
fx graph --run
fx tb --setup
fx tb --validate
fx tb --show
fx tb --summary
```

Setup of missing sources consumes the current verified Graph's symbolic boundary
and the explicit Config clock/reset intent. Graph is the single RTL frontend
for downstream structural metadata; TB never parses RTL text or invokes Graph,
SDC or Slang during setup. Each driven domain uses its Config `period_ns`;
`--period-ns` is an explicit fallback. The same domain reconciliation used by
SDC checks observed clock/reset roles and reset edges against Config. No clock
name, period or reset polarity is guessed. SDC timing defaults are not simulation
intent. A historical Graph without symbolic metadata must be explicitly regenerated
before generating a new scaffold. Existing complete authored TB sources are
preserved without a Graph prerequisite. Validate requires a current Filelist,
checks Python syntax and invokes Slang once for the **wrapper** top, then accepts
actual inputs through Evidence. No functional simulation is performed.

The scaffold under `dv/rtl/functional/interfaces/<itf>/tb/cocotb/` contains three primary files:
`<top>_tb.sv`, `<top>_tb.py` and `Makefile`. The SV wrapper exposes actual typed
CSR fields, clock/reset and functional ports. The generated ANSI Top may use
implicit scalar or packed integral port types; the harness uses Slang CST metadata to make their local
signal types explicit, preserving symbolic widths, signedness and unpacked dimensions. Unsupported port
declarations are rejected rather than silently omitted. The generated `build_tb(dut,
scenario)` explicitly instantiates each CSR master, source, reactive sink and
passive monitor, with a FIFO scoreboard and clock/reset bindings. The common
ScenarioRunner starts simulation only when invoked by Cocotb. No runtime or
register map is copied. The runtime lives in `functional/runtime.py`; scenario
contracts live in `functional/scenario.py`. Existing imports from `functional/tests.py`
remain valid. Authored helper directories and binary inputs are allowed and
tracked recursively; simulator products and caches are excluded.

The existing `.flexsoc/settings.json` may include `verification_interfaces`,
using logical names, DUT direction, physical clock and valid/ready pins, and
logical-to-HDL payload mappings. For example:

```json
{"verification_interfaces": {
  "samples_in": {"direction": "input", "clock": "clk_i", "valid": "valid_i",
                 "fields": {"data": "data_i", "coeff": "coeff_i"}},
  "samples_out": {"direction": "output", "clock": "clk_i", "valid": "valid_o",
                  "fields": {"data": "data_o"}}
}}
```

Merge this section into existing Config and explicitly revalidate. Omit `ready`
for valid-only traffic. Observed DUT clock outputs need `period_ns` unless a
configured domain already supplies the period. TB checks pin directions and
ownership against the Top; it does not guess protocol semantics from names.
Tutorial workflows supply the actual Single/Multi/Ethernet bindings. No new
hardware manifest is introduced. Generic signal-level scenarios can omit
stream mappings. TB setup does not require authored scenarios or a Python regmap.

Old generated scaffolds are rejected rather than automatically migrated or
deleted. Use a fresh workspace, or explicitly preserve and migrate authored
edits before removing the obsolete scaffold.

Existing authored workspaces that import the removed `flexsoc.dv` package must
be migrated explicitly to `flexsoc.tasks.dv.rtl.functional.tests`. Setup does not
rewrite their source. Prefer a fresh workflow workspace for qualification.

See [RTL Tests](readme.md) for actual simulation and results.

The structural boundary is shared by IP and SoC. The common runtime requires
explicit clock domains and supported protocol bindings; specialized agents,
clockless interfaces and unsupported HDL declarations require authored harnesses.
