# Configurable Complex Receiver Timing Recovery IP — Technical design specification

## Scope and implementation status

This document resolves the product needs in the CDS into a numerical and
hardware integration contract for the current reference implementation.
Qualification is recorded by actual Evidence, not by this document. The
requirements and testplan identify verification obligations; a linked case
is not proof of every allowed configuration. Candidate product extensions
are explicitly outside the current acceptance baseline.

## Functional and hardware architecture

```text
 TX clock:   external TX I/Q -> async FIFO --------+
                                                   v
 ADC clock:  external ADC I/Q ----------------> source mux
                                                   |
                                            integer gearbox
                                                   |
                                             async FIFO
                                                   |
 DSP clock:                                    unpacker
                                                   |
                                           linear interpolator -> symbols I/Q
                                                   |       ^
                                             Gardner TED   |
                                                   |       |
                                               PI filter -> NCO
```

The receiver front-end owns sample routing, buffering, lane order and loss
accounting. The timing subsystem owns the accepted-sample time axis, complex
interpolation, Gardner error, loop filter and sampling-position scheduler.
The numerical model consumes ordered complex samples, independent of FIFO
implementation, clocks or hardware transaction latency.

## TDS-001 — Shared complex interpolation

CDS refs: CDS-001

I and Q are signed S(16,15) values. S(W,F) denotes a signed W-bit integer
scaled by `2^-F`. Sampling position is an absolute signed Q20 code; the
fractional position `mu` lies in `[0,2^20)`. Linear interpolation uses the
same fraction for both components:

`y = sat16(x0 + RNE((x1-x0)*mu,20))`.

The half-open interval `[n-1,n)` becomes available only when sample n has
been accepted. The first accepted sample initializes the left endpoint.
An exact right endpoint belongs to the next interval. The widened sample
difference is 17 bits and the signed interpolation product is 17x21. RNE
means nearest, ties-to-even; sat16 clamps signed endpoints. No output is
produced for a midpoint event; the interpolated I/Q pair is retained for
the next timing error observation.

## TDS-002 — Blind timing loop

CDS refs: CDS-002, CDS-001

Let `p[k]` be the symbol position in integer Q20 units, and let S be nominal
samples per symbol. The next midpoint is the floored mean of consecutive
symbol positions, `(p[k]+p[k+1])/2`, not a fixed nominal half-period. The
Gardner detector uses the previous and current symbols and this midpoint:

`e = (Iprev-Icur)*Imid + (Qprev-Qcur)*Qmid`.

The first symbol produces zero error. Each product is signed 17x16; the
sum is Q30. The loop filter and NCO use signed 64-bit arithmetic:

- `integral_next = clip(integral + RNE(e,10+ki_shift), ±integral_limit)`
- `correction = clip(integral_next + RNE(e,10+kp_shift), ±step_limit)`
- `p[k+1] = p[k] + S*2^20 + correction`

Default S=4, kp_shift=2, ki_shift=9, integral_limit=41943 (approximately
0.04 sample/symbol), step_limit=209715 (approximately 0.2 sample/symbol).
When recovery is disabled the integral holds and correction is zero;
initial position remains programmable and spacing is nominal. The error
calculation and complex interpolation still execute. Step limits keep the
half-symbol spacing greater than one sample, so at most one scheduled point
can occupy a given input interval. The algorithm never uses transmitted
symbols; known symbols are only verification oracles.

## TDS-003 — Routing, buffering and order

CDS refs: CDS-003, CDS-007

The `demo_core` composes `demo_rx_frontend` and `demo_timing_recovery`.
The front-end contains two OpenTitan `prim_fifo_async` instances, TX-to-ADC
and ADC-to-DSP. A synchronized one-bit TX enable controls admission from
the external TX loopback source; there is no internal TX generator. The
ADC-domain mux selects only one source for the committed epoch. Complex
samples are packed with I in bits 31:16 and Q in bits 15:0. Integer
`demo_gearbox` places the oldest sample in lane zero, with consecutive lanes
in arrival order. A complete pending word remains stable until accepted by
the FIFO; partial words persist across valid gaps and can be discarded only
by reset. There is no frame-end port or partial-word flush. DSP
`demo_unpacker` advances only on a sample handshake and pops the FIFO only
on the last lane. There is no generated clock. The unselected source
must not contribute to the output epoch.

## TDS-004 — Overflow, discontinuity and coordinated restart

CDS refs: CDS-004, CDS-003

An enabled, selected ADC presentation increments `ADC_SAMPLE_COUNT` even
if the gearbox cannot accept it. On the first such overflow, assert a sticky
local fault and increment `DROPPED_SAMPLES`. Subsequent selected ADC
presentations during the failed epoch are counted as dropped; they are not
silently inserted into the stream. `prim_flop_2sync` transfers the sticky
loss flag to DSP, where it inhibits further sample acceptance. A previously
pending output remains stable until consumed; software must discard output
from the failed epoch, including anything emitted before the fault crosses.

A second source commit is rejected. For a normal switch, stop both sources,
finish complete words, drain outputs and reset all three domains. A partial
word, if any, is discarded by reset. After overflow, discontinue the invalid
acquisition and reset all domains before restarting; no drain of invalid
processing is required. Reprogram DSP then ADC for the new epoch. Reset
clears FIFO endpoints, loss, telemetry and local configuration state.
Independent one-sided FIFO resets, automatic retry and live switching are
unsupported. This is a functional integration policy, not physical CDC/RDC
signoff.

## TDS-005 — Streaming and accepted-sample scheduling

CDS refs: CDS-005, CDS-003, CDS-007

| Stream | Clock | Signals and transaction |
| --- | --- | --- |
| adc_in | `clk_adc_i` | `adc_i_i`, `adc_q_i`, `adc_valid_i`; every selected enabled valid presentation |
| tx_loopback_in | `clk_tx_i` | `tx_i_i`, `tx_q_i`, `tx_valid_i`, `tx_ready_o`; valid and ready |
| symbols_out | `clk_dsp_i` | `symbol_i_o`, `symbol_q_o`, `symbol_valid_o`, `symbol_ready_i`; valid and ready |

All transfers are sampled at the respective rising edge. TX and output
producers retain payload during stalls. ADC has no ready port. On a DSP
output stall, the timing controller stops accepting samples and holds the
pending output, the timeline and loop state. This backpressure propagates
through unpacking and the FIFOs to the TX source, subject to buffering. For
ADC, sustained stalls can instead cause the loss behavior in TDS-004.

`demo_timing_recovery` stores the sample and symbol history, midpoint,
absolute positions, error and integral. Its combinational submodules are
`demo_interpolator`, `demo_gardner_ted`, `demo_loop_filter` and `demo_nco`,
organized into `dsp/interpolation`, `dsp/detection` and `dsp/control`.
The convergence and instance hierarchy is unchanged.
Only a symbol event publishes a symbol and updates the feedback loop.
The scheduler can accept one sample per DSP cycle with ready high according
to the control logic; the end-to-end rate also depends on FIFO and gearbox
service. The combinational path from interpolation through TED and loop
update has not been timed. The reference clock periods give 2.5 DSP cycles
per ADC sample, a simulation operating point rather than a physical timing
guarantee. The `throughput` scenario drives 64 contiguous ADC samples at
10 ns, observes every timing-core handshake at 4 ns with output ready high,
and checks continuous timing-core readiness, the nominal ADC span and
first ADC acceptance to final DSP acceptance within 672 ns (640 ns plus
eight DSP cycles of startup/drain allowance). All symbols and the CSR
snapshot remain independently bit-exact checked. Absolute Q20 positions are bounded to fewer than 2^42 processed
samples per coordinated reset epoch to keep midpoint sums representable.

## TDS-006 — CSR configuration protocol

CDS refs: CDS-006, CDS-004

The ADC and DSP banks are local to their respective clocks; no software-visible
multi-bit status crosses a clock boundary. The canonical maps are the authored
`design/rtl/csr/demo_adc.hjson` and `demo_dsp.hjson`; generated accessors and
wrappers must use these maps. The supported transports are Reg Interface,
TL-UL and AXI-Lite. Reset leaves both domains unconfigured and disabled.

| DSP shadow control | Default code | Meaning |
| --- | --- | --- |
| `RECOVERY_CTRL.EN` | 1 | Enable closed-loop correction |
| `LOOP_GAIN.KP_SHIFT`, `KI_SHIFT` | 2, 9 | Proportional and integral power-of-two gains |
| `PHASE_INIT.VALUE` | 0 | Unsigned absolute Q20 initial position |
| `FREQ_INIT.VALUE` | 0 | Signed Q20 initial integral |
| `INTEGRAL_LIMIT.VALUE` | 41943 | Unsigned Q20 bound |
| `STEP_LIMIT.VALUE` | 209715 | Unsigned Q20 correction bound |

Program the DSP shadow controls then write `COMMAND.COMMIT=1`. Gain shifts
must be <=20, `integral_limit <= step_limit`,
`step_limit < (SamplesPerSymbol-2)*2^20`, and signed initial frequency must
be within the integral limit. A second commit, invalid configuration,
simultaneous commit/snapshot or commit after synchronized loss is rejected
and sets the DSP sticky error. An accepted commit makes the DSP configured.

Program ADC `CTRL.EN` and `CTRL.LOOPBACK`, then commit once and check
`STATUS.CONFIGURED`. `LOOPBACK=0` selects ADC and `LOOPBACK=1` selects TX.
A second commit sets sticky ADC error and does not change the active source.
Both COMMAND registers are write-only external registers (`wo`, `hro`,
`hwext`, `hwqe`): RegGen delivers data and strobe at the accepted local
write edge rather than a delayed stored command. Read status, not COMMAND.
A DSP snapshot is available on the next bus transaction.

## TDS-007 — Structural parameters and domain contract

CDS refs: CDS-007

| Parameter | Default | Implemented legal domain | Exercise in current RTL tests |
| --- | --- | --- | --- |
| `GearboxFactor` | 2 | 1 through 4 | 1, 2, 4 |
| `TxFifoDepth` | 16 | Powers of two >=2 | Default |
| `AdcFifoDepth` | 32 | Powers of two >=2 | 4 and 32 |
| `SamplesPerSymbol` | 4 | 3 through 16 | 4 |
| I/Q and phase format | S(16,15), Q20 | Fixed RTL widths | Defaults |

Illegal structural configurations are rejected by elaboration guards. The
Python model can explore sample widths 2..16 (fraction W-1), phase fractions
1..24 and nominal spacing >=3, subject to loop constraints. These are not
claims of corresponding hardware parameter support. C and Octave implement
the default numerical formats and spacing.

| Domain | Clock | Active-low reset | Reference period |
| --- | --- | --- | --- |
| TX | `clk_tx_i` | `rst_tx_ni` | 7 ns |
| ADC | `clk_adc_i` | `rst_adc_ni` | 10 ns |
| DSP | `clk_dsp_i` | `rst_dsp_ni` | 4 ns |

Clock relationships are not assumed synchronous. The `async_clocks` case
uses 6/14/5 ns for TX/ADC/DSP. Reset assertion is asynchronous; independent
reset recovery is not supported. The system must coordinate the reset epoch
and meet FIFO and technology integration constraints. No simulation period
establishes a physical operating frequency.

## TDS-008 — Telemetry and coherent readback

CDS refs: CDS-006, CDS-004

ADC `STATUS` exposes configured, overflow and error flags. Its counters are
live and local: `ADC_SAMPLE_COUNT` counts selected valid ADC presentations,
`TX_SAMPLE_COUNT` counts TX samples transferred into the ADC-domain gearbox,
`DROPPED_SAMPLES` counts loss after overflow, and `TX_FIFO_DEPTH` and
`DSP_FIFO_DEPTH` report local FIFO occupancy. DSP `STATUS` exposes configured,
fault and error. A `COMMAND.SNAPSHOT` write without simultaneous commit
captures the following DSP telemetry together:

| Register | Definition |
| --- | --- |
| `TED_ERROR_LO`, `TED_ERROR_HI` | Signed Q30 error split across two 32-bit words |
| `PHASE_EST` | Low 20 bits of last symbol position (fractional phase) |
| `FREQ_EST` | Signed Q20 integral in 32-bit representation |
| `SYMBOL_COUNT` | Generated symbols, including a pending output |

The DSP snapshot holds until another snapshot or reset; the ADC bank is not
an atomic cross-domain snapshot. All transaction counters wrap modulo 2^32.
Software must inspect fault status before treating the acquisition as valid.
A zero TED error is not proof of lock. There is no qualified lock flag in
this implementation.

## TDS-009 — Numerical acceptance and reference models

CDS refs: CDS-008, CDS-002

`design/model/demo_model.py` exports the current `FixedTiming` streaming
model and independent batch `float_recovery` formulation. The fixed model
returns zero or one symbol for each accepted I/Q sample; no RTL clock or
FIFO latency appears in its API. The C and Octave references use the same
default-format contract. The immutable `dv/model/known_vectors.csv` has
1,024 input samples with expected output-valid, I/Q and integral/TED state;
the language tests check valid and state on every sample and payload on valid
outputs (Octave also compares its stored output array).

The acceptance experiment generates independent QPSK I/Q levels ±0.35,
raised-cosine rolloff 0.35, 4,096 symbols, seeds 1/7/23, and the five timing
conditions `(offset in ADC samples, skew in ppm)`:
`(1,1000), (-1,-1000), (1,-1000), (-1,1000), (0,0)`.
There is no additive noise or carrier impairment. For the last 256 recovered
symbols, compare against the independently generated transmitted sequence
and true sampling positions.

| Metric | Acceptance criterion |
| --- | --- |
| Sign-based symbol decision errors | 0 |
| Timing residual RMS | < 0.08 ADC sample |
| Absolute mean frequency correction error | < 0.001 sample/symbol |
| Maximum fixed/float position difference | < 0.02 ADC sample |
| Fixed/float output counts | Equal |
| Absolute residual after symbol 1,000 | < 0.5 ADC sample |

Known-answer cases verify shared fractions, sign, open-loop ramp sampling,
initial history and Gardner error sign. RTL `frequency_tracking` uses
independently authored QPSK stimulus with offset 1 and skew 1,000 ppm and
compares the recovered stream and final loop telemetry bit-exactly to the
fixed-point model. It is not a second execution of the full L1 sweep.

## TDS-010 — Verification boundaries and outstanding acceptance

CDS refs: CDS-003, CDS-004, CDS-005, CDS-006, CDS-007, CDS-008

The authored RTL cases exercise ADC and TX paths, distinct signed I/Q data,
fractional interpolation, gearbox factors 1/2/4, clock changes, closed-loop
tracking, TX backpressure, rejection of a live source switch followed by
coordinated reset, and actual ADC overflow with recovery after reset. The
overflow case deliberately configures a four-word ADC FIFO and does not
start the DSP; it checks 22 lost presentations from 32 selected ADC samples
and rejects DSP commit after loss. The source-switch case checks that the
unselected ADC traffic is ignored in the new loopback epoch. Normal cases
check real stream transactions and CSR snapshots. The testplan allocates
these cases to their technical requirements, without claiming exhaustive
coverage of each legal configuration.

Further directed tests are required for all gearbox factors, FIFO depths,
nominal SPS values, loop gain/limit extremes, disabled source, counter wrap,
partial-word reset, arbitrary stalls and reset during in-flight work.
`invalid_configuration` checks each invalid gain, step and frequency bound,
simultaneous commands, a subsequent valid commit and rejection of a second
commit. `throughput` checks the nominal operating point, not all clock
ratios. Authored cases require simulation before claiming PASS. The numerical
tracking sweep is not a lock detector or broad acquisition guarantee.

Separate FPV checkers in `dv/rtl/formal/` specify stalled payload stability,
sample timeline, lane bounds and sticky loss; they are not executed or
proven by the current functional flow. Formal, structural CDC/RDC, timing
and implementation signoff are separate workstreams. See
`docs/rtl/coding_style.md` for authored RTL conventions.
