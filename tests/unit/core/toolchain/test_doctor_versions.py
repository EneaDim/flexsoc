"""Exercise Doctor's version parsing with explicit, synthetic executable fixtures."""

import pytest

from tests.support.cli import CLIClient


PIN = "f552262465b0bfef8f097e258f94bc501d01e19d"


def executable(directory, name, script):
    """Install a controlled POSIX executable for the probe, not a native EDA test."""
    path = directory / name
    path.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def inspect(tmp_path, monkeypatch, lock):
    """Call the public command with only the test's explicitly supplied tools."""
    path = tmp_path / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lock + "\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path))
    result = CLIClient().execute("doctor", "--project-root", tmp_path, "--show", "--json")
    return result.exit_code, result.json()["tools"][0]


@pytest.mark.parametrize("banner,status,code", [
    (PIN, "OK", 0), (PIN[:10], "OK", 0), ("OpenROAD -g" + PIN[:10], "OK", 0),
    ("a" * 40, "MISMATCH", 2), ("Usage: openroad [OPTIONS]", "UNKNOWN", 0),
])
def test_openroad_revision(tmp_path, monkeypatch, banner, status, code):
    executable(tmp_path, "openroad", f"printf '%s\\n' '{banner}'")
    actual_code, row = inspect(tmp_path, monkeypatch, f"OPENROAD_REF_PREFIX={PIN}")
    assert (row["status"], actual_code) == (status, code)
    assert row["found"] == banner


@pytest.mark.parametrize("display,virtual,version,status,code", [
    (None, True, "3.3.127", "OK", 0),
    (None, True, "3.3.126", "MISMATCH", 2),
    (None, False, "3.3.127", "UNKNOWN", 0),
    (":0", True, "3.3.127", "OK", 0),
])
def test_gtkwave_display_probe(tmp_path, monkeypatch, display, virtual, version, status, code):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    if display:
        monkeypatch.setenv("DISPLAY", display)
    viewer = executable(tmp_path, "gtkwave", 'if [ -z "$DISPLAY" ]; then\n'
                        '  printf "Usage: gtkwave [OPTION]\\n"\n  exit 0\nfi\n'
                        f'printf "GTKWave Analyzer v{version}\\n"')
    marker = tmp_path / "virtual-display-used"
    if virtual:
        executable(tmp_path, "xvfb-run", f'[ "$1" = -a ] || exit 3\nshift\n'
                   f'printf "yes" > "{marker}"\nDISPLAY=:99 exec "$@"')
    actual_code, row = inspect(tmp_path, monkeypatch, "GTKWAVE_VERSION=3.3.127")
    assert (row["status"], actual_code) == (status, code)
    assert row["executable"] == str(viewer)
    assert marker.exists() == (virtual and not display)
