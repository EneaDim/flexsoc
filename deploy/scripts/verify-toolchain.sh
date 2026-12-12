#!/usr/bin/env bash
# Fail on missing/mismatched tools and run small real native workloads.
set -euo pipefail
source /opt/locks/toolchain.lock
source /opt/locks/runtime.lock

version() {
    local expected=$1
    shift
    local banner
    if ! banner=$("$@" 2>&1); then
        printf 'Version command failed: %s\n%s\n' "$*" "$banner" >&2
        return 1
    fi
    printf '%s\n' "$banner"
    if ! grep -F -- "$expected" <<< "$banner" >/dev/null; then
        printf 'Version mismatch: %s expected %s\n' "$*" "$expected" >&2
        return 1
    fi
}

version "$SLANG_VERSION" slang --version
version "$VERILATOR_VERSION" verilator --version
version "$VERIBLE_VERSION" verible-verilog-syntax --version
version "$VERIBLE_VERSION" verible-verilog-lint --version
version "$IVERILOG_VERSION" iverilog -V
version "$YOSYS_VERSION" yosys -V
version "SBY v${SBY_VERSION}" sby --version
version "EQY v${EQY_VERSION}" eqy --version
version "$BITWUZLA_VERSION" bitwuzla --version
version "$BOOLECTOR_VERSION" boolector --version
version "$OPENSTA_VERSION" sta -version
version "$SURFER_VERSION" surfer --version
version "$SV2V_VERSION" sv2v --version
version "$KLAYOUT_VERSION" klayout -b -v
version "${OPENROAD_REF_PREFIX:0:10}" openroad -version
version "$PYTHON_VERSION" python --version
version "$UV_VERSION" uv --version
version "13.2.0" riscv64-unknown-elf-gcc --version
version "2.42" riscv64-unknown-elf-as --version
# GTKWave initializes GTK even for its version banner. Use a virtual display in CI.
version "$GTKWAVE_VERSION" xvfb-run -a gtkwave --version
for tool in gtkwave fst2vcd vcd2fst btormc btorsim octave g++ ccache yosys-abc dot; do
    command -v "$tool"
done
for ref in slang verilator yosys sby eqy bitwuzla sv2v; do
    key=${ref^^}_REF
    test "$(cat "$FLEXSOC_TOOLCHAIN/.flexsoc/$ref.ref")" = "${!key}"
done
test "$OPENSTA_REF" = "$OPENSTA_ENGINEERING_REF"
test "$(cat "$FLEXSOC_TOOLCHAIN/.flexsoc/opensta.ref")" = "$OPENSTA_DEPLOY_REF"
test "$(cat "$FLEXSOC_TOOLCHAIN/.flexsoc/orfs.ref")" = "$ORFS_REF_PREFIX"
test "$(cat "$FLEXSOC_TOOLCHAIN/.flexsoc/openroad.ref")" = "$OPENROAD_REF_PREFIX"
test "$(cat "$FLEXSOC_TOOLCHAIN/.flexsoc/orfs-klayout.version")" = "$KLAYOUT_VERSION"
test -f "$ORFS_ROOT/flow/Makefile"

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
printf 'digraph FSM { IDLE -> BUSY }\n' | dot -Tsvg > fsm.svg
grep -q '<svg' fsm.svg
cat > dut.sv <<'SV'
module dut(input logic a, b, output logic y);
  assign y = a & b;
endmodule
SV
cat > tb.sv <<'SV'
module tb;
  logic a, b, y;
  dut d(a, b, y);
  initial begin
`ifdef FLEXSOC_FST
    $dumpfile("smoke.fst");
    $dumpvars(0, tb);
`elsif FLEXSOC_VCD
    $dumpfile("smoke.vcd");
    $dumpvars(0, tb);
`endif
    a = 1; b = 1; #1;
    if (y !== 1) $fatal(1, "AND mismatch");
    b = 0; #1;
    if (y !== 0) $fatal(1, "AND mismatch");
    $finish;
  end
endmodule
SV
slang --top dut dut.sv
verible-verilog-syntax dut.sv
verilator --lint-only --top-module dut dut.sv
iverilog -g2012 -ginterconnect -s tb -o sim dut.sv tb.sv
vvp sim
# Exercise actual SystemVerilog-to-Verilog conversion and the converted behavior.
sv2v dut.sv > converted.v
test -s converted.v
iverilog -g2005 -s dut -o converted-check converted.v
iverilog -g2012 -s tb -o converted-sim converted.v tb.sv
vvp converted-sim
# Exercise both trace backends, including generated C++ compilation and linking.
verilator --binary --timing --trace-fst +define+FLEXSOC_FST --Mdir obj_fst --top-module tb -j 2 dut.sv tb.sv
./obj_fst/Vtb
test -s smoke.fst
fst2vcd -f smoke.fst > smoke-fst.vcd
grep -q '\$enddefinitions' smoke-fst.vcd
verilator --binary --timing --trace-vcd +define+FLEXSOC_VCD --Mdir obj_vcd --top-module tb -j 2 dut.sv tb.sv
./obj_vcd/Vtb
test -s smoke.vcd
grep -q '\$enddefinitions' smoke.vcd
yosys -Q -p 'read_verilog -sv dut.sv; synth -top dut; check -assert'
cat > proof.sv <<'SV'
module proof(input a, b);
  wire y = a & b;
  always @* assert (!y || (a && b));
endmodule
SV
cat > proof.sby <<'SBY'
[options]
mode prove
depth 2
[engines]
smtbmc bitwuzla
[script]
read -formal proof.sv
prep -top proof
[files]
proof.sv
SBY
sby -f proof.sby
# Exercise the EQY plugins, partitioning and SBY solver in the assembled runtime.
cat > gate.sv <<'SV'
module dut(input logic a, b, output logic y);
  assign y = ~(~a | ~b);
endmodule
SV
cat > equiv.eqy <<'EQY'
[gold]
read_verilog -sv dut.sv
prep -top dut
[gate]
read_verilog -sv gate.sv
prep -top dut
[strategy induction]
use sby
engine smtbmc bitwuzla
depth 2
timeout 30
EQY
timeout --kill-after=5s 120s eqy -f -j 1 equiv.eqy
test -f equiv/PASS
cat > firmware.c <<'C'
void _start(void) { for (;;) {} }
C
riscv64-unknown-elf-gcc -march=rv32imc -mabi=ilp32 -ffreestanding \
    -nostdlib -Wl,-e,_start firmware.c -o firmware.elf
riscv64-unknown-elf-readelf -h firmware.elf | grep -F ELF32
riscv64-unknown-elf-readelf -h firmware.elf | grep -F RISC-V
octave --no-gui --quiet --eval 'assert(sum([1, 2, 3]) == 6)'
python -c 'import cocotb, numpy, scipy, pytest, hjson, mako'
# Verify the simulator/Python interface without a FlexSoC checkout or vendors.
mkdir cocotb-smoke
cp dut.sv cocotb-smoke/
(
    cd cocotb-smoke
    cat > test_native.py <<'PYTHON'
import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def and_gate(dut):
    """Drive and observe all four input combinations through VPI."""
    for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
        dut.a.value = a
        dut.b.value = b
        await Timer(1, unit="ns")
        assert int(dut.y.value) == (a & b)
PYTHON
    cat > Makefile <<'MAKE'
SIM := verilator
TOPLEVEL_LANG := verilog
VERILOG_SOURCES := $(CURDIR)/dut.sv
COCOTB_TOPLEVEL := dut
COCOTB_TEST_MODULES := test_native
COMPILE_ARGS += --trace-fst
include $(shell cocotb-config --makefiles)/Makefile.sim
MAKE
    make -j 2
    # Require an actual successful test, not just a successful simulator launch.
    python - <<'PYTHON'
import xml.etree.ElementTree as ET

cases = ET.parse("results.xml").findall(".//testcase")
assert len(cases) == 1, cases
assert not any(cases[0].find(tag) is not None for tag in ("failure", "error", "skipped"))
PYTHON
)

# The ORFS fixture is an installation smoke, not a physical signoff claim.
make -C "$ORFS_ROOT/flow" WORK_HOME="$work/orfs" \
    DESIGN_CONFIG="$ORFS_ROOT/flow/designs/nangate45/gcd/config.mk" \
    OPENROAD_EXE="$OPENROAD_EXE" YOSYS_EXE="$YOSYS_EXE" \
    KLAYOUT_CMD="$KLAYOUT_CMD" PYTHON_EXE="$PYTHON_EXE" NUM_CORES=2 floorplan
find "$work/orfs/results" -name 2_floorplan.odb -type f -print -quit | grep -q .
printf '\nNative toolchain smoke: PASS\n'
