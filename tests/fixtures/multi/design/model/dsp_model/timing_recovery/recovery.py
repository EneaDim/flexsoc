"""Streaming timing recovery scheduler and independent batch floating oracle."""
from ..config import TimingConfig
from ..arithmetic.fixed import saturate
from .interpolation.linear import interpolate
from .detection.gardner import gardner_error
from .control.loop_filter import loop_step
from .control.nco import next_positions


class FixedTiming:
    """Streaming, bit-accurate timing recovery, independent of CDC and cycle latency."""

    def __init__(self, config=TimingConfig()):
        """Configure and reset the accepted sample timeline."""
        self.config = config
        self.reset()

    def reset(self):
        """Clear the interpolator history, TED, loop state and symbol counter."""
        self.index = -1
        self.left = None
        self.next_symbol = self.config.initial_phase
        self.previous_position = None
        self.previous_symbol = None
        self.midpoint = None
        self.next_midpoint = None
        self.integral = self.config.initial_integral
        self.error = 0
        self.symbols = 0
        self.position = None

    def compute(self, sample):
        """Accept one complex integer sample; return zero or one symbol transactions."""
        c = self.config
        sample = tuple(sample)
        if len(sample) != 2 or any(saturate(v, c.sample_width) != v for v in sample):
            raise ValueError("invalid complex input")
        self.index += 1
        if self.left is None:
            self.left = sample
            return ()
        base = (self.index - 1) << c.phase_frac
        upper = self.index << c.phase_frac
        output = ()
        # The half-symbol spacing exceeds one sample, so at most one scheduled
        # interpolation point lies in this half-open interval [base, upper).
        target = self.next_midpoint if self.next_midpoint is not None else self.next_symbol
        if base <= target < upper:
            value = interpolate(self.left, sample, target-base, c)
            if self.next_midpoint is not None:
                self.midpoint = value
                self.next_midpoint = None
            else:
                if self.previous_symbol is not None:
                    assert self.midpoint is not None
                    self.error = gardner_error(self.previous_symbol, value, self.midpoint)
                else:
                    self.error = 0
                self.integral, correction = loop_step(self.error, self.integral, c)
                self.position = target
                self.symbols += 1
                self.previous_symbol = value
                self.previous_position = target
                self.next_symbol, self.next_midpoint = next_positions(target, correction, c)
                output = (value,)
        elif target < base:
            raise RuntimeError("missed interpolation point")
        self.left = sample
        return output


def float_recovery(samples, *, phase=0.0, sps=4, kp=0.25, ki=2**-9, integral_limit=0.04, step_limit=0.2):
    """Independent batch floating-point timing algorithm on complex samples."""
    import numpy as np
    x = np.asarray(samples, dtype=complex)
    index = np.arange(len(x))
    def interp(p):
        """Interpolate both real and imaginary components at the same time."""
        return np.interp(p, index, x.real) + 1j*np.interp(p, index, x.imag)
    pos, integral, previous, prior = phase, 0.0, None, None
    outputs, positions, frequencies = [], [], []
    while pos < len(x)-1:
        y = interp(pos)
        err = 0.0 if previous is None else float(((previous-y)*interp((prior+pos)/2).conjugate()).real)
        integral = float(np.clip(integral + ki*err, -integral_limit, integral_limit))
        step = sps + float(np.clip(kp*err + integral, -step_limit, step_limit))
        outputs.append(y)
        positions.append(pos)
        frequencies.append(integral)
        previous, prior, pos = y, pos, pos + step
    return np.asarray(outputs), np.asarray(positions), np.asarray(frequencies)
