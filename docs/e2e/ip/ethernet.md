# 🌐 Ethernet MAC — packet oracle and multi-clock integration

Use [Ethernet authored sources](../../../tests/fixtures/ethernet/README.md)
and the [TDS](../../../tests/fixtures/ethernet/spec/tds.md). Follow the
[manual lifecycle](lifecycle.md) with `PROFILE=ethernet` and `SCOPE=tlul`
or `all`. The fixture implements a digital MAC; PHY analog behavior,
board-level electrical compliance and full Ethernet standards certification
are outside this exercise.

## Architecture and timing contract

```mermaid
flowchart LR
    CSR[CSR domain] <--> C[Configuration and event transfer]
    C <--> TX[TX datapath]
    C <--> RX[RX datapath]
    IN[Packet stream] --> TX
    TX --> PHY[GMII/MII boundary]
    PHY --> RX
    RX --> OUT[Packet stream]
```

Read the Config and TDS: main CSR clock, GTX clock, receive clock and MII TX
clock are distinct declared inputs. For this lab the unspecified main period
is explicitly set to 10 ns before L1; PHY periods remain 8, 8 and 40 ns.
DUT-produced TX/RX clocks are observed at the bound interface, not driven as
independent inputs. External CSR and PHY resets can assert independently;
the mailbox/event transport has its own release synchronization contract.
Draw the ownership of each state and each crossing before implementing RTL.

## Functional model and independent packet checks

Read `ethernet_model.py`: `encode_tx`, `decode_rx`, `crc32_eth`,
`mii_low_nibble_first` and the speed configuration are independent packet
semantics. For a known-answer CRC-32 check, the ASCII bytes `123456789` give
`0xCBF43926` under the reflected Ethernet CRC convention; little-endian FCS
octets are `26 39 F4 CB`. The packet oracle accounts for minimum frame size,
padding, preamble/SFD, FCS and inter-frame gap. A model PASS is not a check
of PHY clock edges, signal widths or actual flow-control timing.

Trace the allocated packet requirements through the actual Testplan to
named model cases and RTL scenarios; separately examine register-level
allocations. Run lifecycle sections 1–4. Inspect the native Python tests
and report, including corrupted FCS and packet boundary cases. Preserve
byte ordering and the actual frame definition when writing expectations.

## RTL and verification

Run sections 5–7. Inspect `ethernet_core.sv`, `ethernet_tx.sv`,
`ethernet_rx.sv`, `ethernet_phy_if.sv` and the helper modules. Identify which
logic computes CRC, changes data width/rate and communicates events to the
CSR domain. Read actual generated CSR configuration and stream bindings.
The RTL scenarios exercise GMII/MII, speed, CRC, padding, malformed frames,
backpressure and PHY-only reset recovery. `TX_ENABLE_PADDING` is an explicit
scenario parameter; a default-parameter structural report cannot attest
all parameter variants.

Start with `reset_defaults`, then run the accepted catalogue. Use the waveform
and `control.jsonl` to correlate packet boundaries and error/interrupt events.
For CDC/RDC inspect the actual clock/reset reconciliation, mailbox/event
paths and reset release guards. A bus of individually synchronized bits is
not a coherent word transfer; justify each review against its actual protocol
and environment. Coverage diagnostics and residual obligations remain visible.
Do not treat SDC as physical timing closure or bulk acceptance as signoff.

## Release handover

Finish sections 8–10. Require actual PASS of every scenario for each selected
transport and current eligible CSR proofs. Inspect Trace and the scope of
L2. Save, Load, measure the compressed release size and rerun `reset_defaults`
on the restored copy. Explain what additional integration checks are needed
for a particular PHY, board clock/reset topology and packet workload. Do not
claim physical or link compliance from this L2 package.
