"""Numerical configuration of the adaptive equalizer."""
from dataclasses import dataclass

@dataclass(frozen=True)
class EqualizerConfig:
    """Algorithmic configuration, independent of any hardware register map."""
    taps: int = 8
    sample_width: int = 16
    sample_frac: int = 15
    tap_width: int = 18
    tap_frac: int = 16
    target_power: int = 1 << 28
    step_shift: int = 3
    loop_shift: int = 2
    power_shift: int = 4
    power_threshold: int = 1 << 20
    adapt: bool = True

    def __post_init__(self):
        """Reject configurations outside the proposed signed arithmetic contract."""
        if not 1 <= self.taps <= 32 or not 2 <= self.sample_width <= 16 or self.sample_frac != self.sample_width - 1:
            raise ValueError("unsupported sample or tap count")
        if not 3 <= self.tap_width <= 18 or self.tap_frac != self.tap_width - 2:
            raise ValueError("unsupported coefficient format")
        if not 0 <= self.target_power <= 1 << (2 * self.sample_frac):
            raise ValueError("target energy must lie in [0,1]")
        if not 0 <= self.power_threshold <= 1 << (2 * self.sample_frac):
            raise ValueError("invalid power gate")
        if not all(0 <= shift <= 15 for shift in (self.step_shift, self.loop_shift, self.power_shift)):
            raise ValueError("invalid loop shift")
