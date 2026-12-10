"""Compile selected release C drivers and verify optional application scaffolding."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import hashlib
from pathlib import Path
from runpy import run_path
import shutil
import subprocess

import pytest

from flexsoc.templates.engine import templates
from flexsoc.tasks.core.package.release import Release

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/ibex_boot"


@pytest.mark.parametrize("render_current", (False, True), ids=("published", "current-template"))
def test_firmware_driver_register_contract(tmp_path, render_current):
    """Link the existing release drivers, not a parallel MMIO library."""
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        pytest.skip("host C compiler unavailable")
    driver_inputs = run_path(str(FIXTURE / "build.py"))["driver_inputs"]
    inputs = []
    for bank in ("gpio", "rv_timer", "uart"):
        package = ROOT / "hw/ips" / bank / "1.0.0"
        archived = Release(package)
        inventory = archived.manifest["files"]
        directory = "design/rtl/csr/sw"
        package = tmp_path / "published" / bank
        archived.materialize(package, {name for name in inventory if name.startswith(directory + "/")})
        if render_current:
            # Exercise the current CSR templates too. This is a local C fixture,
            # not a release or qualification record.
            local = tmp_path / bank
            (local / directory).mkdir(parents=True)
            shutil.copyfile(package / directory / f"{bank}_regs.h",
                            local / directory / f"{bank}_regs.h")
            for ext, template in (("h", "driver_header.h.j2"), ("c", "driver_generic.c.j2")):
                (local / directory / f"{bank}.{ext}").write_text(templates.render(
                    f"design/rtl/csr/{template}", bank=bank, guard=f"{bank.upper()}_H"))
            package = local
            inventory = {path.relative_to(local).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in (local / directory).iterdir()}
        inputs.extend(driver_inputs(package, inventory, directory, bank))
    executable = tmp_path / "mmio_test"
    subprocess.run([cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", *inputs,
                    str(ROOT / "tests/fixtures/soc/drivers/mmio_test.c"),
                    "-o", str(executable)], check=True, timeout=60)
    subprocess.run([str(executable)], check=True, timeout=10)


def test_missing_or_changed_driver_input(tmp_path):
    """Reject absent, modified or ambiguous recorded C collateral."""
    driver_inputs = run_path(str(FIXTURE / "build.py"))["driver_inputs"]
    package = ROOT / "hw/ips/gpio/1.0.0"
    archived = Release(package)
    inventory = archived.manifest["files"]
    directory = "design/rtl/csr/sw"
    package = tmp_path / "published"
    archived.materialize(package, {name for name in inventory if name.startswith(directory + "/")})
    shutil.copytree(package / directory, tmp_path / directory)
    source = next(name for name in inventory if name.startswith(directory + "/") and name.endswith(".c"))
    assert str(tmp_path / source) in driver_inputs(tmp_path, inventory, directory, "gpio")
    (tmp_path / source).write_text("changed\n")
    with pytest.raises(ValueError, match="changed imported CSR input"):
        driver_inputs(tmp_path, inventory, directory, "gpio")
    with pytest.raises(ValueError, match="one imported CSR driver"):
        driver_inputs(tmp_path, {}, directory, "gpio")
    with pytest.raises(ValueError, match="one imported CSR driver"):
        driver_inputs(tmp_path, {**inventory, f"{directory}/other.c": "0" * 64}, directory, "gpio")
    shutil.copyfile(package / source, tmp_path / source)
    (tmp_path / Path(source).with_suffix(".h")).unlink()
    with pytest.raises(ValueError, match="missing or changed imported CSR input"):
        driver_inputs(tmp_path, inventory, directory, "gpio")


def test_optional_application_scaffold(tmp_path):
    """An explicit scaffold write leaves existing user application bytes untouched."""
    path = tmp_path / "sw/apps/demo/main.c"
    assert not path.exists()
    templates.write("design/soc/sw/app/main.c.j2", path, app_name="demo")
    assert 'demo - bare-metal application scaffold' in path.read_text()
    assert '#include "soc.h"' in path.read_text()
    path.write_text("/* user code */\n")
    templates.write("design/soc/sw/app/main.c.j2", path, app_name="demo")
    assert path.read_text() == "/* user code */\n"
