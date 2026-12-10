# 🗃️ CSR — Authored Register Maps and RegGen Collateral

CSR is the first Design RTL increment. It owns the IP-relative register map in HJSON and publishes separate generated collateral. It does **not** create the functional RTL core, connect bus adapters, generate interface-specific tops, run lint, or qualify L2.

## Ownership

| Path (relative to RUN) | Role | Modified by |
| --- | --- | --- |
| `design/rtl/csr/*.hjson` | Authored register bank specification | Designer / `fx csr --setup` |
| `design/rtl/csr/rtl/` | RegGen register package and core | `fx csr --rtl` |
| `design/rtl/csr/sw/` | RegGen C register definitions and base-address-relative C drivers | `fx csr --sw` |
| `design/rtl/csr/doc/` | RegGen Markdown register documentation | `fx csr --doc` |
| `design/rtl/csr/rdl/` | RegGen SystemRDL | `fx csr --export` |
| `.flexsoc/evidence/design/rtl/csr/` | Accepted authored HJSON | `fx csr --validate` |
| `.flexsoc/evidence/design/rtl/csr/{rtl,sw,doc,export}/` | Producer inputs and outputs | Corresponding generation operation |

All register offsets are relative to the IP, not fixed to the SoC address map. RegIface is the native register-access protocol in the scaffold. TL-UL and AXI-Lite are later interface-specific wrappers, not duplicate HJSON maps.

## Workflow

From the repository root, with a configured run exported as `FLEXSOC_WS`:

```bash
fx csr --setup
# Edit RUN/design/rtl/csr/*.hjson
fx csr --validate
fx csr --rtl
fx csr --sw
fx csr --doc
fx csr --export
fx csr --summary
fx csr --show
fx csr --show --json --isolated
fx evidence --show
```

`--setup` initializes missing HJSON maps for configured bank blocks (or one default bank when no binding is declared). Complete the registers before generation. `csr_banks` controls logical bank names independently of clock domains and bus prefixes.

`--setup` preserves existing HJSON unless `--force` is supplied; neither accepts the scaffold. `--validate` checks HJSON syntax, unique keys, bank identity and basic structure before accepting the source bytes. RegGen remains responsible for complete register semantics. Generators may execute without prior acceptance or Spec/Model; they require their actual inputs and tools. Existing outputs require `--force`, and only previously recorded files may be replaced or removed as obsolete. Missing prerequisites and tool errors are reported without claiming success.

## C integration and base addresses

`fx csr --sw` is the only software producer for register-level C access. It
publishes three files for each authored bank, e.g. for UART:

```text
design/rtl/csr/sw/
    uart_regs.h    # RegGen offsets, masks and fields
    uart.h         # Device API and register definitions
    uart.c         # Base-address-relative implementation
```

The header includes the RegGen header directly. No separate `_mmio.h/.c`
layer is produced. `fx csr --sw --force` replaces the previously recorded
software output set and removes superseded owned files only after successful
generation of all banks. Unexpected untracked files are rejected, not deleted.
No backup directory or compatibility driver is created. `fx csr --doc` remains the explicit producer of register
Markdown under `design/rtl/csr/doc/`; `--sw` does not run it implicitly.

The integrator supplies the base address when initializing a device instance:

```c
#include "uart.h"

uart_device_t uart0;
uart_init(&uart0, uart0_base); /* binds the base only, no hardware writes */
uint32_t ctrl = uart_read32(&uart0, UART_CTRL_REG_OFFSET);
```

Multiple instances use different addresses. Multi-bank IPs produce one
independent driver pair per bank (e.g. `demo_adc.h/.c` and `demo_dsp.h/.c`),
not a fabricated shared base. These generated functions perform one volatile
aligned 32-bit access; they do not infer permissions, side effects, hardware
initialization, FIFO readiness, barriers or byte ordering. Device-specific
`put/get` and other functional sequences must be implemented from the actual
IP specification and verified against RTL; register names alone do not
establish those semantics.

The generator uses commented framework templates and records all three
outputs per bank in the existing SW Evidence. `--force` replaces owned
current-layout outputs. For a run containing historical `_mmio.h/.c`, even
`--force` refuses to mix layouts. Retain the old run/package and generate in a
fresh workspace from the accepted source. No historical package is rewritten.

## Read-only status

`--summary` reports the source count, generated-file count and *authored acceptance* freshness/integrity. `--show` additionally lists paths; `--json` returns the corresponding structured data. Both views are read-only and do not rerun generators. Generated output has its **own** Evidence record per action. `ACCEPTED` means an authored snapshot was saved; `RECORDED` means generated input/output hashes were saved. `CLEAN` means hashes still match, and `VERIFIED` means the Evidence seal is intact. None of these means that a top has passed lint, CDC/RDC, elaboration, simulation or silicon sign-off.

When the HJSON changes, the source acceptance becomes STALE, and previous generator records also become STALE. Validate the changed source and regenerate the affected collateral explicitly. No other RTL stage runs implicitly.

## Tool dependencies and checks

RegGen is invoked from `vendor/opentitan_reggen/util/regtool.py` using the Python environment in which `fx` runs. Install the pinned Python dependencies from the project environment. The actual output is generated by the vendored tool; FlexSoC does not fabricate it. Check `fx doctor --show` and the full RegGen error if an external dependency is missing.

## Python CSR map and bus-independent driver (`--py`)

`fx csr --py` uses the vendored RegGen HJSON parser to create exactly one **generated** file:

- `design/rtl/csr/py/<top>_regmap.py`: all register banks, offsets, field masks, access rights, and asynchronous `CSR` operations through an injected bus.

The `CSR` class lives in the same `<top>_regmap.py` module as `Register`, `Field`, and `DOMAINS`; no second `_csr.py` module is produced. Existing runs generated with the earlier layout must be regenerated in a fresh workspace so the old file cannot be mistaken for a current producer output. The generated Python code does not import Cocotb, Verilator or a particular bus protocol. Supply an object implementing `async read(offset)` and `async write(offset, value)`; the master is responsible for real handshake, response validation and timeout. A SoC integration supplies its own base address and bus adapter. Multi-bank designs select the bank with `CSR(bus, domain="cfg")` or `CSR(bus, domain="dsp")`, potentially with different bus objects.

```python
from demo_regmap import CSR

csr = CSR(axi_lite_master)  # The master is authored or supplied by the TB.
await csr.write("CTRL", ENABLE=1)
await csr.expect("CTRL", 1, mask=1)
status = await csr.read("STATUS")
```

Run `fx csr --validate` after editing HJSON and `fx csr --py` to produce the files. Existing Python outputs require explicit `--force` to regenerate; the producer has independent Evidence at `design/rtl/csr/py`. `fx rtest` and the Cocotb TB can consume the same generated map without importing RegGen themselves. The driver is a *register-level abstraction*, not an AXI-Lite master or a simulation test. Both generated drivers support 32-bit registers only. Python field writes construct a full value from reset defaults and overrides; they do not preserve live register fields. For W1C or other side effects, use the appropriate explicit value or mask; do not blindly read-modify-write.

The Multi fixture has authored `demo_adc.hjson` and `demo_dsp.hjson` in
`tests/fixtures/multi/design/rtl/csr/`. They are independent local-clock
banks. The fixture is not a framework template. See [CSR access in RTL
scenarios](../../../dv/rtl/functional/csr_access.md) for the generated Python API.
