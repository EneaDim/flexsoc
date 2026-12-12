# 🔧 Authored SystemVerilog design rules

[📚 Documentation](../readme.md) · [📖 Development guide](readme.md)

*SystemVerilog · Authoring and verification boundaries*

**🎯 At a glance.** Write readable authored RTL with explicit timing, arithmetic and protocol semantics.

**🎓 Learning objectives.** Apply naming, state/datapath, signed arithmetic and transfer rules while preserving vendor and generated boundaries.

## 🧭 In this chapter

- [🔧 Required conventions](#required-conventions)
- [🔧 Scope and compatibility exceptions](#scope-and-compatibility-exceptions)
- [🛡️ Formal property conventions](#formal-property-conventions)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **Sequential vs combinational** | Separate state updates from next-state logic; use correct assignment semantics. |
| **Numeric and interface contract** | Explicit widths, sign, rounding and handshake behavior. |
| **Verification** | Keep authored formal properties separate from functional RTL; preserve structural guards. |

> [!IMPORTANT]
> Preserve the existing engineering contracts and stage ownership. See [AGENTS.md](../../AGENTS.md) for the permanent contributor rules.

The reference for new authored RTL is the **lowRISC Verilog Coding Style
Guide** (lowRISC contributors, [upstream guide](https://github.com/lowRISC/style-guides/blob/master/VerilogCodingStyle.md)).
The following project rules apply its design and readability principles to
FlexSoC reference IP. The upstream guide remains authoritative for details;
this is a local summary, not a relicensed copy of that document.

<a name="required-conventions"></a>

## 🔧 Required conventions

- Use SystemVerilog-2017, one module/package per matching `.sv` file, ASCII,
  LF, two-space indentation, four-space continuations and at most 100 columns.
- Use descriptive lower_snake_case signal/module names and UpperCamelCase
  structural parameters; explicitly type parameters and constants. Document
  legal values and use elaboration checks. Do not advertise unsupported widths.
- Group ANSI port declarations by clock/reset, configuration, interfaces and
  telemetry. Use named parameters and ports, explicit no-connects and consistent
  hierarchical naming. New clock/reset ports use `clk_<domain>_i` and
  `rst_<domain>_ni`; the single-domain names are `clk_i` and `rst_ni`.
- Use `always_comb` for combinational equations with blocking assignments;
  use `always_ff` with nonblocking assignments and active-low asynchronous
  reset for state. Separate FSM next-state logic from the state register and
  datapath updates. Give enums named four-state storage types (`*_e`).
- Prefer existing primitives when their reset and enable semantics match.
  Separate arithmetic functions with real ownership, not arbitrary wrappers.
  Explicitly size signed operations, document fractional bits and quantizers.
- Make transfer ownership and enables obvious. Hold output payload during
  backpressure; advance sample-indexed algorithms only on accepted samples.
  Use library CDC FIFOs for multi-bit payloads, and only synchronize single
  bits directly. Document reset coordination and overflow recovery.
- Use section comments to explain responsibilities, arithmetic and protocol
  invariants rather than repeating individual assignments. Comments are English.
- Keep authored functional RTL free of SVA, formal assumptions, cover
  properties and assertion macro calls. Retain structural parameter guards
  with explicit conditional `$fatal` checks, independent of assertion enable.
  Author verification properties in the separate formal source set and bind
  them to the DUT; do not insert checker instances into design hierarchy.
  Functional simulation, lint, formal proof and CDC/RDC signoff are separate.

<a name="scope-and-compatibility-exceptions"></a>

## 🔧 Scope and compatibility exceptions

The rules apply to newly authored reference DSP RTL. They do not rename or
reformat imported vendor IP, existing shared primitives, generated RegGen
packages, generated wrappers, or the independent Ethernet fixture. Preserve
public interface compatibility outside the expressly migrated fixtures.
Generated CSR package imports in the Core ANSI header follow the existing
FlexSoC Top-generation contract; explicit imports are preferred for local
arithmetic helpers.

Directly connected primitive pin names remain as supplied.
The existing `reg2hw`/`hw2reg` interface names on Single are part of the Config
binding. Parameters are explicitly typed; signed `int` parameters are retained
where existing arithmetic and the parameter-forwarding contract use signed
integers. Legal ranges are guarded in the Core.

See the fixture TDS files for the exact DSP architecture, transaction timing,
configuration, fixed-point contracts and reset policies. Changing coding style
must not relax the independent model/RTL scoreboard or the immediate CSR
snapshot checks. Re-run the real three-transport regressions after any RTL
refactor, even when the arithmetic is mathematically unchanged.

<a name="formal-property-conventions"></a>

## 🛡️ Formal property conventions

Follow [OpenTitan assertion conventions](https://opentitan.org/book/hw/formal/)
and its [FPV source layout](https://opentitan.org/book/util/fpvgen/), with a
stricter local separation of all verification properties from authored RTL:

- `dv/rtl/formal/vip/<target>_assert_fpv.sv`: checker module.
- `dv/rtl/formal/tb/<target>_bind_fpv.sv`: explicit named bind connections.
- Include the existing `prim_assert.sv` and use `ASSERT`, `ASSUME` and `COVER`
  where appropriate, with explicit clocks and active-high reset expressions.
  Use descriptive UpperCamelCase names and `_A`, `_M`, `_P`, `_S` suffixes
  for assertions, assumptions, properties and sequences respectively.
- Do not use blanket assumptions to hide a failing assertion. Establish the
  intended environment, reset constraints and proof obligations independently.
- Neither the normal RTL filelist nor the Cocotb Makefile includes this source
  set. No automatic bind, proof or formal Evidence is implied.

The existing shared macro dispatcher selects dummy macros for Verilator and
Slang. Do not silently override it, or add duplicate local assertion macros.
The FORMAL stage selects and validates a real supported backend.

The
previous Verilator 5.050 inline SVA/coverage issue
([#7898](https://github.com/verilator/verilator/issues/7898)) is not a reason to
change functional RTL or weaken any property. The dynamic flow no longer
explicitly enables `--assert` solely for the DSP checks. Keep coverage and
independent functional checks unchanged. A source/layout test is not a proof.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. What happens to a held payload under backpressure?
2. Why must a signed expression be explicitly sized?
3. Which verification properties belong outside the functional design hierarchy?

[↑ Return to the chapter index](readme.md)
