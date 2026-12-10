"""Compile a real RV32 bare-metal fixture; execution belongs to the RTL E2E."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import shutil
import struct
from runpy import run_path
import subprocess

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.firmware import elf_rom_words, render_bsp
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.templates.engine import templates
from flexsoc.tasks.core.package.release import Release

FIXTURE = TEST_REPOSITORY / "tests/fixtures/soc/ibex_boot"


def available_compilers():
    """Exercise both GNU and LLVM toolchains when installed."""
    compilers = []
    gcc = shutil.which("riscv32-unknown-elf-gcc") or shutil.which("riscv64-unknown-elf-gcc")
    clang = shutil.which("clang")
    if gcc:
        compilers.append(pytest.param([gcc], id="gcc"))
    if clang and shutil.which("ld.lld"):
        compilers.append(pytest.param([clang, "--target=riscv32-unknown-elf", "-fuse-ld=lld"], id="clang"))
    return compilers or [pytest.param(None, id="unavailable")]


@pytest.mark.parametrize("compiler", available_compilers())
def test_rv32_firmware_build(tmp_path, compiler):
    """Use a genuine RISC-V cross compiler and check the resulting ELF layout."""
    if compiler is None:
        pytest.skip("RV32 cross compiler unavailable")
    settings, doc, xbar = (json.loads((FIXTURE / name).read_text())
                           for name in ("settings.json", "soc.hjson", "xbar.hjson"))
    composition = Composition.parse(doc, settings)
    topology = Topology.parse(xbar, composition, settings)
    for name, content in render_bsp(composition, topology).items():
        (tmp_path / name).write_text(content)
    elf = tmp_path / "boot.elf"
    mapping = tmp_path / "boot.map"
    timing = run_path(str(FIXTURE / "dv/rtl/functional/scenarios/_uart_timing.py"))
    driver_inputs = run_path(str(FIXTURE / "build.py"))["driver_inputs"]
    inputs = []
    for bank in ("gpio", "rv_timer", "uart"):
        package = FIXTURE.parents[3] / "hw/ips" / bank / "1.0.0"
        archived = Release(package)
        inventory = archived.manifest["files"]
        package = tmp_path / "published" / bank
        directory = "design/rtl/csr/sw"
        archived.materialize(package, {name for name in inventory if name.startswith(directory + "/")})
        inputs.extend(driver_inputs(package, inventory, directory, bank))
    subprocess.run([*compiler, "-march=rv32imc_zicsr", "-mabi=ilp32", "-mno-relax",
                    "-O2", "-g", "-ffreestanding", "-fno-builtin", "-nostdlib", "-Wall", "-Wextra", "-Werror",
                    "-I" + str(tmp_path),
                    *inputs, f"-DTEST_UART_NCO={timing['NCO']}",
                    str(tmp_path / "startup.S"), str(FIXTURE / "test_boot.c"),
                    "-Wl,-T," + str(tmp_path / "linker.ld"), "-Wl,-Map," + str(mapping),
                    "-o", str(elf)], check=True, timeout=60)
    data = elf.read_bytes()
    assert data[:6] == b"\x7fELF\x01\x01"  # 32-bit, little endian.
    assert struct.unpack_from("<H", data, 18)[0] == 243  # EM_RISCV.
    assert struct.unpack_from("<I", data, 24)[0] == 0x10000080
    # Inspect the actual ELF sections: the reset entry must immediately follow
    # 32 uncompressed four-byte jump instructions, without alignment padding.
    shoff = struct.unpack_from("<I", data, 32)[0]
    shsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
    headers = [struct.unpack_from("<10I", data, shoff + i * shsize) for i in range(shnum)]
    strings = headers[shstrndx]
    names = data[strings[4]:strings[4] + strings[5]]
    sections = {names[h[0]:].split(b"\0", 1)[0]: h for h in headers}
    vectors = sections[b".vectors"]
    text = sections[b".text"]
    assert vectors[3] == 0x10000000 and vectors[5] == 0x80
    assert text[3] == vectors[3] + vectors[5] == 0x10000080
    assert sections[b".signature"][3] == 0x20000000
    assert sections[b".signature"][5] == 40
    # Resolve the strong C trap handler from the ELF symbol table. Every
    # vector must jump there, not to the weak default assembly handler.
    symtab = sections[b".symtab"]
    strtab = headers[symtab[6]]
    symbol_names = data[strtab[4]:strtab[4] + strtab[5]]
    symbols = {}
    for pos in range(symtab[4], symtab[4] + symtab[5], symtab[9]):
        name, address, size, _, _, _ = struct.unpack_from("<IIIBBH", data, pos)
        symbols[symbol_names[name:].split(b"\0", 1)[0]] = (address, size)
    for bank in ("gpio", "rv_timer", "uart"):
        for operation in ("init", "read32", "write32"):
            assert symbols[f"{bank}_{operation}".encode()][1] > 0
    assert symbols[b"signature"] == (0x20000000, 40)
    trap_addr, trap_size = symbols[b"trap"]
    assert trap_size > 0
    for index, word in enumerate(struct.unpack_from("<32I", data, vectors[4])):
        assert word & 0xfff == 0x06f  # JAL x0 (not a compressed jump).
        displacement = ((word >> 31) << 20 | ((word >> 12) & 0xff) << 12 |
                        ((word >> 20) & 1) << 11 | ((word >> 21) & 0x3ff) << 1)
        if displacement & (1 << 20):
            displacement -= 1 << 21
        assert vectors[3] + index * 4 + displacement == trap_addr
    main_addr, main_size = symbols[b"main"]
    main_offset = text[4] + main_addr - text[3]
    # CSRRS rd, csr, x0 (the expansion of csrr). Verify both snapshots exist.
    instructions = [int.from_bytes(data[pos:pos + 4], "little")
                    for pos in range(main_offset, main_offset + main_size - 3, 2)]
    for csr in (0xB00, 0xB02):
        assert sum((word & 0xFFFFF07F) == (csr << 20 | 0x2073)
                   for word in instructions) == 2
    trap_offset = text[4] + trap_addr - text[3]
    assert any(data[pos:pos + 4] == b"\x73\x00\x20\x30"
               for pos in range(trap_offset, trap_offset + trap_size, 2))  # MRET

    phoff = struct.unpack_from("<I", data, 28)[0]
    phsize, phnum = struct.unpack_from("<HH", data, 42)
    loads = [struct.unpack_from("<8I", data, phoff + i * phsize) for i in range(phnum)]
    loads = [entry for entry in loads if entry[0] == 1]  # PT_LOAD.
    # ROM-resident executable code and initialized RAM data with ROM load address.
    assert any(0x10000000 <= row[2] < 0x10004000 and row[6] & 1 for row in loads)
    assert any(0x20000000 <= row[2] < 0x20004000 and 0x10000000 <= row[3] < 0x10004000
               and row[4] > 0 for row in loads)
    assert any(0x20000000 <= row[2] < 0x20004000 and row[5] > row[4] for row in loads)
    assert all(symbol in mapping.read_text() for symbol in ("__signature_start", "__data_load", "__bss_start", "__stack_top"))

    words = elf_rom_words(data, 0x10000000, 0x4000)
    assert words[:32] == [f"{word:08x}" for word in struct.unpack_from("<32I", data, vectors[4])]
    with pytest.raises(ValueError, match="entry"):
        elf_rom_words(data, 0x30000000, 0x4000)


@pytest.mark.parametrize("compiler", available_compilers())
def test_optional_app_build(tmp_path, compiler):
    """The optional scaffold builds with the existing BSP, without any extra driver library."""
    if compiler is None:
        pytest.skip("RV32 cross compiler unavailable")
    settings, doc, xbar = (json.loads((FIXTURE / name).read_text())
                           for name in ("settings.json", "soc.hjson", "xbar.hjson"))
    composition = Composition.parse(doc, settings)
    topology = Topology.parse(xbar, composition, settings)
    bsp = tmp_path / "sw/bsp"
    bsp.mkdir(parents=True)
    for name, content in render_bsp(composition, topology).items():
        (bsp / name).write_text(content)
    app = tmp_path / "sw/apps/demo/main.c"
    templates.write("design/soc/sw/app/main.c.j2", app, app_name="demo")
    elf = tmp_path / "demo.elf"
    subprocess.run([*compiler, "-march=rv32imc_zicsr", "-mabi=ilp32", "-mno-relax",
                    "-O2", "-ffreestanding", "-fno-builtin", "-nostdlib", "-Wall", "-Wextra", "-Werror",
                    f"-I{bsp}", str(bsp / "startup.S"), str(app),
                    f"-Wl,-T,{bsp / 'linker.ld'}", "-o", str(elf)], check=True, timeout=60)
    assert len(elf_rom_words(elf.read_bytes(), 0x10000000, 0x4000)) > 32
