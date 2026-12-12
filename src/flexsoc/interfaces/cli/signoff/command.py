"""Public signoff command."""
from flexsoc.api.signoff.api import SignoffAPI, SignoffRequest
from flexsoc.api.signoff.sta.api import StaAPI, StaRequest
from flexsoc.api.signoff.gls.api import GlsAPI, GlsRequest
from flexsoc.api.signoff.eqy.api import EqyAPI, EqyRequest
from flexsoc.api.signoff.fusion.api import FusionAPI, FusionRequest
from flexsoc.api.signoff.power_estimate.api import PowerEstimateAPI, PowerEstimateRequest
from flexsoc.api.signoff.power_analysis.api import PowerAnalysisAPI, PowerAnalysisRequest
from flexsoc.interfaces.cli.asic import ASICCLI, asic_command


class SignoffCLI(ASICCLI):
    """Expose the signoff API through Click."""

    command = staticmethod(asic_command('signoff', SignoffAPI, SignoffRequest))


class StaCLI(ASICCLI):
    """Expose the independent sta analysis."""

    command = staticmethod(asic_command("sta", StaAPI, StaRequest))


class PowerEstimateCLI(ASICCLI):
    """Expose the independent power_estimate analysis."""

    command = staticmethod(asic_command("power_estimate", PowerEstimateAPI, PowerEstimateRequest))


class GlsCLI(ASICCLI):
    """Expose the independent gls analysis."""

    command = staticmethod(asic_command("gls", GlsAPI, GlsRequest))


class PowerAnalysisCLI(ASICCLI):
    """Expose the independent power_analysis analysis."""

    command = staticmethod(asic_command("power_analysis", PowerAnalysisAPI, PowerAnalysisRequest))


class FusionCLI(ASICCLI):
    """Expose the independent fusion analysis."""

    command = staticmethod(asic_command("fusion", FusionAPI, FusionRequest))


class EqyCLI(ASICCLI):
    """Expose the independent eqy analysis."""

    command = staticmethod(asic_command("eqy", EqyAPI, EqyRequest))
