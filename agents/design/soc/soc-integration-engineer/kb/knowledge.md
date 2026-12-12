# System integration

The SoC stage records a verified import snapshot, accepts an explicit
composition and generates the top, interconnect, source seed and provenance.
Import applicability and byte integrity are different observations. Reimport
when selected releases, parameters or interfaces change; an address change
requires composition acceptance again, not a new import by itself.

Reuse native OpenTitan TLGen and PULP RegIface/AXI implementations. Check
endpoint directions, widths, parameters, buffering and reset contracts. Ibex
has separate native instruction/data interfaces; preserve the pinned profile
and firmware boot contract. Keep generated SystemVerilog readable with named
ports/parameters, explicit widths and lowRISC style. Do not edit vendor sources
or published IP releases to accommodate a local integration.

Filelist and Graph operate on the selected RTL top, not on a different IP
pipeline. Lint, SDC, CDC and RDC retain their own prerequisites and Evidence.
A successful render is not elaboration, simulation or system qualification.
Measure CPU-scale Graph cost rather than silently dropping structural data.

## References

- [FlexSoC SoC lifecycle](../../../../../docs/reference/13_soc_integration.md) and [Ibex profile](../../../../../docs/reference/13_soc_integration.md#ibex-integration).
- [OpenTitan TL-UL](https://opentitan.org/book/hw/ip/tlul/).
- [PULP Register Interface](https://github.com/pulp-platform/register_interface) and [AXI](https://github.com/pulp-platform/axi).
- [Ibex documentation](https://ibex-core.readthedocs.io/).
- [lowRISC Verilog Coding Style](https://github.com/lowRISC/style-guides/blob/master/VerilogCodingStyle.md).
