"""Exercise native TLGen elaboration and the generated integration contract."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import os
import subprocess
import sys

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.interconnect.tlul_gen import native_config

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_tlul"


@pytest.mark.parametrize("buffered", (False, True))
def test_native_tlgen_depths(tmp_path, buffered):
    """Use actual TLGen to prove mixed per-port FIFO depths reach generated RTL."""
    pytest.importorskip("mako")
    settings = json.loads((FIXTURE / "settings.json").read_text())
    composition = Composition.parse(json.loads((FIXTURE / "soc.hjson").read_text()), settings)
    document = json.loads((FIXTURE / "xbar.hjson").read_text())
    if buffered:
        document["nodes"][0].update(pipeline=True)
        document["nodes"][1].update(pipeline=True, req_fifo_pass=True, rsp_fifo_pass=False)
    topology = Topology.parse(document, composition, settings)
    config = native_config(topology, settings)
    assert config["nodes"][1]["addr_range"] == [{"base_addr": "0x80000000", "size_byte": "0x10"}]
    path = tmp_path / "native.json"
    path.write_text(json.dumps(config))
    # Exercise the actual native library on its normalized object. This does not
    # replace the CLI HJSON-parser lifecycle test or fake an EDA result.
    script = '''import json, sys, pathlib, tlgen
xbar = tlgen.validate(json.loads(pathlib.Path(sys.argv[1]).read_text()))
assert xbar is not None and tlgen.elaborate(xbar)
for name, text in tlgen.generate(xbar):
    if name.endswith('.sv'):
        pathlib.Path(sys.argv[2], pathlib.Path(name).name).write_text(text)
'''
    result = subprocess.run([sys.executable, "-c", script, str(path), str(tmp_path)],
                            env=dict(os.environ, PYTHONPATH=os.pathsep.join(str(ROOT / path) for path in ("vendor/opentitan_tlgen/util", "vendor/opentitan_reggen/util"))), cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, (result.stdout, result.stderr)
    rtl = (tmp_path / "xbar_main.sv").read_text()
    pkg = (tmp_path / "tl_main_pkg.sv").read_text()
    assert "tlul_socket_1n" in rtl and "dev_sel_s1n_" in rtl
    assert "ADDR_SPACE_GPIO" in pkg and "32'h 0000000f" in pkg
    assert "32'h 0000001f" in pkg
    # A packed depth of 1 is NOT the upstream all-ones-per-device default.
    assert f".DReqDepth (8'h{1 if buffered else 0})" in rtl
    assert f".DRspDepth (8'h{1 if buffered else 0})" in rtl
    if buffered:
        assert ".HReqPass  (1'b0)" in rtl and ".HRspPass  (1'b0)" in rtl
        assert ".DRspPass  (2'h2)" in rtl and ".DReqPass" not in rtl
    else:
        assert ".HReqDepth (4'h0)" in rtl and ".HRspDepth (4'h0)" in rtl


def test_direct_link_cannot_promise_unmapped_error():
    """Reject the 1:1 profile that native TLGen connects without a decoder."""
    settings = json.loads((FIXTURE / "settings.json").read_text())
    document = json.loads((FIXTURE / "soc.hjson").read_text())
    document["instances"].pop()
    composition = Composition.parse(document, settings)
    xbar = json.loads((FIXTURE / "xbar.hjson").read_text())
    xbar["nodes"].pop()
    xbar["connections"]["uart_host"].pop()
    with pytest.raises(ValueError, match="bypass decode"):
        Topology.parse(xbar, composition, settings)
