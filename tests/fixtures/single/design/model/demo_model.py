"""Public entrypoint for the configurable adaptive FIR equalizer."""
from dsp_model.config import EqualizerConfig
from dsp_model.equalizer import FixedAdaptiveEqualizer, FloatAdaptiveEqualizer

ReferenceModel = FixedAdaptiveEqualizer
__all__ = ["EqualizerConfig", "FixedAdaptiveEqualizer", "FloatAdaptiveEqualizer", "ReferenceModel"]
