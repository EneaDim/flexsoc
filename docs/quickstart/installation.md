# ⚙️ Install and inspect the engineering environment

Use Linux or WSL from a checkout of FlexSoC. The Python environment is locked
with uv; native tools are separate executables. Do not mix tool revisions with
those recorded by an imported qualified release.

```bash
make setup
source .venv/bin/activate
fx -h
fx doctor --show
fx doctor --show --json
```

`make setup` installs the Python environment, not the native EDA toolchain.
Doctor reports actual installed versions; it neither installs nor repairs
anything. Compare the output against the tools needed by your intended flow:
Python for GPIO L1; GCC and Octave for multi-language model tests; RegGen,
Slang, Verilator, Cocotb and pinned Formal tools for full L2. SoC firmware
also needs an RV32-capable bare-metal compiler. The [deployment guide](../../deploy/readme.md)
describes the complete container, including the immutable digest after a
successful native build. Do not use an unresolved image lock.

Inspect `fx <stage> -h` before using unfamiliar options. Stage invocations
return technical results, while `--summary` and `--show` inspect recorded
results. `--json` is suitable for automation. No upstream work is implicit.

A workspace is an isolated engineering project, not the repository itself.
Use the shell-local `FLEXSOC_WS` or a one-command `--ws`; `--isolated` prevents
remembered CLI options from affecting a command. See the [workspace reference](../workspace/readme.md).

Continue with [First IP](first_ip.md), which does not require the native RTL
toolchain. To validate a native installation, use the [test guide](../../tests/readme.md)
and `--require-eda`; a skipped native test is not a passing native test.
