# Formal property verification sources (not yet qualified)

These authored verification sources are consumed by the independent FlexSoC FORMAL
stage. They are **not** compiled by `fx rtl`, `fx flist`, `fx tb`, `fx rtest`,
or the existing tutorial workflow. No formal result, coverage or Evidence is
produced by the presence of these files.

## Source sets

- `vip/`: reusable assertion modules with explicit observed ports.
- `tb/`: SystemVerilog `bind` directives, connected in the target scope.

Use named native SystemVerilog assertions and covers in this formal-only
source set. Production `prim_assert.sv` and vendor sources are unchanged.
The authored checker is an optional IP example; the L2 policy requires CSR
proofs, not these functional IP properties. Run it explicitly:

```bash
fx formal --run --scope ip --itf reg_iface
```

`CommitIdle_A` constrains the CSR-to-equalizer boundary; a standalone
equalizer proof needs a demonstrated upstream idle-only commit guarantee.
Do not assume the DUT obligations merely to obtain a proof. The functional
scoreboard and CSR checks remain independent.

## Bound targets

- `demo_equalizer`: `vip/demo_equalizer_assert_fpv.sv`, `tb/demo_equalizer_bind_fpv.sv`.

The convergence target `demo_equalizer` now composes `u_controller` and
`u_datapath`. The bound tap index remains explicitly wired to the
actual datapath index; the original ports and property expressions are
unchanged. Re-run the independent proof after the source-closure change.
