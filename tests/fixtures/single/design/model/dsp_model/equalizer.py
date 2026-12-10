"""Transaction-level adaptive equalizer and independent floating-point oracle."""
from .config import EqualizerConfig
from .arithmetic.fixed import saturate
from .filtering.fir import fir_sample
from .estimation.power_estimator import estimate_power
from .adaptation.cma import cma_error, cma_gradient
from .adaptation.gradient_filter import filter_gradient
from .adaptation.coefficient_update import update_coefficients


class FixedAdaptiveEqualizer:
    """Compose the filtering, estimation and adaptation components."""

    def __init__(self, config=EqualizerConfig(), initial_taps=None):
        """Initialize a nonzero impulse coefficient by default."""
        self.config = config
        self.initial_taps = tuple(initial_taps if initial_taps is not None else
                                  (1 << config.tap_frac, *([0] * (config.taps - 1))))
        if len(self.initial_taps) != config.taps or any(saturate(t, config.tap_width) != t for t in self.initial_taps):
            raise ValueError("invalid initial tap vector")
        if config.adapt and not any(self.initial_taps):
            raise ValueError("blind adaptation requires nonzero initial taps")
        self.reset()

    def reset(self):
        """Restore the initial coefficient vector and clear all loop state."""
        self.taps = list(self.initial_taps)
        self.delay = [0] * self.config.taps
        self.gradient = [0] * self.config.taps
        self.power = 0
        self.last_error = 0
        self.samples = self.updates = self.clips = 0

    def compute(self, sample: int) -> int:
        """Filter with old taps, then commit the next coefficient bank atomically."""
        c = self.config
        if saturate(sample, c.sample_width) != sample:
            raise ValueError("sample outside signed input range")
        result, self.delay, clips = fir_sample(sample, self.delay, self.taps, c)
        self.clips += clips
        self.power = estimate_power(sample, self.power, c.power_shift)
        self.samples += 1
        if c.adapt and self.power >= c.power_threshold:
            self.last_error = cma_error(result, c.target_power, c.sample_frac)
            gradient = cma_gradient(self.last_error, self.delay)
            self.gradient = filter_gradient(self.gradient, gradient, c.loop_shift)
            self.taps, clips = update_coefficients(self.taps, self.gradient, c)
            self.clips += clips
            self.updates += 1
        return result


class FloatAdaptiveEqualizer:
    """Independent real-valued algorithmic formulation for convergence studies."""

    def __init__(self, taps=8, target=0.25, mu=0.125, alpha=0.25, threshold=2**-10):
        """Initialize an impulse response and zero gradient state."""
        import numpy as np
        self.w = np.zeros(taps)
        self.w[0] = 1.0
        self.x = np.zeros(taps)
        self.g = np.zeros(taps)
        self.power = 0.0
        self.target, self.mu, self.alpha, self.threshold = target, mu, alpha, threshold

    def compute(self, x):
        """Apply the CMA update without using any desired symbol."""
        import numpy as np
        self.x[1:] = self.x[:-1].copy()
        self.x[0] = x
        y = float(np.clip(np.dot(self.w, self.x), -1.0, 1.0 - 2**-15))
        self.power += (x * x - self.power) / 16
        if self.power >= self.threshold:
            self.g = (1 - self.alpha) * self.g + self.alpha * (y * (self.target - y*y)) * self.x
            self.w = np.clip(self.w + self.mu * self.g, -2.0, 2.0 - 2**-16)
        return y
