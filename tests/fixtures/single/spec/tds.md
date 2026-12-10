# Configurable Adaptive FIR Equalizer IP — Technical design specification

## Scope and implementation status

This document defines the numerical and hardware contracts of the current
reference design, not the results of a qualification run. The CDS describes
the product need; the sections below resolve it into implementation details.
`requirements.yaml` defines atomic technical requirements and `testplan.yaml`
allocates existing executable cases. Evidence from a particular run remains
the authority for execution outcomes. Proposed extensions are not current
requirements. The file names in this document describe the current design;
the top-down refactoring of the models and RTL is a subsequent change.

## Functional architecture

```text
 input x --> delay line --> FIR MAC --> quantize --> output y
     |          |             ^                        |
     |          |             |                        v
     |          +-------> CMA gradient <---------- CMA error
     |                       |                         (R)
     v                       v
 power estimator ------> adaptation gate
                             |
                             v
                      gradient IIR filter
                             |
                             v
                      coefficient update ---> coefficient bank
                                                  |
                                                  +--> FIR taps
```

The equalizer is composed of a programmable FIR, an input-power estimator,
a constant-modulus error/gradient algorithm, an IIR gradient filter and a
coefficient update function. A control boundary schedules one accepted
sample at a time and publishes state through CSR snapshots. This is a
functional decomposition; the current folded implementation shares arithmetic
rather than instantiating a multiplier per function.

## TDS-001 — Blind equalization

CDS refs: CDS-001, CDS-003

The CMA criterion is `y*(R-y*y)` for a real sample, where R is the configured
target power. The FIR output is calculated before the update, using the old
tap vector. The update uses each delayed sample in the gradient. The
following equations are in integer codes; RNE is a right-shift with nearest,
ties-to-even rounding, and satN clamps to the signed N-bit range.

For each accepted sample:

1. Shift x into delay position zero; older samples move toward higher indices.
2. Compute `y = sat16(RNE(sum(w[k]*x[k]),16))` using the previous taps.
3. Update `P = P + RNE(x*x-P,power_shift)`.
4. If adaptation is enabled and `P >= threshold`, compute
   `e = RNE(y*(R-y*y),30)`, `g[k] = e*x[k]`,
   `v[k] = v[k] + RNE(g[k]-v[k],loop_shift)`, and
   `w_new[k] = sat18(w[k]+RNE(v[k],14+step_shift))`.
5. Publish y once; the next accepted sample uses the updated tap vector.

With default controls these shifts are 4, 2 and 3, respectively (the last
coefficient quantizer shifts by 17). `R=2^28` represents 0.25. No desired
signal is provided to the model or hardware. Independent transmitted symbols
are used only in the verification environment to measure convergence.

## TDS-002 — FIR arithmetic and representation

CDS refs: CDS-002

S(W,F) denotes a signed W-bit two's-complement integer scaled by `2^-F`.

| Quantity | Format | Notes |
| --- | --- | --- |
| Input and output | S(16,15) | Range -1 to 1 minus one LSB |
| Tap | S(18,16) | Range -2 to 2 minus one LSB |
| FIR product | S(34,31) | Exact sample times tap |
| FIR accumulator | S(40,31) | Eight products fit without intermediate rounding |
| Power and output energy | Q30, 32-bit signed storage | Nonnegative energy codes |
| CMA error | S(17,15) | RNE from the product with the Q30 energy difference |
| Gradient / filtered gradient | Q30 / S(40,30) state | One state per active tap |
| Arithmetic helper | Signed 64-bit | Widen before shift, clamp, then narrow |

Every right-shift quantizer uses nearest, ties-to-even, including negative
numbers. Sample and coefficient output quantizers saturate rather than wrap.
The newest sample is associated with tap zero. A reset reference delay line
is zero. Initial taps default to `[65536,0,0,0,0,0,0,0]` in integer codes.

## TDS-003 — Adaptation gate and modes

CDS refs: CDS-001, CDS-003

`ADAPT=0` selects programmable FIR operation; the committed coefficient vector
is unchanged by sample processing. The input-power estimator runs for every
accepted sample, including non-adaptive processing. With adaptation enabled,
compare the newly updated power to `POWER_THRESHOLD`; equality permits the
update. Below threshold, both the gradient filter state and all coefficients
hold. An all-zero active initial vector is invalid when adaptation is enabled.
The default threshold code is `2^20` (real power `2^-10`).

## TDS-004 — Configuration epochs

CDS refs: CDS-004, CDS-007

The CSR boundary separates editable shadow values from the active controls.
A commit is accepted only when the equalizer is idle, no snapshot is
requested simultaneously, active initial taps are nonzero if adapting, and
target power and threshold are in `[0,2^30]`. Rejected commands leave the
active configuration unchanged and set the sticky error. An accepted commit
clears the error and starts a new epoch: latch controls and taps; clear delay,
gradient, power, result and live counters. A new input cannot handshake on
the commit edge. Internal tap updates take multiple cycles, but no subsequent
sample or accepted snapshot sees a partially updated coefficient vector.

## TDS-005 — Streaming and scheduling

CDS refs: CDS-005, CDS-006

| Stream | Input / output signals | Transaction |
| --- | --- | --- |
| samples_in | `sample_i`, `sample_valid_i`, `sample_ready_o` | Rising `clk_i` with valid and ready |
| samples_out | `result_o`, `result_valid_o`, `result_ready_i` | Rising `clk_i` with valid and ready |

The producer must retain a pending input until handshake. The core accepts
only when idle and enabled, with no simultaneous commit. One sample is in
flight at a time. The Output state holds data and valid while ready is low,
without advancing coefficients or admitting a new input. The output count
matches accepted inputs after draining a normal epoch; reset can discard
in-flight work.

The `demo_core` CSR boundary instantiates the current `demo_equalizer` equalizer
module. The convergence instance `u_equalizer` contains `u_controller`
(`demo_equalizer_controller`) and `u_datapath` (`demo_equalizer_datapath`).
The controller owns Idle, Fir, Power, Energy, Error, Gradient and Output;
the datapath owns the tap index, committed state and all arithmetic.
Explicit phase enables connect them without adding a pipeline stage.
Fir iterates N times; adaptation adds Energy, Error and N Gradient cycles.
One signed 18x32 multiplier supplies FIR, power, energy, error and gradient
products. `fx_prim_ff` holds the quantized result. With N active taps the
input-handshake to output-valid latency is N+1 cycles without adaptation
(or below threshold), and 2N+3 cycles when adapting. With ready held high,
initiation intervals are N+3 and 2N+5 cycles, respectively. For N=8 these
are 9/19 cycles latency and 11/21 cycles initiation interval. The cycle
counts are derived from the RTL FSM. The authored `latency` scenario
checks input acceptance, settled output-valid and output transfer edges
with ready high for the eight-tap FIR-only and always-adapting modes.
These are simulation acceptance criteria, not physical timing results.
Stalls extend service time.

## TDS-006 — Parameters and software controls

CDS refs: CDS-006

| Elaboration parameter | Default | Implemented legal domain | Exercise in current tests |
| --- | --- | --- | --- |
| `NumTaps` | 8 | 1 through 8 | 4 and 8 |
| Sample / coefficient widths | 16 / 18 | Fixed RTL port and CSR formats | Default formats only |

The Python reference supports additional numerical formats (up to 32 taps,
sample width 2..16 with F=W-1, tap width 3..18 with F=W-2). This is a model
capability, not an RTL guarantee. C and Octave use the default widths and tap
count. All three default-format models use integer-code semantics.

The authored `design/rtl/csr/demo.hjson` defines the canonical register map;
generated RTL, C/Python accessors and bus wrappers must agree with it.

| Shadow controls | Default code | Meaning |
| --- | --- | --- |
| `CTRL.EN`, `CTRL.ADAPT` | 1, 1 | Committed processing and adaptation enable |
| `ADAPT_CFG.STEP_SHIFT` | 3 | Adaptation step `2^-shift` |
| `ADAPT_CFG.LOOP_SHIFT` | 2 | Gradient IIR gain `2^-shift` |
| `ADAPT_CFG.POWER_SHIFT` | 4 | Power estimator gain `2^-shift` |
| `TARGET_POWER.VALUE` | 268435456 | Q30 target |
| `POWER_THRESHOLD.VALUE` | 1048576 | Q30 power gate |
| `TAP_INIT_0..7.VALUE` | 65536, then zeros | S(18,16) initial taps |

All three shifts are unsigned 4-bit values (0..15). The HJSON defines exact
field positions, widths, access permissions and shadow reset values. The
software-visible tap capacity remains eight even for a smaller core; only
active entries are loaded and inactive snapshot slots read zero.

## TDS-007 — Snapshot, reset and diagnostics

CDS refs: CDS-004, CDS-007

`COMMAND` is a write-only external register (`wo`, `hro`, `hwext`, `hwqe`).
RegGen delivers data and qualified strobe on the accepted local write edge;
software must not read the command register. Use `STATUS.BUSY` and
`STATUS.ERROR` for control. Program the shadow controls and `TAP_INIT_k`,
write `COMMAND.COMMIT=1`, then check status. At idle request
`COMMAND.SNAPSHOT=1`; the next bus transaction may read the captured state.
The same logical access is available through Reg Interface, TL-UL and AXI-Lite.

| Snapshot register | Definition |
| --- | --- |
| `TAP_ACTIVE_0..7` | Active tap codes, zero for inactive slots |
| `LAST_RESULT` | Last computed output code |
| `SAMPLE_COUNT` | Accepted input samples |
| `UPDATE_COUNT` | Completed coefficient-vector update passes |
| `SAT_COUNT` | Output or individual tap clipping events |

Counters wrap modulo 2^32. Snapshot values stay unchanged until a new
snapshot or reset; commit clears live state, not the previous snapshot.
`clk_i` is the only clock, `rst_ni` is asynchronous active-low. Reset
leaves active processing disabled, initializes the impulse coefficient and
clears live state, snapshot and error. The shadow reset defaults are separate
from the active enable; an explicit commit is required to begin processing.

## TDS-008 — Numerical acceptance and model hierarchy

CDS refs: CDS-008

The public model entrypoint is `design/model/demo_model.py`. The current
`FixedAdaptiveEqualizer` class composes all equalizer functions in one reference; `FloatAdaptiveEqualizer`
is a separately formulated floating-point convergence reference. The model
advances on accepted input samples, not clock edges or CSR accesses. C and
Octave implement default-format equivalents. The immutable
`dv/model/known_vectors.csv` contains 1,024 inputs, outputs and tap vectors;
all three language tests compare each output and every tap update.

The blind acquisition experiment uses independent BPSK symbols ±0.5,
16,384 samples per seed (1, 7, 23), channel `[1,0.35,-0.15]`, no additive
noise and default settings. Over the final 1,024 samples:

| Metric | Acceptance criterion |
| --- | --- |
| Equalized MSE against transmitted symbols | < 0.0002 |
| Unequalized / equalized MSE ratio | > 100 |
| Fixed / floating output RMS deviation | < 0.001 |
| Completed adaptation updates (whole run) | > 16,000 |

Frozen FIR tests check asymmetric impulse coefficients, negative ties-to-even
rounding, analytic magnitude response and signed saturation. Low-power and
invalid initial-vector cases exercise the adaptation gate. The RTL long
acquisition uses independently authored stimulus of the same class and
compares the output and final state to the fixed-point model; it does not
repeat the L1 statistical acceptance calculation.

## TDS-009 — Verification boundaries and outstanding acceptance

CDS refs: CDS-005, CDS-006, CDS-007, CDS-008

Existing RTL scenarios exercise positive/negative data, adaptation, impulse
response, low signal, clipping, backpressure, smaller tap count, valid
recommit and coordinated reset. They check output transactions plus final
active taps, result and counters through real generated CSR accessors. The
scope of each case is declared in the testplan. A linked scenario is not
proof of every possible case of its requirement.

Low-signal cases check unchanged taps and update counts; a separate
internal gradient-state check is still needed. Additional verification is
needed for all legal tap counts and shifts, parameter rejection, disabled
processing, counter wrap, coefficient clipping extremes, and random stalls
or reset during in-flight work. `invalid_commands` checks independent
invalid target, threshold, zero adaptive taps, simultaneous commands and
busy commit/snapshot requests, sticky error, snapshot preservation and
subsequent bit-exact processing. Authored cases are not evidence of PASS
until simulated. The future characterization will
measure convergence under additional channels and configurations separately
from acceptance. No physical timing, area or power signoff is claimed.

The folded scheduler separates next-state logic from the state register,
active controls and datapath. Separate FPV checkers under `dv/rtl/formal/`
express output stability, tap-index bounds and idle-only commits; they are
not included or proven by the current functional flow. See
`docs/rtl/coding_style.md` for the RTL conventions.
