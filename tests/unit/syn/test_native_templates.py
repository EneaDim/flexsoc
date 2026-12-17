"""Check every package-owned ABC recipe and native Yosys command template."""
from pathlib import Path
import pytest
from flexsoc.tasks.syn.algorithms import SynthesisAlgorithms, SYNTHESIS_PROFILES
from flexsoc.templates.engine import templates


EXPECTED_COMMANDS = {
    'area0': ('strash', 'dch', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'balance', 'dch', 'map -a', 'topo', 'dnsize -c', 'stime -p', 'print_stats -m'),
    'area1': ('strash', 'dch', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'dch', 'map -a', 'topo', 'dnsize -c', 'stime -p', 'print_stats -m'),
    'area2': ('strash', 'dch', 'balance', 'resub -K 6', 'rewrite', 'refactor', 'resub -K 8', 'rewrite -z', 'balance', 'dch', 'map -a', 'topo', 'buffer -c -N 32', 'dnsize -c', 'stime -p', 'print_stats -m'),
    'area3': ('strash', 'dch', 'map -B 0.9', 'topo', 'stime -c', 'buffer -c -N 24', 'upsize -c', 'dnsize -c', 'stime -p', 'print_stats -m'),
    'delay0': ('strash', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'balance', 'dch', 'map -D 20000', 'topo', 'upsize 20000', 'stime -p', 'print_stats -m'),
    'delay1': ('strash', 'dch', 'balance', 'rewrite', 'refactor', 'dch', 'map -D 20000', 'topo', 'buffer -c -N 32', 'upsize 20000', 'dnsize 20000', 'stime -p', 'print_stats -m'),
    'delay2': ('strash', 'dch', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'balance', 'dch', 'map -D 20000', 'topo', 'stime -c', 'buffer -c -N 32', 'upsize 20000', 'stime -p', 'print_stats -m'),
    'delay3': ('strash', 'dch', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'balance', 'rewrite', 'refactor', 'dch', 'map -D 20000', 'topo', 'stime -c', 'buffer -c -N 24', 'upsize 20000', 'dnsize 20000', 'stime -p', 'print_stats -m'),
    'delay4': ('strash', 'dch', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'balance', 'rewrite', 'refactor', 'rewrite -z', 'dch', 'map -D 20000', 'topo', 'stime -c', 'buffer -c -N 16', 'upsize 20000', 'stime -p', 'print_stats -m'),
}


# Each controlled experiment changes exactly one part of the baseline sequence.
for name, original, replacement in (
    ("area4", "buffer -c -N 24", "buffer -c -N 16"),
    ("area5", "buffer -c -N 24", "buffer -c -N 32"),
    ("area6", "buffer -c -N 24", "buffer -c -N 48"),
    ("area7", "map -B 0.9", "map -B 0.8"),
    ("area8", "map -B 0.9", "map -B 1.0"),
    ("area9", "dnsize -c", None),
    ("power0", "map -B 0.9", "map -B 0.9 -p"),
):
    EXPECTED_COMMANDS[name] = tuple(
        replacement if command == original else command
        for command in EXPECTED_COMMANDS["area3"]
        if command != original or replacement is not None
    )
for name, mapping in (("nf0", "&nf"), ("nf1", "&nf -D 20000")):
    EXPECTED_COMMANDS[name] = (
        "strash", "&get -n", "&dch -f", mapping, "&put",
        *EXPECTED_COMMANDS["area3"][3:],
    )


@pytest.mark.parametrize("profile", SYNTHESIS_PROFILES)
def test_recipe_commands(profile):
    """Render the original command sequence with the authored target, not Python-built Tcl."""
    script = SynthesisAlgorithms.abc_script(profile, 20)
    assert tuple(line for line in script.splitlines() if line.strip() and not line.startswith("#")) == EXPECTED_COMMANDS[profile]
    template_dir = Path(__file__).resolve().parents[3] / "src/flexsoc/templates/syn/abc"
    assert (template_dir / f"{profile}.abc.j2").is_file()
    assert set(p.name for p in template_dir.glob("*.abc.j2")) == {f"{name}.abc.j2" for name in SYNTHESIS_PROFILES}
    alternate = SynthesisAlgorithms.abc_script(profile, 7.5)
    if profile.startswith("delay"):
        assert "map -D 7500" in alternate
    elif profile == "nf1":
        assert "&nf -D 7500" in alternate


@pytest.mark.parametrize("physical_cells", (False, True))
def test_yosys_commands_are_template_owned(physical_cells):
    """Render both native tie and buffer choices without opaque script strings."""
    text = templates.render("syn/yosys/synth_asic.ys.j2", top="demo", liberty="/tech/cells.lib",
        gold_json="/run/gold.json", selection="/run/select.txt", selected="/run/selected.txt",
        selection_count=2, plot="", abc_script="/run/profile.abc",
        constraints="/run/abc.constr", tie_hi=("HI", "Y") if physical_cells else (),
        tie_lo=("LO", "Y") if physical_cells else (), min_buffer=("BUF", "A", "Y") if physical_cells else (),
        raw_v="/run/demo.v", raw_json="/run/demo.json")
    assert "read_json /run/gold.json" in text
    assert "select -assert-count 2 %" in text and "setattr -set keep 1" in text
    assert "abc -keepff -liberty /tech/cells.lib -script /run/profile.abc -constr /run/abc.constr" in text
    assert ("hilomap -singleton -hicell HI Y -locell LO Y" in text) == physical_cells
    assert ("insbuf -buf BUF A Y" in text) == physical_cells
    assert "check -assert -mapped" in text and "write_json /run/demo.json" in text
