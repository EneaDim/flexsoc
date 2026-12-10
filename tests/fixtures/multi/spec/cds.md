# Configurable Complex Receiver Timing Recovery IP — Customer design specification

## Product context

This reference specification represents a hypothetical SoC customer's needs;
no external customer document or commercial commitment has been supplied.
The IP is a reusable digital receiver component for sampled complex baseband
signals. It accepts a stream of I/Q samples from an external ADC-side source
or an external digital transmit loopback path and delivers recovered I/Q
symbols to downstream processing. Its purpose is to reduce symbol sampling
phase and frequency error without requiring knowledge of the transmitted
symbols, while providing a practical integration boundary between independent
clock domains.

The receiver front-end manages source selection, buffering and sample order.
The timing recovery subsystem estimates sampling position and performs
interpolation. The Gardner detector is one function in the feedback loop,
not the entire receiver. The IP does not implement a transmitter, carrier
recovery, channel equalization, demapping or decoding.

## Operating concept

The system supports ADC reception and external TX loopback. A selected ADC
source cannot be backpressured; loss must therefore be reported, not silently
interpreted as a continuous sample sequence. TX loopback uses ready/valid
flow control. The output also uses ready/valid flow control. The system
integrator must provision sufficient buffering and service rate for the
selected source and handle the defined loss policy.

Open-loop operation uses the programmed initial sampling position and
nominal symbol spacing. Closed-loop operation adjusts sampling position from
the received I/Q signal. Software configures the DSP and source before
processing, monitors the local register banks and retrieves loop telemetry.
The current revision supports a single source and configuration per coordinated
reset epoch. Switching sources or reprogramming the timing loop requires a
new reset epoch; uninterrupted switching is not part of this product revision.

## Functional and integration requirements

### CDS-001 — Complex signal processing

Both signed I/Q components of an input sample shall be processed together,
using a common fractional sampling position. The recovered symbol stream
shall preserve the I/Q pairing and deterministic numerical semantics.

### CDS-002 — Blind symbol timing recovery

The IP shall provide nominal open-loop sampling and closed-loop symbol timing
recovery. The feedback loop shall adjust the sampling position and frequency
without requiring transmitted symbols. Its performance shall be evaluated
under explicitly defined reference modulation and sampling conditions.

### CDS-003 — Independent clock domains and source selection

The IP shall accept one selected external source and preserve the order of
samples through the receiver front-end, including across independent clocks.
Buffering and integer sample packing shall be transparent to the numerical
algorithm. The external TX source shall support backpressure.

### CDS-004 — Loss detection and restart

When the selected valid-only ADC source overruns available buffering, the
IP shall account for discarded samples and mark the acquisition invalid.
The system shall be able to establish a clean new acquisition after coordinated
reset. No automatic continuity across an invalid acquisition is promised.

### CDS-005 — Flow-controlled symbol output

A pending recovered symbol shall remain stable until consumed. For the
backpressurable TX source, normal stalls shall preserve accepted data and
ordering. ADC loss behavior remains governed by CDS-004; a stalled output
does not turn the ADC input into a ready/valid interface.

### CDS-006 — Software configuration and observation

The IP shall expose independent local control/status banks for the ADC and
DSP domains. Software shall be able to select the source, program timing
loop settings, obtain loop and source telemetry, and identify rejected
configuration operations. The supported CSR transports shall provide the
same logical operations.

### CDS-007 — Scalability and system integration

The supported clock interfaces, sample formats, nominal sampling ratios,
packing factors and FIFO depths shall be documented. The system integrator
shall be able to choose supported elaboration-time configurations and account
for their buffering and throughput implications.

### CDS-008 — Measurable acceptance

Reference acceptance shall include known-answer interpolation and timing
loop checks, a defined closed-loop QPSK tracking experiment, numerical
consistency across supported model languages, and hardware transaction tests
covering both sources, backpressure, independent clocks and recovery from loss.
The test conditions shall be explicit; a passing reference scenario shall not
be represented as arbitrary waveform acquisition or physical CDC signoff.

## Integration envelope and quality expectations

| Aspect | Current reference product |
| --- | --- |
| Signal | One complex signed baseband stream |
| Sources | External ADC valid-only or external TX ready/valid |
| Output | Complex symbol ready/valid stream |
| Clocking | Independent TX, ADC and DSP clocks; coordinated active-low resets |
| Configuration | Local ADC and DSP banks; immutable committed controls per epoch |
| Timing recovery | Linear interpolation, Gardner detector, bounded PI and NCO |
| Structural choices | Integer gearbox factor, asynchronous FIFO depths, nominal samples/symbol |
| Numerical acceptance | Specified noiseless QPSK/raised-cosine experiment |

The system must maintain source ordering, satisfy the configuration and reset
protocol and handle finite buffering. Neither the simulation clock periods
nor numerical convergence measurements are physical frequency, jitter,
metastability, power or area guarantees.

The named clock interfaces are `clk_tx_i`, `clk_adc_i` and `clk_dsp_i`,
with active-low resets `rst_tx_ni`, `rst_adc_ni` and `rst_dsp_ni`.
The SoC integrator is responsible for coordinating the reset epoch.

## Product evolution (outside the current acceptance baseline)

A qualified lock indication, hot source switching with explicit drain or
flush acknowledgement, independent-domain reset recovery, additional
interpolation modes, configurable word widths, wider acquisition and noise
characterization, and physical timing/CDC/RDC signoff require separate
approved work. A zero timing error alone shall not be interpreted as a lock
indication. The IP does not currently export a qualified lock flag.
