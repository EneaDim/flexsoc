# Technical references

- [Stage guide](../../../../docs/reference/09_physical_implementation.md) and the public CLI help.
- The current accepted workspace inputs, native tool logs and package-owned templates.

The pinned executable and its actual reports are the sources of truth.

## Physical engineering

Global routing estimates resources; detailed routing solves concrete geometry
and reports repair iterations. Overflow zero does not establish detailed or
foundry DRC closure. Review native peak memory and runtime before increasing
workers; change one physical variable at a time against the same netlist,
constraints and PDK. Preserve missing QoR as unavailable and disclose antenna
warnings. Do not reduce convergence effort solely to claim faster runtime.

- [ORFS flow variables](https://openroad-flow-scripts.readthedocs.io/en/latest/user/FlowVariables.html).
- [Global routing](https://openroad.readthedocs.io/en/latest/main/openroad/grt/README.html).
- [Detailed routing](https://openroad.readthedocs.io/en/latest/main/openroad/drt/README.html).
