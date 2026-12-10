"""Known-answer functional checks for the processorless memory subsystem."""

# 1. Independent transactions and oracle.
SCENARIO = "functional"
LINE = bytes(range(64))
OTHER = bytes(reversed(range(64)))
PATCHED = b"\x00\x01\x02\xa5\x5a" + bytes(range(5, 64))


# 2. CPU/DMA functional traffic uses named endpoints, not a modeled interconnect.
def verify(model):
    """Check storage, byte enables, endpoint bounds and reset retention."""
    import pytest

    model.write("ram", 0, LINE)
    model.write("ram", 64, OTHER)
    assert model.read("ram", 0, 64) == LINE
    assert model.read("ram", 64, 64) == OTHER
    model.write("ram", 2, b"\xff\xa5\x5a\xff", (False, True, True, False))
    assert model.read("ram", 0, 64) == PATCHED
    model.reset()
    assert model.read("ram", 0, 64) == PATCHED
    assert model.read("ram", 64, 64) == OTHER
    with pytest.raises(ValueError):
        model.write("ram", 0xFFFF, b"\x01\x02")
    with pytest.raises(ValueError):
        model.read("ram", -1, 1)
    with pytest.raises(ValueError):
        model.write("ram", 0, b"\xff", ())
    assert model.read("ram", 0, 64) == PATCHED
