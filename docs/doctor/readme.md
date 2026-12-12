# 🩺 Doctor — native toolchain inspection

Run `fx doctor --show` or `fx doctor --show --json` to inspect installed tools
against the pinned toolchain; use `fx doctor -h` for the actual options.
Doctor inspects real executables and versions without installing or repairing
tools or requiring an authored design. Missing, mismatched and unverified tools
must remain visible. A successful tool probe is not a technical design result.
Source pins are compared with the reported Git revision (including OpenROAD's
bare hash). In headless environments GTKWave uses `xvfb-run` when installed;
without a usable version banner its status remains UNKNOWN.
See [execution](../architecture/execution.md) and `tests/unit/core/toolchain/`.
