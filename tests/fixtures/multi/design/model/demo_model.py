"""Public numerical receiver entrypoint; physical CDC is outside this model."""
from dsp_model.config import TimingConfig
from dsp_model.timing_recovery.recovery import FixedTiming, float_recovery
from dsp_model.timing_recovery.interpolation.linear import interpolate

ReferenceModel = FixedTiming
__all__ = ["TimingConfig", "FixedTiming", "float_recovery", "interpolate", "ReferenceModel"]
