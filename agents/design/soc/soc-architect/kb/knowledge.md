# System composition

Use Config for system identity and clock/reset domains, `soc.hjson` for
component identities, parameters and endpoint bindings, and `xbar.hjson`
for connectivity and address windows. Avoid parallel address maps. Select
an actual protocol, access width, address aperture, buffering contract and
error behavior; no adapter implies automatic CDC. Parameter changes can
invalidate the historical qualification scope of a released IP.

A functional system model can be transaction-level Python, without an HDL
simulator. Separate expected behavior from bus timing and RTL implementation.
Cocotb BFMs exercise DUT pins in RTL simulation, rather than replace the
independent functional model. Use native Model/MTest when applicable, without
forcing modeling to depend on a completed RTL integration.

## References

- [FlexSoC SoC lifecycle](../../../../../docs/reference/13_soc_integration.md).
- [OpenTitan hardware](https://opentitan.org/book/hw/): reusable IP and TL-UL.
- [PULP Register Interface](https://github.com/pulp-platform/register_interface) and [AXI](https://github.com/pulp-platform/axi).
- [Ibex documentation](https://ibex-core.readthedocs.io/): native instruction/data interfaces and integration constraints.
- [lowRISC Verilog Coding Style](https://github.com/lowRISC/style-guides/blob/master/VerilogCodingStyle.md).
