import json
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_codex_project_roles_and_model_defaults():
    config = tomllib.loads((ROOT / ".codex/config.toml").read_text())
    assert config["model"] == "gpt-6.2-sol"
    assert config["model_reasoning_effort"] == "medium"
    assert config["agents"]["max_concurrent_threads_per_session"] == 1
    expected = {
        "routine_development": ("gpt-6-luna", "high"),
        "complex_development": ("gpt-6.2-sol", "high"),
        "critical_review": ("gpt-6.2-astra", "medium"),
    }
    for role, (model, effort) in expected.items():
        agent = tomllib.loads((ROOT / f".codex/agents/{role}.toml").read_text())
        assert agent["name"] == role
        assert agent["model"] == model
        assert agent["model_reasoning_effort"] == effort
        assert agent["developer_instructions"].strip()


def test_gemini_project_roles_and_shared_context():
    config = json.loads((ROOT / ".gemini/settings.json").read_text())
    assert config["model"]["name"] == "auto"
    assert config["experimental"]["enableAgents"] is True
    assert "@./AGENTS.md" in (ROOT / "GEMINI.md").read_text().splitlines()
    expected = {
        "routine_development": "flash",
        "complex_development": "pro",
        "critical_review": "pro",
    }
    for role, model in expected.items():
        _, frontmatter, instructions = (
            (ROOT / f".gemini/agents/{role}.md").read_text().split("---", 2)
        )
        agent = yaml.safe_load(frontmatter)
        assert agent["name"] == role
        assert agent["model"] == model
        assert instructions.strip()
