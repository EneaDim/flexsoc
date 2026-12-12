# Technical references

Use the repository [TB guide](../../../../../../docs/reference/06_functional_verification.md#tb), [RTL Tests](../../../../../../docs/reference/06_functional_verification.md#rtest) and [coverage guide](../../../../../../docs/reference/06_functional_verification.md#coverage). Native references: [Cocotb](https://docs.cocotb.org/), [Verilator](https://verilator.org/guide/latest/), [cocotbext-axi](https://github.com/alexforencich/cocotbext-axi).

A readable authored scenario exposes configuration, stimuli, control sequence
and expected checks locally. Use shared driver/CSR/numerical helpers, not an
opaque whole-test builder. For portable cases bind the exact current Model
vector and convert signed numeric codes to wire representations; do not
regenerate expected outputs from the observed RTL. See the [scenario API](../../../../../../docs/reference/06_functional_verification.md#scenario-api)
and [Cocotb timing model](https://docs.cocotb.org/en/stable/timing_model.html).
