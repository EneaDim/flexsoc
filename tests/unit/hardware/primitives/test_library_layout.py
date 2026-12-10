"""Guard the authored RTL naming, placement and basic source conventions."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import re

ROOT = TEST_REPOSITORY
LIBRARY = ROOT / "hw/ips/prim"


def test_elementary_library_layout_and_style():
    """All elementary definitions use the FlexSoC namespace and one file per module."""
    groups = {"arithmetic", "cdc", "clock", "control", "sequential", "signal", "storage"}
    assert not list(LIBRARY.glob("*.sv")), "elementary RTL belongs in a functional subdirectory"
    files = sorted(path for path in LIBRARY.rglob("*.sv")
                   if path.relative_to(LIBRARY).parts[0] != "soc")
    assert groups <= {path.relative_to(LIBRARY).parts[0] for path in files}
    assert all(path.stem.startswith("fx_prim_") for path in files)
    assert len({path.stem for path in files}) == len(files)
    for path in files:
        text = path.read_bytes().decode("ascii")
        declarations = re.findall(r"^(?:module|package)\s+(\w+)", text, re.MULTILINE)
        assert declarations == [path.stem], path
        assert text.endswith("\n") and "\r" not in text and "\t" not in text, path
        assert all(len(line) <= 100 and line == line.rstrip() for line in text.splitlines()), path
        assert not re.search(r"(?m)^\s*(?:assert|assume|cover)\s+property\b", text), path
