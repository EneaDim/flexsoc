"""Functional Ethernet tests, using independent expected packet outcomes."""

import binascii
import json
import os
import random
from pathlib import Path

import pytest


from ethernet_model import (
    PREAMBLE,
    ReferenceModel,
    corrupt_fcs,
    crc32_eth,
    decode_rx,
    encode_tx,
    fcs_octets,
    mii_low_nibble_first,
    mii_to_gmii,
    speed_descriptor,
)
from scenarios import (
    GMII_MIN_1000,
    GMII_PAD_1000,
    MII_100,
    MII_10,
    GMII_BAD_FCS,
    MII_PHY_ERROR,
    GMII_NO_PAD,
    GMII_LONG,
    GMII_IFG_20,
)


# Frame encoding and decoding

@pytest.mark.parametrize(
    "raw, expected_crc",
    (
        (b"", 0),
        (b"123456789", 0xCBF43926),
        (b"\x00", 0xD202EF8D),
        (bytes(range(256)), 0x29058C73),
    ),
    ids=("empty", "crc_reference_123456789", "zero_byte", "all_octets"),
)
def test_crc_known(raw, expected_crc):
    """Check CRC-32 against fixed vectors and an independent library."""
    assert crc32_eth(raw) == expected_crc
    assert crc32_eth(raw) == binascii.crc32(raw)


@pytest.mark.parametrize("length", (0, 1, 14, 59, 60, 61, 100, 1500))
def test_roundtrip_pad(length):
    """Padding preserves the body and produces a minimum Ethernet frame."""
    body = bytes([length % 256]) * length
    frame = encode_tx(body)
    expected = body + bytes(max(60 - length, 0))

    assert frame.body == expected
    assert frame.wire[:8] == PREAMBLE
    assert frame.wire[-4:] == fcs_octets(expected)

    received = decode_rx(frame.wire)
    assert received.body == expected
    assert received.valid_fcs and not received.bad_frame
    assert not received.bad_fcs


@pytest.mark.parametrize("length", (0, 1, 59, 60, 61, 1500))
def test_no_padding(length):
    """Disabling padding preserves the original MAC frame body."""
    body = bytes(index & 255 for index in range(length))
    assert decode_rx(encode_tx(body, padding=False).wire).body == body


@pytest.mark.parametrize("bit", (0, 1, 7, 8, 15, 16, 31))
def test_bad_fcs_each_octet(bit):
    """Any selected corruption of the FCS is detected by receive."""
    wire = encode_tx(b"\x40" * 100).wire
    received = decode_rx(corrupt_fcs(wire, bit))
    assert received.bad_frame and received.bad_fcs
    assert not received.valid_fcs


def test_long_frame_roundtrip():
    """Long MAC bodies retain their bytes and carry a correct FCS."""
    body = bytes((index * 37 + 11) & 255 for index in range(1514))
    frame = encode_tx(body)
    assert frame.body == body
    assert len(frame.wire) == len(PREAMBLE) + 1514 + 4
    assert frame.wire[-4:] == fcs_octets(body)
    received = decode_rx(frame.wire)
    assert received.body == body
    assert received.valid_fcs and not received.bad_frame


def test_phy_error_with_good_fcs():
    """A PHY error rejects a frame even when its checksum is valid."""
    received = decode_rx(encode_tx(b"\x01" * 100).wire, phy_error=True)
    assert received.valid_fcs and received.bad_frame
    assert not received.bad_fcs and received.phy_error


def test_short_or_bad_preamble():
    """Malformed and truncated wire frames are rejected."""
    with pytest.raises(ValueError):
        decode_rx(b"")
    with pytest.raises(ValueError):
        decode_rx(b"\xff" * 9)


# MII encoding and link configuration

@pytest.mark.parametrize("octets", (b"", b"\x12", bytes(range(256))),
                         ids=("empty", "single_octet", "all_octets"))
def test_mii_roundtrip(octets):
    """Converting to and from low-nibble-first MII preserves bytes."""
    assert mii_to_gmii(mii_low_nibble_first(octets)) == octets


def test_mii_order():
    """MII encodes the low nibble before the high nibble."""
    assert mii_low_nibble_first(b"\xab\x53") == (11, 10, 3, 5)


@pytest.mark.parametrize("nibbles", ([16, 1], [0], [-1, 1]))
def test_reject_bad_mii(nibbles):
    """MII rejects invalid symbols or a dangling nibble."""
    with pytest.raises(ValueError):
        mii_to_gmii(nibbles)


@pytest.mark.parametrize(
    "speed, code, interface, clock",
    ((10, 0, "MII", 2_500_000),
     (100, 1, "MII", 25_000_000),
     (1000, 2, "GMII", 125_000_000)),
)
def test_speeds(speed, code, interface, clock):
    """Only supported nominal Ethernet rates are described."""
    assert speed_descriptor(speed) == (code, interface, clock)


def test_speed_unknown():
    """Unsupported speed selection is rejected."""
    with pytest.raises(ValueError):
        speed_descriptor(2500)


@pytest.mark.parametrize("ifg", (0, 1, 11, 256))
def test_ifg_rejected(ifg):
    """Inter-frame gaps outside the supported range are rejected."""
    with pytest.raises(ValueError):
        encode_tx(b"x" * 60, ifg=ifg)


def test_ifg_valid():
    """The minimum and maximum accepted inter-frame gaps are retained."""
    assert encode_tx(b"abcdef" * 10, ifg=12).ifg_octets == 12
    assert encode_tx(b"abcdef" * 10, ifg=255).ifg_octets == 255


# Functional model state; these are not CSR or RTL access tests.

def test_functional_reset_defaults():
    """A new model starts with disabled links and empty events."""
    model = ReferenceModel()
    assert not model.tx_enabled and not model.rx_enabled
    assert model.ifg == 12 and model.speed_mbps is None
    assert all(value == 0 for value in model.counters.values())


def test_functional_configuration():
    """Configuration takes effect without RTL handshakes or registers."""
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True, ifg=24)
    assert model.tx_enabled and model.rx_enabled and model.ifg == 24
    assert model.transmit(b"a" * 60).ifg_octets == 24

    model.configure(tx_enabled=False)
    with pytest.raises(ValueError):
        model.transmit(b"a" * 60)


def test_functional_events():
    """Observable events can be enabled, recorded and cleared by name."""
    model = ReferenceModel()
    model.enabled_events.add("rx_bad_frame")
    model.record_event("tx_underflow")
    model.record_event("rx_bad_frame")
    assert model.events == {"tx_underflow", "rx_bad_frame"}
    assert model.events & model.enabled_events == {"rx_bad_frame"}

    model.clear_events("rx_bad_frame")
    assert model.events == {"tx_underflow"}


def test_functional_counter_wrap():
    """Functional event counters wrap after their maximum 32-bit value."""
    model = ReferenceModel()
    model.counters["rx_bad_fcs"] = 0xFFFFFFFF
    model.record_event("rx_bad_fcs")
    assert model.counters["rx_bad_fcs"] == 0


def test_functional_speed():
    """Speed is a physical rate, rather than an encoded register field."""
    model = ReferenceModel()
    model.configure(speed_mbps=1000)
    assert model.speed_mbps == 1000
    with pytest.raises(ValueError):
        model.configure(speed_mbps=2500)


def test_functional_reset_clears_events():
    """Reset restores configuration and the recorded functional events."""
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True, ifg=20, speed_mbps=100)
    model.record_event("tx_underflow")
    model.reset()
    assert not model.tx_enabled and not model.rx_enabled
    assert model.ifg == 12 and model.speed_mbps is None
    assert not model.events and not any(model.counters.values())


# Authored packet scenarios

# Authored packet scenarios: one test per behavior, without a generic test dispatcher.


def test_gmii_min_1000():
    """Check independently authored Ethernet behavior for gmii_min_1000."""
    scenario = GMII_MIN_1000
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_gmii_pad_1000():
    """Check independently authored Ethernet behavior for gmii_pad_1000."""
    # 1. Functional intent only: the Model does not know the CSR transport.
    scenario = GMII_PAD_1000
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)

    # 2. Independent known-answer checks.
    # Check every wire octet against an independent CRC implementation before
    # exporting. The Model describes logical packets, not CSR addresses or clocks.
    expected_wire = PREAMBLE + expected_body + binascii.crc32(expected_body).to_bytes(4, "little")
    assert frame.wire == expected_wire
    assert received.valid_fcs and not received.bad_frame
    # 3. Export the already checked workload, never a new expected result.
    artifacts = os.environ.get("FLEXSOC_MODEL_ARTIFACTS")
    if artifacts:
        packet_fields = {"data": {"width": 8, "signed": False},
                         "last": {"width": 1, "signed": False},
                         "error": {"width": 1, "signed": False}}
        wire_fields = {"data": {"width": 8, "signed": False},
                       "error": {"width": 1, "signed": False}}

        def packet_records(body):
            return [{"data": byte, "last": int(index == len(body) - 1), "error": 0}
                    for index, byte in enumerate(body)]

        def wire_records(frame_bytes):
            return [{"data": byte, "error": 0} for byte in frame_bytes]

        data = {
            "schema": 1, "case": scenario.name, "seed": 1,
            "configuration": {"speed": scenario.speed_mbps, "length": len(scenario.body),
                              "padding": scenario.padding, "ifg": scenario.ifg,
                              "bad_fcs": scenario.bad_fcs, "phy_error": scenario.phy_error},
            "inputs": {"packet_tx": {"fields": packet_fields, "records": packet_records(scenario.body)},
                       "wire_rx": {"fields": wire_fields, "records": wire_records(expected_wire)}},
            "expected": {"wire_tx": {"fields": wire_fields, "records": wire_records(expected_wire)},
                         "packet_rx": {"fields": packet_fields, "records": packet_records(expected_body)}},
        }
        path = Path(artifacts) / "vectors" / f"{data['case']}-{data['seed']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")


def test_mii_100():
    """Check independently authored Ethernet behavior for mii_100."""
    scenario = MII_100
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_mii_10():
    """Check independently authored Ethernet behavior for mii_10."""
    scenario = MII_10
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_gmii_bad_fcs():
    """Check independently authored Ethernet behavior for gmii_bad_fcs."""
    scenario = GMII_BAD_FCS
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_mii_phy_error():
    """Check independently authored Ethernet behavior for mii_phy_error."""
    scenario = MII_PHY_ERROR
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_gmii_no_pad():
    """Check independently authored Ethernet behavior for gmii_no_pad."""
    scenario = GMII_NO_PAD
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_gmii_long():
    """Check independently authored Ethernet behavior for gmii_long."""
    scenario = GMII_LONG
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_gmii_ifg_20():
    """Check independently authored Ethernet behavior for gmii_ifg_20."""
    scenario = GMII_IFG_20
    model = ReferenceModel()
    model.configure(tx_enabled=True, rx_enabled=True,
                    speed_mbps=scenario.speed_mbps, ifg=scenario.ifg)
    frame = model.transmit(scenario.body, padding=scenario.padding)
    expected_body = (scenario.body.ljust(max(len(scenario.body), 60), b"\x00")
                     if scenario.padding else scenario.body)
    assert frame.body == expected_body
    assert frame.wire[:8] == PREAMBLE
    assert frame.ifg_octets == scenario.ifg
    wire = corrupt_fcs(frame.wire) if scenario.bad_fcs else frame.wire
    received = model.receive(wire, phy_error=scenario.phy_error)
    assert received.body == expected_body
    assert received.bad_fcs == scenario.bad_fcs
    assert received.phy_error == scenario.phy_error
    assert received.bad_frame == (scenario.bad_fcs or scenario.phy_error)


def test_random_independent_crc_crosscheck():
    """Random deterministic samples agree with an independent CRC library."""
    rng = random.Random(20261016)
    for _ in range(128):
        length = rng.randrange(1519)
        sample = bytes(rng.randrange(256) for _ in range(length))
        assert crc32_eth(sample) == binascii.crc32(sample)
