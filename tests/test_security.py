"""Static safety checks: no API keys in project files, no ground truth or test scripts in agent code."""

import os
import re

from claimpilot.documents import PROJECT_ROOT

KEY_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")
SKIP_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".claude"}
TEXT_SUFFIXES = {".py", ".md", ".json", ".jsonl", ".toml", ".txt", ".yml", ".yaml", ".cfg", ".ini", ".lock", ".example"}
AGENT_DIR = PROJECT_ROOT / "src" / "claimpilot"


def project_text_files():
    for root, dirs, files in os.walk(PROJECT_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
                continue  # the secret file itself is never opened, not even by tests
            path = os.path.join(root, name)
            if os.path.splitext(name)[1] in TEXT_SUFFIXES:
                yield path


def test_no_api_key_in_project_files():
    leaks = []
    for path in project_text_files():
        with open(path, encoding="utf-8", errors="ignore") as handle:
            if KEY_PATTERN.search(handle.read()):
                leaks.append(path)
    assert leaks == []


def agent_sources():
    """Agent code, prompts and the dashboard: none of them may read the ground truth."""
    sources = [p for p in AGENT_DIR.glob("*.py") if p.name != "evaluation.py"] + [PROJECT_ROOT / "app.py"]
    prompts = PROJECT_ROOT / "prompts"
    if prompts.is_dir():
        sources += list(prompts.glob("*"))
    return sources


def test_agent_code_and_prompts_never_touch_the_ground_truth():
    for path in agent_sources():
        text = path.read_text(encoding="utf-8")
        assert "ground_truth" not in text and "expected.json" not in text, path.name


def test_only_the_llm_module_may_use_test_scripts():
    for path in agent_sources():
        if path.name != "llm.py":
            assert "oracle" not in path.read_text(encoding="utf-8").lower(), path.name
