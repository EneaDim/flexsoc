# Ethernet — MAC

CDS and requirement statements originate from the Ethernet 1.0.0
source files from `flexsoc(9).zip`. The model, scenarios and tests are
**refactored teaching examples**, not byte-for-byte originals.

## Source layout

- `config/settings.json`: authored clocks, reset, CSR and verification interfaces.
- `spec/`: original CDS and requirements, TDS with the current reset contract, and corrected Testplan.
- `design/model/ethernet_model.py`: `ReferenceModel`, packet CRC/FCS, padding, MII encoding,
  speed configuration and functional Ethernet model state.
- `dv/model/scenarios/<test>.py`: named packet-level stimuli with requirement links.
- `dv/model/ethernet_model_tests.py`: direct pytest assertions, including the
  original packet cases and newly expressed functional configuration/event
  checks, plus nine packet scenarios.
- `design/rtl/csr/` and `design/rtl/core/`: authored registers and MAC RTL.
- `dv/rtl/functional/scenarios/`: native RTL scenarios.

There is no `test_ethernet_model.py` companion and no SHA-pinned test wrapper.
The model does not encode CSR registers or RTL clock cycles. A functional
PASS is **not** RTL or ASIC qualification. The functional configuration/event
checks are a redesign of the former CSR-oracle checks; they do not claim to
verify the original register-level requirements. The original source remains
in the provided archive for historical comparison.

## Specification SHA-256 (Current migration candidate 1.0.0)

These hashes identify the current fixture files, not the historical archive.

```text
428028ce5d6ccf5692a9d1a67b1880eecff2fc956910df912017d14a8a2df2c4  spec/cds.md
0346d32ce941f0986a0b965e0cd97f4ddd22df4931319fefe27d727bef32e770  spec/requirements.yaml
bd5e0cae8e76c009b28b0146f7e36150b45458484b03f93ebc67f35655516df3  spec/tds.md
850f45ef269e9ad1c4b20287aec66c34e1ed8551cd4ecb6b486e737e0df90b04  spec/testplan.yaml
```

## RTL architecture and RTL Tests — distinct from the Model

The fixture holds the synthesizable Ethernet MAC Core and seven submodules
under `design/rtl/core/`, and the authored CSR HJSON. The Core exposes
`TX_ENABLE_PADDING` (default enabled) for the no-padding scenario. The generic
RTL Top is generated for each CSR transport.

Nine original packet-level, four original CSR, and seven additional functional-closure scenarios reside in `dv/rtl/functional/scenarios/`.
The workflow runner seeds them before `fx rtest --validate`.
They drive GMII/MII frames, check CRC, padding, speed, errors, inter-frame gap
and CSR events through the same runtime as Single/Multi. No duplicate
non-executable RTL catalogue is retained. The Model Testplan links match the
observed case names. Historical migration-only equivalence declarations are retained separately; native product qualification gates are unchanged.
Actual simulator closure is required before declaring Ethernet RTL verified.


## Workflow

From the repository root with the installed toolchain and activated environment:

```bash
python scripts/run_ip_flow.py --profile ethernet --flow l1
python scripts/run_ip_flow.py --profile ethernet
```

This runs L1, RTL, Lint, CDC/RDC, functional RTL scenarios (including the
PHY-only reset recovery case) and measured coverage across the three
interfaces in a fresh workspace. See the [workflow guide](../../../scripts/readme.md)
for partial flows and prerequisites. Full execution is not L2 qualification.

## Clock and reset contract

CSR and PHY external resets may assert independently. Either one asserts
both ends of the MAC mailbox/event transport; local reset chains release in
CSR, TX and RX clock domains. A PHY-only reset preserves the CSR bank and
replays desired configuration. Error counters restart at zero on either
reset; already-latched CSR interrupt state is retained on PHY-only reset
until software clears it. Reset-induced count changes must not raise events.
The integrator must quiesce traffic, discard interrupted frames and wait
for configuration completion before restarting. All clocks must run during
release and replay. Speed/status inputs must be launched in the CSR clock
domain. These are explicit integration conditions, not CDC/RDC waivers.
The `gmii_bad_fcs` functional scenario adds a directed PHY-only reset replay
and event restart check. Run it separately from the structural post-Lint E2E.

The L2 testplan maps the existing CSR, IFG and reset-replay checks to
`TP-FULL-RTL-CSR`. `TP-FULL-RTL` now allocates event stress and the standalone line-rate RX
sink contract to native scenarios. Additional L2 items allocate specific
behavioral checks. `TP-CDC` and `TP-L2` allocate the existing native
Qualification gates instead of requiring dummy RTL scenarios. Trace displays
these rows as DEFERRED_TO_QUALIFICATION; only the Qualification decision
records their actual gate outcomes. The four historical A/B allocations and
leaf PTP preservation are retained in the historical specification sections
as MIGRATION_ONLY_NOT_REVERIFIED. No equivalence or release PASS is inferred.
`TP-FPGA` is retained at L5 (physical target qualification is work in
progress); MII/GMII functional RTL cases remain mandatory. The functional scenarios do not discharge the remaining structural or release
obligations.

## Functional-closure scenarios

| Scenario | Verification intent | Configuration |
| --- | --- | --- |
| `gmii_full_duplex` | Independent seeded TX/RX frames and observed overlap | GMII 1000 |
| `mii_full_duplex` | Independent seeded TX/RX frames and observed overlap | MII 100 |
| `event_burst` | 12 line-rate frames, eight bad-frame and four bad-FCS events, sticky IRQ and W1C | GMII 1000, CSR period 2 us |
| `tx_underflow` | Starvation, error on wire, discarded tail, sticky IRQ, exact recovery frame | GMII 1000, padding disabled |
| `enable_isolation` | RX disabled with TX active, TX stalled with RX active, re-enable and recovery | GMII 1000 |
| `mailbox_update` | Pending during long frame, rapid legal IFG writes, post-ACK wire gap | GMII 1000 |
| `reset_pending` | PHY-only reset of pending IFG request, retained IRQ, reset counters, replay and fresh frames | MII 10 |

The 21 scenarios are intended to run on all three CSR interfaces. The shared
packet oracle uses Python `binascii.crc32`, not RTL outputs. The underflow
scenario uses an explicit passive-wire subscriber for the abort and recovery
checks, since bytes after starvation are unspecified; other packet checks
use the native stream scoreboard. There is no physical CDC timing claim or
minimum code-coverage percentage. An explicit CSR clock override in
`event_burst` is a digital stress configuration, not a physical signoff point.
The reset test does not interrupt an active stream or CSR transaction.
A complete WSL run with the pinned tools is required to establish actual
PASS/FAIL outcomes for the expanded scenario inventory.

After generating and validating a fresh workflow workspace, run individual
scenarios with the native command, for example:

```bash
fx rtest --run --itf reg_iface --test mailbox_update --seed 1 --coverage --ws "$RUN" --isolated
```

Use the full Ethernet workflow to regenerate all 63 simulation Evidence
records. Shared scenario sources are part of each scenario's accepted
inputs, so existing runs cannot be reused as evidence for this revision.
