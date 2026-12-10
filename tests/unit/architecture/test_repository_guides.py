"""Keep the domain guides and agent skill inventory navigable and scalable."""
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
    for folder in ("quickstart", "tutorials", "e2e"):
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
