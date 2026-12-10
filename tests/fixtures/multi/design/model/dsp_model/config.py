"""Timing recovery configuration, independent of CSR and clocks."""
from dataclasses import dataclass

@dataclass(frozen=True)
class TimingConfig:
    """Integer controls for the bit-accurate reference; no CSR knowledge."""
    sample_width: int = 16
    sample_frac: int = 15
    phase_frac: int = 20
    samples_per_symbol: int = 4
    kp_shift: int = 2
    ki_shift: int = 9
    integral_limit: int = 41943
    step_limit: int = 209715
    initial_phase: int = 0
    initial_integral: int = 0
    enable: bool = True

    def __post_init__(self):
        """Enforce a positive, causal spacing and supported arithmetic widths."""
        if not 2 <= self.sample_width <= 16 or self.sample_frac != self.sample_width - 1 or not 1 <= self.phase_frac <= 24:
            raise ValueError("invalid arithmetic width")
        if self.samples_per_symbol < 3 or self.step_limit < 0 or self.step_limit >= (self.samples_per_symbol - 2) << self.phase_frac:
            raise ValueError("invalid symbol spacing")
        if not 0 <= self.integral_limit <= self.step_limit or abs(self.initial_integral) > self.integral_limit:
            raise ValueError("invalid frequency correction")
        if self.initial_phase < 0 or not all(0 <= x <= 20 for x in (self.kp_shift, self.ki_shift)):
            raise ValueError("invalid loop configuration")
