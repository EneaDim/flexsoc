# 🔧 Authored RTL Core — RTL-2

The RTL core is the authored functional implementation of an IP. It is independent
of the external CSR bus (RegIface, TL-UL, or AXI-Lite). RTL-2 only owns authored sources; RTL-3 separately generates bus wrappers
and a top from the authored core. See [Interface Tops](../interfaces/readme.md).

## Workflow

```bash
fx rtl --setup
# Edit the selected file (default RUN/design/rtl/core/<ip>_core.sv)
# Add further .sv modules in that directory, if required.
fx rtl --summary
fx rtl --validate
fx rtl --show
fx rtl --show --json
```

`--setup` creates a generic Core with configured clock/reset pins, CSR bank pins and optional `functional_ports` authoring hints. Complete its behavior and any additional interface declarations before elaboration. The authored RTL is the source of truth for the actual boundary. Existing files are preserved; `--force` replaces only the main scaffold file. Fixture-specific DSP implementations are in `tests/fixtures/`.

Setup does not accept a revision. `--validate` fingerprints all visible authored
files, including headers and initialization data, and accepts that revision. It does **not** parse or compile SystemVerilog, generate CSR RTL,
run lint or grant L2 qualification. Existing source files can contain multiple
modules. The default integration entry is `<ip>_core.sv`, module `<ip>_core`.
It is a convention, not a required filename. To use a different file and
module, configure the entry before setup (or before accepting existing RTL):

```bash
fx config --core-file frontend/entry.sv --core-module processing_engine
fx config --validate
fx rtl --setup      # optional: creates only the configured entry if absent
# Edit design/rtl/core/frontend/entry.sv
fx rtl --validate
fx rtl --show
```

A selected file may contain more than one module. The named module is the
one elaborated for wrapper generation. Other authored compilation units remain
in the shared core tree. `--show` and JSON include the selected core file
and module; selection does not rename existing files or move them. If the
file or module is missing, `--top` fails rather than guessing another entry.

## Files and Evidence

- Authored: `RUN/design/rtl/core/**/*.sv`
- Acceptance: `RUN/.flexsoc/evidence/design/rtl/evidence.json` and `evidence.sha256`
- `--summary` / `--show`: read-only; no implicit validation or tool runs.

`ACCEPTED` means a source revision was recorded. `CLEAN` means current files
match the fingerprint; `VERIFIED` means the Evidence seal matches the record.
None of these means that the source elaborates, synthesizes or passes lint.
`STALE` after editing means an explicit `fx rtl --validate` is required to
accept the new authored revision.

Single implements a blind CMA adaptive FIR in `clk_i`/`rst_ni` with a
folded multiplier, power estimator and IIR gradient filter. Multi implements
complex RX timing recovery in TX (`clk_tx_i`), ADC (`clk_adc_i`) and DSP
(`clk_dsp_i`) clock domains. Two independent local CSR banks are in ADC and
DSP. The TX loopback crosses an existing asynchronous FIFO; the ADC and TX
mux feeds an integer gearbox and a second asynchronous FIFO into DSP.
The ADC is valid-only, while TX and symbol output are ready/valid. A dropped
ADC sample invalidates the epoch. Source changes require coordinated reset.

The cores use the generated CSR package interfaces, and the `COMMAND` write
strobe is combinatorial at the accepted bus write edge. Generated Top and
CSR packages must be elaborated with the real tools; accepting authored
source does not check types or package members. Both FIFO endpoints must be
reset together. Clean Evidence and SDC are not CDC/RDC signoff.

For the Multi RTL flow through lint, use
`python3 scripts/run_ip_flow.py --flow rtl --profile multi --run PATH --period-ns 10 --lint`.
It requires actual Slang/RegGen and does not run a functional RTL simulator.


## Related stages

CSR HJSON and generated register collateral are owned by `fx csr`, with
independent Evidence. The interface-specific tops consume the
accepted core and the CSR generator outputs without duplicating either.

The framework uses one `core.sv.j2`; the Single and Multi fixture sources illustrate concrete implementations, not alternate framework templates.

## Reference DSP datapaths

The Single adaptive FIR equalizer (`demo_equalizer`) reuses one signed 18 x 32
multiplier for FIR and CMA adaptation phases. `demo_core` is the CSR integration
entry; the equalizer composes `u_controller` and `u_datapath`. The Multi timing controller owns all state and
connects stateless interpolator, Gardner TED, PI and NCO modules. It advances
only on accepted samples; an output stall holds payload and timeline.
See `tests/fixtures/{single,multi}/spec/tds.md` for bit widths and contracts.
The reference designs follow [the RTL coding rules](../coding_style.md).
