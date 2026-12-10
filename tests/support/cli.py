"""Invoke the real FlexSoC entry point; never substitute native tool outcomes."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import shutil
import subprocess
import sys
from typing import NamedTuple

import pytest
from flexsoc.interfaces.cli.main import FlexSoCCLI


class CLIResult(NamedTuple):
    """The actual exit status and streams of one public command."""

    exit_code: int
    stdout: str
    stderr: str

    def require(self, expected: int = 0) -> "CLIResult":
        """Report both original streams if the expected status differs."""
        assert self.exit_code == expected, (self.exit_code, expected, self.stdout, self.stderr)
        return self

    def json(self) -> dict:
        """Decode the real machine-readable Task Result; invalid JSON is a failure."""
        return json.loads(self.stdout)


class CLIClient:
    """Use in-process public dispatch for stage tests or the installed fx executable."""

    def __init__(self, *, external: bool = False):
        """Choose the entry point, without creating any workspace or executing tools."""
        self.external = external

    def execute(self, *args: object) -> CLIResult:
        """Invoke precisely the requested command with no implicit prerequisites."""
        arguments = list(map(str, args))
        if self.external:
            if shutil.which("fx") is None:
                pytest.skip("installed FlexSoC fx executable unavailable")
            child = subprocess.run(["fx", *arguments], capture_output=True, text=True,
                                   timeout=1800, check=False)
            return CLIResult(child.returncode, child.stdout, child.stderr)
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = FlexSoCCLI()(arguments)
        return CLIResult(code, stdout.getvalue(), stderr.getvalue())

    def __call__(self, arguments: list[str]) -> int:
        """Forward actual streams to capsys-based behavioral tests."""
        result = self.execute(*arguments)
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        return result.exit_code
