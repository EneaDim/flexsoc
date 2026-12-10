# 🧪 First native RTL simulation

Complete [Load a release](load_release.md) in the same shell and require a
current L2/all GPIO attestation before proceeding. The accepted RTL, Filelist,
Graph, TB, model, CSR map and scenarios are already restored. This exercise
proves that the snapshot is reusable without regenerating upstream artifacts.
Use a matching Slang/Verilator/Cocotb toolchain.

```bash
fx lint --run --tool slang --itf tlul --isolated
fx lint --show --tool slang --itf tlul --isolated
fx rtest --run --test smoke --coverage --itf tlul --isolated
fx rtest --show --test smoke --itf tlul --isolated
fx rtest --report --test smoke --itf tlul --isolated
fx coverage --run --itf tlul --isolated
fx coverage --summary --itf tlul --isolated
```

The smoke scenario checks reset, drives GPIO inputs, writes the register
through TL-UL and checks the output, output enable and readback. Inspect the
recorded native outcome, positive functional check count and zero failed
checks. The report is derived from actual recorded results; it is not itself
an execution. Coverage merges eligible instrumented databases, including any
other current restored runs; a smoke test alone is not full verification.

If compilation fails, inspect the reported `sim.log` and Filelist/Graph
freshness. Do not treat a simulator exit as a functional check. If a viewer is
installed, consult the [waveform guide](../dv/rtl/functional/results.md). For
complete scenario and closure methodology, follow [Functional verification](../tutorials/verification/functional.md).
