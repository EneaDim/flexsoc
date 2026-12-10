"""Isolate shell context and operational preferences for each test."""

import pytest


@pytest.fixture(autouse=True)
def isolated_selection(tmp_path, monkeypatch):
    """Never inherit the invoking developer's workspace or preferences."""
    monkeypatch.delenv("FLEXSOC_WS", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "user-config"))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setenv("FLEXSOC_ISOLATED", "1")


def pytest_addoption(parser):
    """Allow the WSL qualification run to reject missing-tool skips."""
    parser.addoption('--require-eda', action='store_true',
                     help='Fail the selected suite if any test is skipped.')


def pytest_sessionfinish(session, exitstatus):
    """Never report a strict qualification as successful with skipped tests."""
    reporter = session.config.pluginmanager.getplugin('terminalreporter')
    if (session.config.getoption('--require-eda') and reporter is not None
            and reporter.stats.get('skipped') and exitstatus == pytest.ExitCode.OK):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
