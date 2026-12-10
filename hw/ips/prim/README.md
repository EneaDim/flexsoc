# FlexSoC RTL primitive library

The `fx_prim_` prefix identifies authored FlexSoC elementary modules and
packages. Their functional names remain recognizable. OpenTitan and PULP
retain their upstream names and source locations. No aliases for obsolete
local module names or flat-library paths are provided.

Each RTL file contains one module or package with the corresponding filename.
The repository lowRISC-derived coding style applies, including explicit port
widths, typed parameters, named connections, functional English comments and
separate verification properties. Structural parameter guards may reject an
invalid elaboration; functional assertions belong in testbenches or formal
checkers. Native tests do not imply formal or physical qualification.

## Organization and contracts

| Directory | Primitive (`fx_prim_` prefix) | Contract |
| --- | --- | --- |
| `arithmetic/` | `bin2gray`, `gray2bin` | Reflected Gray conversion, positive width. |
| | `counter` | Unsigned saturating up/down count, clear before enable, terminal comparison. |
| | `lzc` | Leading/trailing zero count, all-zero count equals width. |
| `cdc/` | `ff_2sync` | Two-stage synchronizer for single bits or constrained Gray buses. |
| | `cdc_2phase` | One outstanding packed data bundle, source/destination ready-valid. |
| `clock/` | `clk_div` | One-input-cycle pulse every `Ratio` enabled edges. |
| | `clk_gate` | Low-phase latch, functional and test enable, suitable for ICG mapping. |
| `control/` | `reg_pkg`, `reg` | Explicit hardware update and software RW/RO/WO/W1C/W1S/W0C/RC policies. |
| | `rrarbiter` | Round-robin grants with optional lock while disabled. |
| `sequential/` | `ff`, `ff_sr`, `shreg` | Async-reset D FF, bitwise set/clear FF, enabled synchronous-reset shift register. |
| `signal/` | `edge_detect`, `deglitch` | Enabled edge indication, consecutive-sample input filter. |
| `storage/` | `ram`, `rom` | Single-port synchronous read; RAM byte writes and storage retention. |
| | `fifo` | Full-capacity ready-valid FIFO, asynchronous or synchronous mode. |
| | `lifo` | Synchronous push/pop stack with a live top-word view. |
| `soc/adapters/` | `req_rsp_to_*` | Static integration logic selected by endpoint protocol. |
| `soc/memory/` | `soc_memory`, `soc_tlul_memory`, `soc_reg_memory` | Compose storage with protocol and response timing. |

Add a functional group only when actual new hardware justifies it (for
example, `dsp/` or `ai/`). Do not create empty directories or speculative
interfaces. The local zero counter and round-robin arbiter are simple bounded
scan implementations; the former flat-library third-party trees are no longer
used. Native PULP arbiters and counters are unchanged and remain available
where their implementation or performance is appropriate.

## Storage and firmware images

`fx_prim_ram` supports `DataWidth` in whole bytes, positive `Depth`, one-cycle
synchronous reads, byte enables and optional `InitFile` (VMEM). Disabled or
out-of-range accesses do not change the read output or storage. Writes hold
read data. Reset clears the output and prevents writes; it does not erase RAM.

`fx_prim_rom` supports a positive width/depth and `ImageWords` initialized
words (`1 <= ImageWords <= Depth`). `Image` is a packed constant, word zero
at the least-significant end. Words beyond `ImageWords` return zero. The
optional standalone `InitFile` selects a file-backed image instead; supply
all needed words. Reads are synchronous; disabling reads holds the output.
The SoC always embeds the accepted image, so runtime file paths are not needed.
For example, a two-word 32-bit image is:

```systemverilog
fx_prim_rom #(
  .DataWidth (32),
  .Depth     (4),
  .ImageWords(2),
  .Image     ({32'h12345678, 32'h00000013})
) u_rom (
  .clk_i,
  .rst_ni,
  .en_i,
  .addr_i,
  .rdata_o
);
```

This produces `00000013`, `12345678`, `00000000`, `00000000` at addresses 0–3.
Packed constants avoid sparse unpacked assignment-pattern elaboration in native
simulators. SoC import and validation still fingerprint the original VMEM.

The FIFO defaults to synchronous operation (`Async=0`); connect both clock
ports to the same clock in this mode. `Depth >= 1` is supported. In asynchronous
mode the depth must be a power of two and at least two; both pointers have
an additional wrap bit, and Gray pointers pass through two-stage synchronizers.
`rvalid_o` does not depend on `rready_i`; payload and valid hold under stall.
No extra registered-read mode or one-slot capacity loss is retained. The FIFO
has combinational head read and is not guaranteed to infer a synchronous
block RAM. Reset flushes entries by clearing pointers, not the physical array.

The LIFO has explicit `push_i`, `pop_i`, `full_o` and `empty_o`; the live top
is not a streaming ready-valid interface. Simultaneous push/pop replaces the
old top when nonempty, including when full. On empty, the pop is ignored and
push succeeds. Reset clears the occupancy only.

## CDC and clocking limits

The asynchronous FIFO and two-phase bridge require coordinated reset of both
domains, safe reset release in each domain, and the appropriate physical
CDC constraints (Gray bus skew or bundled-data maximum delay). The bridge
holds its source word until acknowledgement and its destination word until
acceptance. Independent resets during an in-flight transfer are unsupported.
Digital simulation checks ordering and handshake behavior, not metastability.

`clk_div` is a pulse generator, not a 50-percent-duty-cycle clock divider;
prefer using its output as a clock enable. The bypass test mode must change
only with the input clock stopped. `clk_gate` is mapped by the existing
synthesis clock-gate mapping when requested. Its test/functional enable is
captured during the low phase. These contracts do not replace STA/CDC signoff.

## Verification

```bash
python -m pytest -v -rs --require-eda tests/unit/prim tests/integration/prim
python -m pytest -v -rs --require-eda tests/integration/soc/test_native_storage.py
python -m pytest -q -rs --require-eda tests/unit/soc tests/integration/soc
python -m pytest -v -rs --require-eda tests/e2e/test_soc_ibex_boot.py
```

Primitive integration tests compile and run real self-checking RTL with
Verilator; full SoC E2Es execute the public FlexSoC CLI lifecycle. Existing
single/multi IP fixtures exercise nested primitive discovery through Filelist
and the native IP workflow. Re-run the affected stages for user-authored RTL
that used the former local names; there are no compatibility modules.
