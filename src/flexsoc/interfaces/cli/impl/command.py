"""Public implementation command."""
from flexsoc.api.impl.api import ImplAPI, ImplRequest
from flexsoc.interfaces.cli.asic import ASICCLI, asic_command


class ImplCLI(ASICCLI):
    """Expose the implementation API through Click."""

    command = staticmethod(asic_command('impl', ImplAPI, ImplRequest))
