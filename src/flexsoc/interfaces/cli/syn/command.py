"""Public synthesis command."""
from flexsoc.api.syn.api import SynAPI, SynRequest
from flexsoc.interfaces.cli.asic import ASICCLI, asic_command


class SynCLI(ASICCLI):
    """Expose the synthesis API through Click."""

    command = staticmethod(asic_command('syn', SynAPI, SynRequest))
