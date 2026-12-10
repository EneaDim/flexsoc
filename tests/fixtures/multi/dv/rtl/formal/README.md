# Formal property verification sources (not yet qualified)

These authored verification sources are consumed by the independent FlexSoC FORMAL
stage. They are **not** compiled by `fx rtl`, `fx flist`, `fx tb` or `fx rtest`;
the tutorial workflow accepts them but runs only CSR proofs by default.
Run `fx formal --run --scope ip --itf reg_iface` explicitly to exercise them.
No formal result, coverage or Evidence is produced by the presence of these files.

## Source sets

- `vip/`: reusable assertion modules with explicit observed ports.
- `tb/`: SystemVerilog `bind` directives, connected in the target scope.

Use named native SystemVerilog assertions and covers. The shared primitive
library and production RTL remain unchanged. The backend builds its own
compilation unit with the selected checker and bind sources. It reports actual
native proof, failure, reachability and Evidence separately. A checker bound at a leaf may require environment assumptions:
- `SampleStable_A` relies on the upstream FIFO retaining a stalled word.
- Timing recovery assumes the documented one-commit-per-reset epoch.
- The frontend requires coordinated FIFO endpoint resets.

Do not assume the DUT obligations merely to obtain a proof. These constraints
need an explicit harness and separate qualification; they are not yet authored
as assumptions. The functional scoreboard and CSR checks remain independent.

## Integrated proof plan

`formal.json` divides the existing checker/bind pairs into `ip_frontend`,
`ip_gearbox`, `ip_unpacker` and `ip_timing`. Each objective uses the actual
interface top with its original parameters, complete RTL filelist and
coordinated startup reset environment. No checker or cover is removed. The
frontend and gearbox cover search has an explicit 192-step / 300-second
budget because loss and backpressure require filling the real FIFO.
The four objectives must all close before optional IP acceptance; they are
not required for L2. Integrated Multi previously produced inconclusive proofs
and timeouts; the local Gearbox/Unpacker diagnostics do not close this plan.

## Bound targets

- `demo_timing_recovery`: `vip/demo_timing_recovery_assert_fpv.sv`, `tb/demo_timing_recovery_bind_fpv.sv`.
- `demo_gearbox`: `vip/demo_gearbox_assert_fpv.sv`, `tb/demo_gearbox_bind_fpv.sv`.
- `demo_unpacker`: `vip/demo_unpacker_assert_fpv.sv`, `tb/demo_unpacker_bind_fpv.sv`.
- `demo_rx_frontend`: `vip/demo_rx_frontend_assert_fpv.sv`, `tb/demo_rx_frontend_bind_fpv.sv`.
