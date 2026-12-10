"""Compile and execute the generated C driver with actual RegGen headers."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import shutil
import subprocess
from pathlib import Path

import pytest

from flexsoc.tasks.design.rtl.csr.csr import CSRRequest, CSRTask
from flexsoc.tasks.core.package.release import Release

ROOT = TEST_REPOSITORY


def test_driver_compiles_and_accesses_independent_instances(tmp_path):
    """Use real C compilation and aligned memory; no fabricated EDA outputs."""
    cc = shutil.which("cc")
    if cc is None:
        pytest.skip("native C compiler unavailable")
    task = CSRTask(CSRRequest(run_dir=tmp_path))
    for bank in ("uart", "gpio"):
        release = Release(ROOT / f"hw/ips/{bank}/1.0.0")
        relative = f"design/rtl/csr/sw/{bank}_regs.h"
        selected = tmp_path / "published" / bank
        release.materialize(selected, {relative})
        shutil.copyfile(selected / relative, tmp_path / Path(relative).name)
        assert task.driver_sources(tmp_path, bank) == (tmp_path / f"{bank}.h", tmp_path / f"{bank}.c")
    assert not list(tmp_path.glob("*_mmio.*"))
    test = tmp_path / "main.c"
    test.write_text('''#include <assert.h>
#include "uart.h"
#include "gpio.h"
int main(void) {
    uint32_t first[64] = {0}, second[64] = {0}, gpio_mem[64] = {0};
    uart_device_t a, b;
    gpio_device_t gpio;
    uart_init(&a, (uintptr_t)first);
    uart_init(&b, (uintptr_t)second);
    gpio_init(&gpio, (uintptr_t)gpio_mem);
    assert(first[UART_CTRL_REG_OFFSET / 4] == 0);
    uart_write32(&a, UART_CTRL_REG_OFFSET, 0x1234);
    uart_write32(&b, UART_CTRL_REG_OFFSET, 0x5678);
    gpio_write32(&gpio, 4, 0x9abc);
    assert(first[UART_CTRL_REG_OFFSET / 4] == 0x1234);
    assert(second[UART_CTRL_REG_OFFSET / 4] == 0x5678);
    assert(uart_read32(&a, UART_CTRL_REG_OFFSET) == 0x1234);
    assert(uart_read32(&b, UART_CTRL_REG_OFFSET) == 0x5678);
    assert(gpio_mem[1] == 0x9abc && gpio_read32(&gpio, 4) == 0x9abc);
    return 0;
}
''')
    executable = tmp_path / "driver_test"
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                    str(test), str(tmp_path / "uart.c"), str(tmp_path / "gpio.c"),
                    "-o", str(executable)], check=True, timeout=30)
    subprocess.run([str(executable)], check=True, timeout=5)


def test_driver_rejects_invalid_bank(tmp_path):
    """Never allow a bank name to escape the output directory or C identifier."""
    task = CSRTask(CSRRequest(run_dir=tmp_path))
    with pytest.raises(ValueError, match="invalid C driver bank name"):
        task.driver_sources(tmp_path, "../escape")
    assert not list(tmp_path.iterdir())
