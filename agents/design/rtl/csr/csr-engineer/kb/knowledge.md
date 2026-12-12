# Register architecture and access semantics

## Contract

HJSON is the authored source of register metadata. A bank is an IP-relative
address space, not necessarily a clock domain. Document offset, alignment,
width, field positions, reset values, reserved bits and software/hardware
ownership. Define atomicity and concurrent hardware/software update priority
where behavior is shared. Write strobes and read side effects are part of the
functional contract, not implementation details to infer from field names.

Distinguish ordinary RW configuration from W1C event flags, read-clear status,
write-only commands and hardware-updated counters. An indiscriminate RMW can
clear pending events or overwrite a concurrent hardware update. Build explicit
write values/masks; the generated Python field encoder starts from reset
values, not live state. The C driver supplies raw aligned 32-bit MMIO accesses,
not barriers, locking or a device initialization sequence. The system owns
instance base addresses and ordering. The native generated driver cannot infer
Ethernet or UART operating procedures from a register list.

## Integration and verification

Use the bank's clock/reset and explicit reg2hw/hw2reg interface. A protocol
adapter does not implement CDC. Establish reset consistency, write masks,
readback, permission errors, hardware updates, side effects and interrupt
status/enable/clear behavior in the verification plan. Include invalid addresses
and simultaneous update cases where applicable. Keep authored register maps
separate from generated RTL, header, Python map, documentation and SystemRDL.

FlexSoC acceptance checks HJSON syntax and basic structure; RegGen owns the
native register semantics. Generation does not establish functional success.
See [CSR guide](../../../../../../docs/reference/04_rtl_design.md#csr).

## References

- [OpenTitan RegGen](https://opentitan.org/book/util/reggen/index.html): register metadata and access semantics.
- [PULP Register Interface](https://github.com/pulp-platform/register_interface): protocol-independent register transport.
- [lowRISC RTL style](https://github.com/lowRISC/style-guides/blob/master/VerilogCodingStyle.md): hardware conventions.
