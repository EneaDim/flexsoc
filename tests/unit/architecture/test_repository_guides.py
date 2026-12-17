"""Keep the domain guides and agent skill inventory navigable and scalable."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
import re
import subprocess

from tests.support.paths import REPOSITORY


def test_lowercase_guide_names_and_local_links():
    """All repository guide filenames are lowercase and local links resolve."""
    for folder in ("docs", "agents"):
        for document in (REPOSITORY / folder).rglob("*.md"):
            assert document.name == document.name.lower(), document
            for link in re.findall(r"\]\(([^)]+)\)", document.read_text()):
                target = link.split("#", 1)[0]
                if not target or "://" in target or target.startswith("mailto:"):
                    continue
                assert (document.parent / target).exists(), (document, link)


def test_agent_profiles_and_skill_names():
    """Each profile is discoverable, owns knowledge and uses the shared CLI skill."""
    agents = REPOSITORY / "agents"
    index = (agents / "readme.md").read_text()
    names = set()
    for profile in agents.rglob("profile.md"):
        assert profile.relative_to(agents).as_posix() in index
        assert (profile.parent / "kb/knowledge.md").is_file()
        assert list(profile.parent.glob("skills/*/skill.md"))
    for skill in agents.rglob("skill.md"):
        match = re.match(r"---\nname: ([a-z0-9-]+)\ndescription:", skill.read_text())
        assert match and match[1] == skill.parent.name, skill
        assert match[1] not in names, skill
        names.add(match[1])
        if "shared" not in skill.relative_to(agents).parts:
            assert "shared/skills/flexsoc-cli/skill.md" in skill.read_text(), skill


def test_learning_guides_are_indexed_and_shell_examples_parse():
    """Keep every learning chapter reachable and validate Bash syntax without running producers."""
    docs = REPOSITORY / "docs"
    for folder in ("tutorials", "reference", "development"):
        root = docs / folder
        index = root / "readme.md"
        text = index.read_text(encoding="utf-8")
        linked = {
            (root / link.split("#", 1)[0]).resolve()
            for link in re.findall(r"\]\(([^)]+)\)", text)
            if "://" not in link and not link.startswith("#")
        }
        for document in sorted(root.rglob("*.md")):
            if document != index:
                assert document.resolve() in linked, document
            blocks = re.findall(r"```(?:bash|sh)\n(.*?)\n```",
                                document.read_text(encoding="utf-8"), re.DOTALL)
            for number, block in enumerate(blocks, 1):
                result = subprocess.run(["bash", "-n"], input=block, text=True,
                                        capture_output=True, check=False)
                assert result.returncode == 0, (document, number, result.stderr)


def test_numbered_primary_tutorials():
    """The main index presents one ordered entry for each primary project."""
    root = REPOSITORY / "docs/tutorials"
    expected = [
        "01_ethernet.md",
        "02_single_clock_dsp.md",
        "03_multi_clock_dsp.md",
        "04_processorless_soc.md",
        "05_processor_soc.md",
        "06_bottom_up_module.md",
    ]
    assert sorted(p.name for p in root.glob("[0-9][0-9]_*.md")) == expected
    text = (root / "readme.md").read_text()
    offsets = [text.index(f"]({name})") for name in expected]
    assert offsets == sorted(offsets)
    for document in expected:
        text = (root / document).read_text()
        commands = ["fx config --init", "fx graph --run", "fx rtest --run"]
        if document != "05_processor_soc.md":
            commands.extend(("fx model --setup", "fx mtest --run"))
        for command in commands:
            assert command in text, (document, command)


def test_documentation_layout_and_root_index():
    """Keep the user reference, complete tutorials and contributor guides separate."""
    docs = REPOSITORY / "docs"
    assert {path.name for path in docs.iterdir() if path.is_dir()} == {
        "reference", "tutorials", "development"
    }
    fundamentals = {"01_installation.md", "02_architecture.md", "03_workspace.md", "04_quickstart.md"}
    assert {path.name for path in docs.glob("*.md")} == fundamentals | {"readme.md"}
    index = (docs / "readme.md").read_text()
    for path in fundamentals | {"reference/readme.md", "tutorials/readme.md", "development/readme.md"}:
        assert f"]({path})" in index
    for document in docs.glob("*.md"):
        for block in re.findall(r"```(?:bash|sh)\n(.*?)\n```", document.read_text(), re.DOTALL):
            result = subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True, check=False)
            assert result.returncode == 0, (document, result.stderr)


def test_numbered_engineering_reference():
    """Keep the numbered chapters ordered; preserve anchors on other topic guides."""
    root = REPOSITORY / "docs/reference"
    expected = ["01_lifecycle_and_evidence.md", "02_specification.md",
                "03_model_and_model_tests.md", "04_rtl_design.md",
                "05_structural_verification.md",
                "06_functional_verification.md",
                "07_formal_verification.md",
                "08_technology_and_synthesis.md", "09_physical_implementation.md",
                "10_timing_and_power.md", "11_gate_verification_and_signoff.md",
                "12_trace_qualification_release_and_reporting.md", "13_soc_integration.md"]
    assert sorted(p.name for p in root.glob("[0-9][0-9]_*.md")) == expected
    index = (root / "readme.md").read_text()
    positions = [index.index(f"]({name})") for name in expected]
    assert positions == sorted(positions)


def test_fundamental_documented_contracts(capsys):
    """Check actual public option names against the owning chapters."""
    from flexsoc.interfaces.cli.main import COMMANDS, app

    docs = REPOSITORY / "docs"
    shared = (docs / "03_workspace.md").read_text()
    chapters = {
        "01_installation.md": ("doctor", "vendor"),
        "02_architecture.md": (),
        "03_workspace.md": ("config",),
        "reference/01_lifecycle_and_evidence.md": ("evidence",),
        "reference/02_specification.md": ("spec",),
        "reference/03_model_and_model_tests.md": ("model", "mtest"),
        "reference/04_rtl_design.md": ("csr", "fsm", "rtl", "flist", "graph", "sdc"),
        "reference/05_structural_verification.md": ("lint", "cdc", "rdc", "dft"),
        "reference/06_functional_verification.md": ("tb", "rtest", "coverage"),
        "reference/07_formal_verification.md": ("formal",),
        "reference/08_technology_and_synthesis.md": ("pdk", "syn", "ppa"),
        "reference/09_physical_implementation.md": ("impl",),
        "reference/10_timing_and_power.md": ("sta", "power_estimate", "power_analysis", "fusion"),
        "reference/11_gate_verification_and_signoff.md": ("gls", "eqy", "signoff"),
        "reference/12_trace_qualification_release_and_reporting.md": ("trace", "qualify", "package", "report"),
        "reference/13_soc_integration.md": ("soc",),
    }
    documented = [stage for stages in chapters.values() for stage in stages]
    assert len(documented) == len(set(documented))
    assert set(documented) == set(COMMANDS)
    for path, stages in chapters.items():
        text = (docs / path).read_text()
        assert re.search(r"```mermaid\n(?:flowchart|sequenceDiagram|stateDiagram-v2|classDiagram)\b", text)
        assert len(re.findall(r"(?m)^```", text)) % 2 == 0
        # Native generated script paths and deployment utilities are legitimate;
        # the internal IP workflow runner is not a public reference operation.
        assert not re.search(r"scripts/run_ip_flow\.py|\bR[0-9]{3}\b", text)
        for stage in stages:
            assert app([stage, "-h"]) == 0
            help_text = capsys.readouterr().out
            options = re.findall(r"(?m)^  (?:-\w, )?(--[a-z][a-z0-9-]*)\b", help_text)
            assert options, stage
            for option in options:
                assert option in text or option in shared, (stage, option)


def test_documented_config_schema(tmp_path):
    """Validate the authored JSON examples using the real Config schema."""
    import json
    from flexsoc.tasks.config.config import Configuration

    text = (REPOSITORY / "docs/03_workspace.md").read_text()
    for block in re.findall(r"```json\n(.*?)\n```", text, re.DOTALL):
        values = json.loads(block)
        if "name" in values:
            Configuration(tmp_path).check(values)



def test_documented_saturation_workflow(tmp_path, monkeypatch):
    """Execute the authored Markdown examples with real Spec and Python Model Tests."""
    import json
    from tests.support.cli import CLIClient
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    docs = REPOSITORY / "docs/reference"
    spec = (docs / "02_specification.md").read_text()
    model = (docs / "03_model_and_model_tests.md").read_text()
    run = tmp_path / "saturation"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = CLIClient()

    def execute(*args):
        return cli.execute(*args, "--isolated").require()

    execute("config", "--init", "--name", "demo", "--version", "1.0.0")
    execute("config", "--validate")
    execute("spec", "--setup")
    (run / "spec/cds.md").write_text("# Customer intent\n\nSigned 16-bit saturating addition.\n")
    tds, = re.findall(r"```markdown\n(.*?)\n```", spec, re.DOTALL)
    requirements, testplan = re.findall(r"```yaml\n(.*?)\n```", spec, re.DOTALL)
    for name, content in (("tds.md", tds), ("requirements.yaml", requirements),
                          ("testplan.yaml", testplan)):
        (run / "spec" / name).write_text(content + "\n")
    execute("spec", "--validate")
    accepted = EvidenceStore(run).inspect_one("spec")
    assert (accepted.state, accepted.freshness, accepted.integrity) == (
        "ACCEPTED", "CLEAN", "VERIFIED")
    execute("model", "--setup", "--lang", "python")
    execute("mtest", "--setup", "--lang", "python")
    implementation, checks = re.findall(r"```python\n(.*?)\n```", model, re.DOTALL)
    (run / "design/model/demo_model.py").write_text(implementation + "\n")
    (run / "dv/model/demo_model_tests.py").write_text(checks + "\n")
    execute("model", "--validate")
    execute("mtest", "--validate")
    execute("mtest", "--run")
    summary = json.loads((run / "dv/model/results/summary.json").read_text())
    assert summary["status"] == "PASS"
    assert summary["cases"] == {"test_saturation": "PASS"}
    assert summary["runners"] == {"python": 0}
    recorded = EvidenceStore(run).inspect_one("dv/model")
    assert (recorded.state, recorded.freshness, recorded.integrity) == (
        "RECORDED", "CLEAN", "VERIFIED")
    execute("mtest", "--report")
    assert (run / "dv/model/reports/index.html").is_file()



def test_documented_fsm_workflow(tmp_path, monkeypatch):
    """Generate the documented two-state controller and verify its pattern inventory."""
    import json
    from tests.support.cli import CLIClient
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    text = (REPOSITORY / "docs/reference/04_rtl_design.md").read_text()
    run = tmp_path / "controller"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = CLIClient()

    def execute(*args):
        return cli.execute(*args, "--isolated").require()

    execute("config", "--init", "--name", "demo")
    execute("config", "--validate")
    execute("fsm", "--setup", "--name", "controller")
    folder = run / "design/rtl/fsm/controller"
    transitions = re.search(r"```text\n(IDLE -> .*?)\n```", text, re.DOTALL)[1]
    states = re.search(r"```csv\n(.*?)\n```", text, re.DOTALL)[1]
    (folder / "controller.txt").write_text(transitions + "\n")
    (folder / "controller.csv").write_text(states + "\n")
    execute("fsm", "--validate", "--name", "controller")
    execute("fsm", "--run", "--name", "controller", "--publish-rtl", "--publish-dv")
    patterns = json.loads((folder / "controller_patterns.json").read_text())
    assert {(p["from"], p["to"]) for p in patterns} == {("IDLE", "BUSY"), ("BUSY", "IDLE")}
    assert (run / "design/rtl/core/controller.sv").read_bytes() == (folder / "controller.sv").read_bytes()
    record = EvidenceStore(run).inspect_one("design/rtl/fsm/controller/generation")
    assert (record.state, record.freshness, record.integrity) == ("RECORDED", "CLEAN", "VERIFIED")



def test_documented_crossing_catalog_and_intent():
    """Keep documented rules tied to their implementation and retired IDs out of the catalog."""
    from flexsoc.tasks.dv.rtl.cdc.checks import RULES as cdc_rules
    from flexsoc.tasks.dv.rtl.rdc.checks import RULES as rdc_rules

    text = (REPOSITORY / "docs/reference/05_structural_verification.md").read_text()
    for key, rule in {**cdc_rules, **rdc_rules}.items():
        assert f"| {key} | {rule['name']} | {rule['purpose']} |" in text
    assert set(re.findall(r"(?m)^\| ((?:CDC|RDC)-[0-9]+) \|", text)) == set(cdc_rules) | set(rdc_rules)
    assert "CDC-017" not in cdc_rules
    assert "Accellera is an engineering reference only" in text
    assert "accellera_cdc::" not in text



def test_documented_functional_scenario(tmp_path):
    """Load the actual authored example and check its configured payload contract."""
    import json
    from dataclasses import fields
    from flexsoc.tasks.dv.rtl.functional.scenario import Scenario, load_scenario

    text = (REPOSITORY / "docs/reference/06_functional_verification.md").read_text()
    for field in fields(Scenario):
        assert f"| `{field.name}` |" in text
    bindings = json.loads(re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)[0])
    example = next(block for block in re.findall(r"```python\n(.*?)\n```", text, re.DOTALL)
                   if '"adder", sequence' in block)
    root = tmp_path / "dv/rtl/functional/scenarios"
    root.mkdir(parents=True)
    (root / "__init__.py").touch()
    (root / "adder.py").write_text(example)
    prepare_support(root.parent)
    scenario = load_scenario(root, "adder", seed=7)
    scenario.validate(clocks={"clk_i"}, interfaces=bindings["verification_interfaces"])
    assert scenario.seed == 7
    assert tuple(record["a"] + record["b"] for record in scenario.inputs["operands"]) == (15, 0, 16)
    assert tuple(record["data"] for record in scenario.expected["sum_out"][0].records) == (15, 0, 16)



def test_documented_formal_authoring(tmp_path):
    """Validate the documented configuration and exact named native checker source."""
    import json
    from flexsoc.tasks.dv.rtl.formal.config import DEFAULTS, read_config
    from flexsoc.tasks.dv.rtl.formal.sby import inventory, normalized

    text = (REPOSITORY / "docs/reference/07_formal_verification.md").read_text()
    defaults = json.loads(re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)[0])
    assert defaults == DEFAULTS
    path = tmp_path / "formal.json"
    path.write_text(json.dumps(defaults))
    assert read_config(path) == DEFAULTS
    checker = next(block for block in re.findall(r"```systemverilog\n(.*?)\n```", text, re.DOTALL)
                   if "module tiny_check" in block)
    assert inventory(checker, native_only=True) == {"Check_A": "ASSERT", "Check_C": "COVER"}
    assert normalized("bmc", "PASS", "PASS", False) == "UNKNOWN"
    assert normalized("prove", "FAIL", "FAIL", True) == "FAILED"
    assert normalized("cover", "PASS", "PASS", True) == "COVERED"


def test_ethernet_tutorial_scenario_inventory(tmp_path):
    """Keep the tutorial's case list aligned with real factories and Config bindings."""
    import json
    import yaml
    from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario, scenario_sources

    fixture = REPOSITORY / "tests/fixtures/ethernet"
    folder = fixture / "dv/rtl/functional/scenarios"
    config = json.loads((fixture / "config/settings.json").read_text())
    clocks = {domain["clock"] for domain in config["clock_domains"]}
    plan = yaml.safe_load((fixture / "spec/testplan.yaml").read_text())
    text = (REPOSITORY / "docs/tutorials/01_ethernet.md").read_text()
    names = {path.stem for path in scenario_sources(folder)}
    assert len(names) == 21
    assert names == {name for item in plan["items"] for name in item.get("tests", [])}
    from tests.support.rtl import author_ethernet_replay

    folder = author_ethernet_replay(tmp_path / "ethernet")
    prepare_support(folder.parent)
    for name in names:
        assert f"`{name}`" in text, name
        scenario = load_scenario(folder, name, seed=1)
        scenario.validate(clocks=clocks, interfaces=config["verification_interfaces"])
