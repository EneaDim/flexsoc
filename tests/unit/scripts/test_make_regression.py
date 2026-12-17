"""Check developer regression selection and ordering without executing EDA tools."""

import shlex
import subprocess

import pytest

from tests.support.paths import REPOSITORY


def pytest_commands(*args):
    """Use Make's real dry run, including recursive phase invocations."""
    result = subprocess.run(["make", "-n", "-j4", "UV=uv", *args], cwd=REPOSITORY,
                            capture_output=True, text=True, check=True)
    return [line for line in result.stdout.splitlines() if "python -m pytest" in line]


@pytest.mark.parametrize("target,include_asic", (("test", False), ("test-all", True)))
def test_ordered_strict_regression(target, include_asic):
    """ASIC runs only after the non-ASIC suite, even with parallel Make."""
    commands = pytest_commands(target, "PYTEST_ARGS=--durations=20")
    assert len(commands) == (4 if include_asic else 3)
    assert "tests/unit" in commands[0]
    assert "tests/integration" in commands[1]
    assert "tests/e2e --ignore=tests/e2e/ip/asic" in commands[2]
    if include_asic:
        assert "tests/e2e/ip/asic" in commands[3]
        assert "--ignore" not in commands[3]
    assert all("--require-eda" in command and "--durations=20" in command
               for command in commands)


def test_focused_e2e_selection():
    """Keep the explicit TEST override and the separate default ASIC target."""
    assert "--ignore=tests/e2e/ip/asic" in pytest_commands("e2e")[0]
    command, = pytest_commands("e2e-asic")
    assert "tests/e2e/ip/asic" in command and "--ignore" not in command
    path = "tests/e2e/ip/asic/test_asic_workflow.py"
    command, = pytest_commands("e2e", f"TEST={path}")
    assert path in command and "--ignore" not in command
    command, = pytest_commands("unit", "K=validation", "PYTEST_ARGS=-x")
    assert '-k "validation"' in command and "-x" in command


@pytest.mark.parametrize("selection", ("TEST=tests/unit", "K=validation"))
def test_aggregate_rejects_focused_selection(selection):
    """Do not run a selected test path multiple times across aggregate phases."""
    result = subprocess.run(["make", "test", selection], cwd=REPOSITORY,
                            capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert "Use TEST or K with a focused test target" in result.stdout
    assert "python -m pytest" not in result.stdout


@pytest.mark.parametrize("target", ("unit", "integration", "e2e", "e2e-asic"))
def test_regression_output_defaults(target):
    """Keep successful output captured, failures visible and last-failed cache enabled."""
    command, = pytest_commands(target)
    args = shlex.split(command)
    assert "-v" in args and "--capture=fd" in args and "--tb=short" in args
    assert "-rfEs" in args and "--durations=20" in args
    assert "-s" not in args and "no:cacheprovider" not in args
    command, = pytest_commands(target, "PYTEST_ARGS=-s --lf --lfnf=none --tb=long")
    assert shlex.split(command)[-4:] == ["-s", "--lf", "--lfnf=none", "--tb=long"]
