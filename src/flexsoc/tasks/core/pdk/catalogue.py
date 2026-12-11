"""Describe the known technology platforms and their explicit digital views."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PDKSpec:
    """Describe one ORFS standard-cell platform, independently of its installation."""

    platform: str
    library: str
    node: str
    classification: str
    corners: tuple[tuple[str, str], ...] = ()
    lef: tuple[str, ...] = ()
    driving_cell: str = ""
    tie_hi: tuple[str, ...] = ()
    tie_lo: tuple[str, ...] = ()
    min_buffer: tuple[str, ...] = ()


# Paths are relative to the selected ORFS platform. The configured platforms
# match the ORFS revision pinned in deploy/runtime.lock; not foundry signoff.
CATALOGUE = {
    "nangate45": PDKSpec("nangate45", "NangateOpenCellLibrary", "45 nm", "academic reference",
        (("typical", "lib/NangateOpenCellLibrary_typical.lib"),),
        ("lef/NangateOpenCellLibrary.tech.lef", "lef/NangateOpenCellLibrary.macro.mod.lef"),
        "BUF_X1", ("LOGIC1_X1", "Z"), ("LOGIC0_X1", "Z"), ("BUF_X1", "A", "Z")),
    "sky130": PDKSpec("sky130hd", "sky130_fd_sc_hd", "130 nm", "open PDK preview",
        (("typical", "lib/sky130_fd_sc_hd__tt_025C_1v80.lib"),),
        ("lef/sky130_fd_sc_hd.tlef", "lef/sky130_fd_sc_hd_merged.lef"),
        "sky130_fd_sc_hd__buf_1", ("sky130_fd_sc_hd__conb_1", "HI"),
        ("sky130_fd_sc_hd__conb_1", "LO"), ("sky130_fd_sc_hd__buf_4", "A", "X")),
    "ihp-sg13g2": PDKSpec("ihp-sg13g2", "sg13g2_stdcell", "130 nm BiCMOS", "open PDK preview",
        (("typical", "lib/sg13g2_stdcell_typ_1p20V_25C.lib"),
         ("slow", "lib/sg13g2_stdcell_slow_1p08V_125C.lib"),
         ("fast", "lib/sg13g2_stdcell_fast_1p32V_m40C.lib")),
        ("lef/sg13g2_tech.lef", "lef/sg13g2_stdcell.lef"), "sg13g2_buf_4",
        ("sg13g2_tiehi", "L_HI"), ("sg13g2_tielo", "L_LO"), ("sg13g2_buf_1", "A", "X")),
    "gf180mcu": PDKSpec("gf180", "gf180mcu_fd_sc_mcu7t5v0", "180 nm", "catalogue only"),
    "asap7": PDKSpec("asap7", "asap7", "7 nm", "predictive academic; catalogue only"),
}
