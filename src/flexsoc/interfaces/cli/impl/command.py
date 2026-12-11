"""Public implementation command."""
from flexsoc.api.impl.api import ImplAPI
from flexsoc.interfaces.cli.syn.presentation import ASICCLI, asic_command


class ImplCLI(ASICCLI):
    """Expose the implementation API through Click."""

    command = staticmethod(asic_command('impl', ImplAPI))
