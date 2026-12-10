# 🔌 UART — serial framing, FIFO ownership and reusable RTL

Use [UART authored sources](../../../tests/fixtures/uart/README.md) and the
[TDS](../../../tests/fixtures/uart/spec/tds.md). Follow the [manual lifecycle](lifecycle.md)
with `PROFILE=uart` and `SCOPE=tlul` or `all`. The peripheral supports transmit,
receive, programmable timing/parity, loopback and an optional native bus-host
profile. Do not conflate ordinary peripheral qualification with the host
configuration needed by a processorless SoC.

## Product contract and decomposition

```mermaid
flowchart LR
    SW[CSR access] --> RF[Register core]
    RF --> TXF[TX FIFO]
    TXF --> TX[TX serializer]
    TX --> W[Serial TX]
    RX[Serial RX] --> Q[Input qualification and receiver]
    Q --> RXF[RX FIFO]
    RXF --> RF
    RF --> N[Baud and parity configuration]
    N --> TX
    N --> Q
    RXF --> H[Optional host state machine]
    H --> TXF
    H <--> M[Native request/response bus]
```

A frame comprises start, data LSB-first, optional parity and stop; an 8N1
frame carries eight payload bits over ten bit intervals. At nominal 115200
baud, a bit takes about 8.68 microseconds (derive clock/NCO details from the
TDS). Receiver sampling, framing error and FIFO effects are cycle-domain
requirements. Serial framing and host protocol semantics can be modeled
without modelling the CSR transport or receiver sample phase.

## Model and testplan

Trace TDS-001/003/004 into the exact model and RTL allocations. Inspect
`parity_bit`, `uart_frame`, `HostRequest` and `HostResponse` in the reference
model. Calculate parity for `0xA5` (four ones, even parity bit zero, odd parity
bit one) and predict the bit order separately. Check request encoding, byte
enable and alignment semantics against TDS-009, not against the host RTL
state machine. Run lifecycle sections 1–4 and distinguish independent model
results from register and wire-level tests.

## Microarchitecture and native verification

After CSR generation, examine `uart_core.sv`, `uart_rx.sv` and `uart_tx.sv`.
Identify the serial timing accumulator, FIFO boundaries, ownership of FIFO
push/pop, error and status fields, and the optional host request/response
state machine. A FIFO reset and a normal push/pop on the same boundary must
obey the documented priority; this is a hardware sequencing issue, not
merely a data-model result. Drive the external wire in `tx_serial`,
`line_loopback`, `parity_error`, `framing_error`, `noise_filter` and `rx_fifo`;
follow the authored sequence and oracle in `common.py`. Host scenarios include
`host_ownership`, `host_boot`, `host_alignment`, `host_byte_enable`,
`host_read` and `host_write`. The generated RTL testbench binds real signals;
it does not substitute a serial loopback Python peripheral for the RTL.

Run sections 5–7 of the lifecycle. Use the actual clock and reset bindings;
observe frames, FIFO and status events in the waveform and compare against
expected sampling times. Structural and CSR Formal proof scope normally
elaborates `EnableHost=0`; host scenarios explicitly exercise the alternate
parameterization. Review findings and do not infer structural/proof closure
for `EnableHost=1` from the default top. Measure coverage and preserve each
scenario's parameter and configuration in its recorded result.

## Release handover and system boundary

Complete sections 8–10. Record the scoped qualification and demonstrate
restored `smoke`, then choose a host scenario for extra development testing if
needed. Document what the system must supply (clock, reset, serial peer and
native bus binding). In the [processorless SoC](../soc/processorless.md) UART
is an actual bus master; address routing, request ownership and peripheral
transactions must be checked there, not assumed from the UART attestation.
