"""Identify tracked prose and prompt-bearing configuration."""

from pathlib import PurePosixPath


def surface(path, *, structured=True):
    name = PurePosixPath(path)
    if name.name == "requirements.txt":
        return None
    if name.suffix in {".mdc", ".rules"} or path.startswith(".cursor/rules/"):
        return "rule"
    if name.name == "AGENTS.md":
        return "root" if path == "AGENTS.md" else "scoped-instructions"
    if name.name == "SKILL.md":
        return "skill"
    if name.suffix == ".toml" and any(part in {"agents", "profile-agents"} for part in name.parts):
        return "agent-config"
    if path.endswith("/agents/openai.yaml"):
        return "discovery-metadata"
    if (structured and name.suffix == ".json" and path.startswith(("skills/", "shared/", "tools/"))
            and "tests" not in name.parts and "evals" not in name.parts
            and name.name not in {"package.json", "package-lock.json"}):
        return "structured-resource"
    if name.suffix in {".md", ".txt"}:
        return "document"
    return None


def domain(path, entries):
    return any(path.startswith(entry) if entry.endswith("/") else path == entry for entry in entries)
