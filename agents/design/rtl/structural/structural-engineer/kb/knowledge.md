# Technical references

- FlexSoC: `docs/reference/04_rtl_design.md` and `docs/reference/05_structural_verification.md` and the selected stage CLI help.
- Slang: https://www.sv-lang.com/ (elaboration and AST).
- Verilator: https://verilator.org/ and Verible: https://chipsalliance.github.io/verible/ (native lint).
- OpenTitan and lowRISC: https://opentitan.org/ and https://github.com/lowRISC/style-guides (RTL conventions and synchronization primitives).
- OpenSTA: https://github.com/parallaxsw/OpenSTA (later timing analysis, not SDC generation).

Use the pinned toolchain and actual primitive implementation. Structural
recognition is not a proof of metastability, reset ordering or timing closure.
