"""Public signoff command."""
from flexsoc.api.signoff.api import SignoffAPI
from flexsoc.interfaces.cli.syn.presentation import ASICCLI, asic_command


class SignoffCLI(ASICCLI):
    """Expose the signoff API through Click."""

    command = staticmethod(asic_command('signoff', SignoffAPI))
