"""Public synthesis command."""
from flexsoc.api.syn.api import SynAPI
from flexsoc.interfaces.cli.syn.presentation import ASICCLI, asic_command


class SynCLI(ASICCLI):
    """Expose the synthesis API through Click."""

    command = staticmethod(asic_command('syn', SynAPI))
