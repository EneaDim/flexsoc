# Technical references

- FlexSoC: `docs/reference/04_rtl_design.md` and `docs/reference/05_structural_verification.md` and the selected stage CLI help.
- Slang: https://www.sv-lang.com/ (elaboration and AST).
- Verilator: https://verilator.org/ and Verible: https://chipsalliance.github.io/verible/ (native lint).
- OpenTitan and lowRISC: https://opentitan.org/ and https://github.com/lowRISC/style-guides (RTL conventions and synchronization primitives).
- OpenSTA: https://github.com/parallaxsw/OpenSTA (later timing analysis, not SDC generation).

Use the pinned toolchain and actual primitive implementation. Structural
recognition is not a proof of metastability, reset ordering or timing closure.

## Large structural results

CDC and RDC summaries and CLI JSON can use `flexsoc.crossing.references.v1`.
Decode with `flexsoc.tasks.dv.rtl.crossing.encoding.unpack_document`; the Python
Result API already exposes the expanded logical fields. Coordinates and ordered
sets are shared without removing findings. Use a finding ID for full trace
inspection; rule previews are bounded. Review ledger v3 is lossless and older
ledgers are read without migration. Never bypass a rule or accept a review for
performance reasons.
