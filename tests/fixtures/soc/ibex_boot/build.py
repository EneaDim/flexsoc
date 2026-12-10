"""Explicit native firmware build for the Ibex SoC tutorial and E2E."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from runpy import run_path
import shutil
import subprocess

from flexsoc.tasks.design.soc.composition import Composition, read_hjson, safe_path
from flexsoc.tasks.design.soc.firmware import elf_rom_words, render_bsp
from flexsoc.tasks.design.soc.interconnect.topology import Topology


def compiler_command() -> list[str]:
    """Select a real bare-metal RISC-V GCC, or LLVM with its RISC-V target."""
    gcc = shutil.which("riscv32-unknown-elf-gcc") or shutil.which("riscv64-unknown-elf-gcc")
    if gcc:
        return [gcc]
    clang = shutil.which("clang")
    if clang and shutil.which("ld.lld"):
        return [clang, "--target=riscv32-unknown-elf", "-fuse-ld=lld"]
    raise FileNotFoundError("RV32 cross compiler unavailable")


def driver_inputs(root: Path, inventory: dict[str, str], directory: str, bank: str) -> list[str]:
    """Use exactly the driver pair and register header declared by the selected package.

    This is test-build plumbing, not a second CSR generator. Header spelling is
    obtained from the recorded C source, so no alternate driver is synthesized.
    """
    prefix = directory + "/"
    entries = {name: digest for name, digest in inventory.items()
               if name.startswith(prefix) and Path(name).parent.as_posix() == directory}
    sources = sorted(name for name in entries if Path(name).suffix == ".c")
    if len(sources) != 1:
        raise ValueError(f"{bank}: expected one imported CSR driver source")
    source = sources[0]
    header = str(Path(source).with_suffix(".h"))
    regs = prefix + bank + "_regs.h"
    for name in (source, header, regs):
        path = safe_path(root / name)
        if name not in entries or not path.is_file() or (
                hashlib.sha256(path.read_bytes()).hexdigest() != entries[name]):
            raise ValueError(f"missing or changed imported CSR input: {name}")
    # The fixture supports the actual release's header name without a generated
    # alias or compatibility driver. User applications can include it directly.
    return [f"-I{root / directory}", f'-D{bank.upper()}_DRIVER_HEADER="{Path(header).name}"',
            str(root / source)]


def main() -> None:
    """Build the real authored C test and publish its ROM words as SoC input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ws", type=Path, required=True)
    args = parser.parse_args()
    run = args.ws.resolve()
    directory = run / "design/soc"
    settings = read_hjson(run / ".flexsoc/settings.json")
    composition = Composition.parse(read_hjson(directory / "soc.hjson"), settings)
    topology = Topology.parse(read_hjson(directory / "xbar.hjson"), composition, settings)
    build = run / "sw/build"
    build.mkdir(parents=True, exist_ok=True)
    bsp = run / "sw/bsp"
    bsp.mkdir(parents=True, exist_ok=True)
    for name, text in render_bsp(composition, topology).items():
        (bsp / name).write_text(text, encoding="utf-8")
    imported = json.loads((directory / "imports.json").read_text())
    dependencies = run / "design/rtl/dependencies"
    inputs = []
    for bank in ("gpio", "rv_timer", "uart"):
        instance = next(i for i in composition.instances if i.ip == bank)
        inputs.extend(driver_inputs(dependencies, imported["files"],
                                    f"packages/{bank}/{instance.version}/design/rtl/csr/sw", bank))
    timing = run_path(str(Path(__file__).parent / "dv/rtl/functional/scenarios/_uart_timing.py"))
    if settings["clock_domains"][0]["period_ns"] * timing["CLOCK_HZ"] != 1_000_000_000:
        raise ValueError("UART test timing does not match the SoC clock period")
    elf = build / "boot.elf"
    command = [*compiler_command(), "-march=rv32imc_zicsr", "-mabi=ilp32", "-mno-relax",
               "-O2", "-g", "-ffreestanding", "-fno-builtin", "-nostdlib",
               "-Wall", "-Wextra", "-Werror", f"-I{bsp}", *inputs,
               f"-DTEST_UART_NCO={timing['NCO']}",
               str(bsp / "startup.S"), str(Path(__file__).with_name("test_boot.c")),
               f"-Wl,-T,{bsp / 'linker.ld'}", f"-Wl,-Map,{build / 'boot.map'}", "-o", str(elf)]
    subprocess.run(command, check=True, timeout=60)
    rom = next(node for node in topology.nodes if node.endpoint == f"{composition.roms[0]}.{topology.protocol}")
    words = elf_rom_words(elf.read_bytes(), *rom.ranges[0])
    (directory / f"{composition.roms[0]}.hex").write_text("\n".join(words) + "\n", encoding="ascii")
    print(f"Compiled {elf}; ROM contains {len(words)} words; "
          f"UART NCO={timing['NCO']}, {timing['BAUD']:.1f} baud, "
          f"{timing['BIT_CYCLES']} clocks per bit")


if __name__ == "__main__":
    main()
