from pathlib import Path
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
GRAPH_PROFILES = ROOT / "skills/software-engineering-graph/profile-agents"
READ_ONLY_ROLES = {
    "code_reviewer", "evidence_scout", "impact_mapper", "security_reviewer", "software_architect",
}
WORKSPACE_ROLES = {"senior_engineer", "tech_lead", "test_engineer", "validation_executor"}


class AgentProfileTests(unittest.TestCase):
    def test_local_agent_configurations_parse(self):
        for root in (ROOT / ".codex/agents", GRAPH_PROFILES):
            for path in sorted(root.glob("*.toml")):
                with self.subTest(path=path.relative_to(ROOT)):
                    with path.open("rb") as stream:
                        profile = tomllib.load(stream)
                    self.assertEqual(path.stem, profile["name"])
                    for field in ("description", "developer_instructions"):
                        self.assertIsInstance(profile[field], str)
                        self.assertTrue(profile[field].strip())

    def test_graph_profiles_select_the_declared_sandboxes(self):
        profiles = {path.stem: path for path in GRAPH_PROFILES.glob("*.toml")}
        self.assertEqual(READ_ONLY_ROLES | WORKSPACE_ROLES, profiles.keys())
        for name, path in profiles.items():
            with self.subTest(profile=name):
                with path.open("rb") as stream:
                    profile = tomllib.load(stream)
                expected = "read-only" if name in READ_ONLY_ROLES else "workspace-write"
                self.assertEqual(expected, profile["sandbox_mode"])
