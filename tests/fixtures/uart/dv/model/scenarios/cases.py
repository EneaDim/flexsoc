"""UART functional stimuli and independently specified known-answer frames."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Frame:
    data: int
    bits: tuple[int, ...]

CORNER_FRAMES = (
    Frame(0x00, (0, 0, 0, 0, 0, 0, 0, 0, 0, 1)),
    Frame(0xFF, (0, 1, 1, 1, 1, 1, 1, 1, 1, 1)),
    Frame(0x55, (0, 1, 0, 1, 0, 1, 0, 1, 0, 1)),
    Frame(0xAA, (0, 0, 1, 0, 1, 0, 1, 0, 1, 1)),
)
RECONFIG_FIRST_BYTE = 0x5A
RECONFIG_PARITY_BYTE = 0xC3
PARITY_ERROR_BYTE = 0x5A
PARITY_RECOVERY_BYTE = 0xC3
MODEL_CASES = ("corners", "parity_reconfig", "parity_error")


@dataclass(frozen=True)
class Request:
    address: int
    write: bool = False
    data: int = 0
    byte_enable: int = 0xF

REQUESTS = {
    "host_read": Request(0x10000040, byte_enable=5),
    "host_write": Request(0x10000080, write=True, data=0x12345678),
    "host_alignment": Request(0x10000043),
    "host_byte_enable": Request(0x10000080, write=True, data=0xA5A55A5A, byte_enable=0x5),
}
READ_RESPONSE = (0x12345678, True, (0x5A, 1, 0, 1, 0x12, 0x34, 0x56, 0x78))
HOST_CASES = (*REQUESTS, "read_response_format")
