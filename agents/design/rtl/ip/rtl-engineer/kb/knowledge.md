# Functional RTL and integration

## Implementation

Separate datapath and control by responsibility rather than by a fixed
file count. Define arithmetic widths and signedness explicitly, including
intermediate products, rounding, saturation and overflow. Derive pipeline
latency, enable behavior and buffering from the actual throughput contract.
Handshake payload must remain stable while stalled when required by protocol.
Choose reset values and sequential state transitions deliberately. Use
`always_comb` with complete assignments and `always_ff` with nonblocking
assignments. Use lowRISC names, typed parameters and named connections.

Clock domains require explicit crossing analysis: a synchronizer is for an
appropriate single-bit signal, not an arbitrary bus. Transfer coherent words
using a reviewed handshake, FIFO or other appropriate protocol. Reset release
and cross-domain recovery are part of the design. Reuse an existing primitive
only after checking its contract, parameters, latency, reset and backpressure.
Avoid modifying upstream vendor sources to fit one IP.

## Integration

Keep one functional core and separate generated protocol frontends. CSR
bindings connect local register banks to the authored core. Bus adapters do not
supply implicit synchronization or device behavior. A parameterized public
port must retain its authored width expression, not a width resolved from a
default elaboration. Slang owns syntax, type resolution and elaboration; do not
write a competing SV parser. Keep include paths and ordered input units explicit
where default discovery is insufficient. Headers and memory data are authored
inputs, not independent compilation units.

Inspect Evidence after modifications. Acceptance means an authored snapshot,
not successful compilation; top generation is not simulation or signoff.
See [RTL core](../../../../../../docs/reference/04_rtl_design.md#rtl-design) and
[interface tops](../../../../../../docs/reference/04_rtl_design.md#rtl-design).

## References

- [lowRISC Verilog Coding Style](https://github.com/lowRISC/style-guides/blob/master/VerilogCodingStyle.md).
- [OpenTitan hardware documentation](https://opentitan.org/book/hw/): reusable IP, primitives and design descriptions.
- [PULP Register Interface](https://github.com/pulp-platform/register_interface).
- [Slang command reference](https://sv-lang.com/command-line-ref.html): native elaboration, AST/CST and dependency outputs.
