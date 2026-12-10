"""Render bare-metal BSP inputs and validate explicit ROM images."""
from __future__ import annotations

import re
import struct
from pathlib import Path

from flexsoc.tasks.design.soc.composition import Composition, safe_path
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.templates.engine import templates


def rom_images(directory: Path, composition: Composition, topology: Topology) -> dict[str, list[str]]:
    """Read exact, bounded word images; reject unsupported readmemh extensions."""
    images = {}
    for node in topology.nodes:
        name = node.endpoint.split(".")[0]
        if name not in composition.roms:
            continue
        path = safe_path(directory / f"{name}.hex")
        words = path.read_text(encoding="ascii").splitlines()
        if (not words or len(words) > node.ranges[0][1] // 4 or
                any(re.fullmatch(r"[0-9a-fA-F]{8}", word) is None for word in words)):
            raise ValueError(f"{name}: expected one eight-digit hex word per line within the ROM aperture")
        images[name] = [word.lower() for word in words]
    return images


def render_bsp(composition: Composition, topology: Topology) -> dict[str, str]:
    """Render a single-ROM/single-RAM RV32 BSP from the authored address map."""
    if len(composition.roms) != 1 or len(composition.memories) != 1:
        raise ValueError("initial BSP requires exactly one ROM and RAM")
    windows = {node.endpoint.split(".")[0]: node.ranges[0] for node in topology.nodes if node.role == "device"}
    rom = windows[composition.roms[0]]
    ram = windows[composition.memories[0]]
    values = {"rom_base": f"0x{rom[0]:08x}", "rom_size": rom[1],
              "ram_base": f"0x{ram[0]:08x}", "ram_size": ram[1],
              "windows": [(name.upper(), f"0x{base:08x}", size) for name, (base, size) in windows.items()]}
    if len({name for name, _, _ in values["windows"]}) != len(windows):
        raise ValueError("duplicate firmware macro name")
    return {name: templates.render(f"design/soc/sw/{name}" + ("" if name == "startup.S" else ".j2"), **values)
            for name in ("startup.S", "linker.ld", "soc.h")}


def elf_rom_words(data: bytes, base: int, size: int) -> list[str]:
    """Extract file-backed RV32 PT_LOAD bytes at their physical ROM addresses."""
    if len(data) < 52 or data[:6] != b"\x7fELF\x01\x01" or struct.unpack_from("<H", data, 18)[0] != 243:
        raise ValueError("expected little-endian ELF32 RISC-V executable")
    if struct.unpack_from("<I", data, 24)[0] != base + 0x80:
        raise ValueError("ELF entry does not match the Ibex reset address")
    offset = struct.unpack_from("<I", data, 28)[0]
    stride, count = struct.unpack_from("<HH", data, 42)
    if stride != 32 or offset + stride * count > len(data):
        raise ValueError("invalid ELF program headers")
    image = bytearray(size)
    ranges = []
    for i in range(count):
        kind, start, _, address, length, memory, _, _ = struct.unpack_from("<8I", data, offset + i * stride)
        if kind != 1 or not length:
            continue
        if (length > memory or start + length > len(data) or address < base or address + length > base + size or
                any(address < end and address + length > begin for begin, end in ranges)):
            raise ValueError("ELF load segment outside or overlapping ROM")
        image[address - base:address - base + length] = data[start:start + length]
        ranges.append((address, address + length))
    if not ranges or min(start for start, _ in ranges) != base:
        raise ValueError("ELF contains no reset-vector image at the ROM base")
    end = (max(end for _, end in ranges) - base + 3) & ~3
    return [f"{int.from_bytes(image[i:i+4], 'little'):08x}" for i in range(0, end, 4)]
