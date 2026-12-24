"""Black-box acceptance tests for R4 repository setup and safe configuration.

Uses Python standard library only and performs zero network or external API calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{10,}"),
    re.compile(r"ghp_[A-Za-z0-9]{10,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{10,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"AKIA[0-9A-Z]{12,}"),
    re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{16,}"),
)

REQUIRED_FILES: tuple[str, ...] = (
    ".gitignore",
    ".env.example",
    "README.md",
    "requirements.txt",
    "docs/review_log.md",
    ".github/pull_request_template.md",
    ".github/workflows/ci.yml",
    "notebooks/05_web_scrapping.ipynb",
)

REQUIRED_DIRS: tuple[str, ...] = (
    "src",
    "tests/fixtures",
    "data/raw",
    "data/processed",
    "data/gold_standard",
    "docs/specifications",
    "notebooks",
)

PREMATURE_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "src/crawler.py",
    "src/downloader.py",
    "src/classical_scraper.py",
    "src/llm_scraper.py",
    "src/validation.py",
    "src/corpus.py",
    "src/retrieval.py",
    "src/evaluation.py",
    "notebooks/experiments.ipynb",
)

ACTIVE_LLM_PROVIDER_PACKAGES: tuple[str, ...] = (
    "openai",
    "anthropic",
    "google-genai",
    "google-generativeai",
    "ollama",
    "langchain",
    "litellm",
    "groq",
    "cohere",
    "mistralai",
)


def _read_text(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def _assert_no_secrets(text: str, label: str) -> None:
    for pattern in SECRET_PATTERNS:
        assert not pattern.search(text), f"Potential secret pattern {pattern.pattern!r} found in {label}"


@pytest.mark.parametrize("rel_path", REQUIRED_FILES)
def test_required_files_exist(rel_path: str) -> None:
    target = REPO_ROOT / rel_path
    assert target.is_file(), f"Missing required file: {rel_path}"


@pytest.mark.parametrize("rel_dir", REQUIRED_DIRS)
def test_required_directories_exist(rel_dir: str) -> None:
    target = REPO_ROOT / rel_dir
    assert target.is_dir(), f"Missing required directory: {rel_dir}"


@pytest.mark.parametrize("rel_path", PREMATURE_IMPLEMENTATION_FILES)
def test_no_premature_module_implementations(rel_path: str) -> None:
    target = REPO_ROOT / rel_path
    assert not target.exists(), f"Implementation file must not exist prematurely in initial setup: {rel_path}"


def test_notebook_is_valid_nbformat() -> None:
    nb_path = REPO_ROOT / "notebooks" / "05_web_scrapping.ipynb"
    assert nb_path.is_file(), "notebooks/05_web_scrapping.ipynb must exist"
    data = json.loads(nb_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert isinstance(data.get("cells"), list) and len(data["cells"]) > 0
    assert isinstance(data.get("metadata"), dict)
    assert isinstance(data.get("nbformat"), int) and data["nbformat"] >= 4
    assert isinstance(data.get("nbformat_minor"), int)
    for cell in data["cells"]:
        assert isinstance(cell, dict)
        assert cell.get("cell_type") in {"markdown", "code", "raw"}
        assert "source" in cell


def test_gitignore_rules() -> None:
    content = _read_text(".gitignore")
    lines = [line.strip() for line in content.splitlines() if line.strip() and not line.strip().startswith("#")]

    assert ".env" in lines, ".gitignore must ignore .env"
    assert "!.env.example" in lines, ".gitignore must preserve !.env.example"
    assert any(line in {"data/raw/*", "data/raw/"} for line in lines), ".gitignore must ignore data/raw/*"
    assert any(line in {"data/processed/*", "data/processed/"} for line in lines), (
        ".gitignore must ignore data/processed/*"
    )

    preserves_raw_gitkeep = any(
        line in {"!data/raw/.gitkeep", "!data/raw/**/.gitkeep", "!**/.gitkeep", "!.gitkeep"}
        for line in lines
    )
    preserves_processed_gitkeep = any(
        line in {"!data/processed/.gitkeep", "!data/processed/**/.gitkeep", "!**/.gitkeep", "!.gitkeep"}
        for line in lines
    )
    assert preserves_raw_gitkeep, ".gitignore must preserve .gitkeep under data/raw/"
    assert preserves_processed_gitkeep, ".gitignore must preserve .gitkeep under data/processed/"


def test_env_example_neutral_placeholders_and_no_real_env() -> None:
    assert not (REPO_ROOT / ".env").exists(), ".env with real credentials must not be committed"

    content = _read_text(".env.example")
    _assert_no_secrets(content, ".env.example")

    env_map: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env_map[key.strip()] = value.strip()

    for required_key in ("LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL", "LLM_API_KEY"):
        assert required_key in env_map, f".env.example must define {required_key}"
        assert env_map[required_key] == "", f"{required_key} in .env.example must have an empty placeholder value"


def test_requirements_txt_includes_pytest_and_stays_llm_neutral() -> None:
    content = _read_text("requirements.txt")
    _assert_no_secrets(content, "requirements.txt")

    active_packages: list[str] = []
    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        pkg_name = re.split(r"[<>=!~;\[\s]", line, maxsplit=1)[0].strip().lower()
        if pkg_name:
            active_packages.append(pkg_name)

    assert "pytest" in active_packages, "requirements.txt must include pytest as an active dependency"

    for llm_pkg in ACTIVE_LLM_PROVIDER_PACKAGES:
        assert llm_pkg not in active_packages, (
            f"requirements.txt must keep LLM provider package {llm_pkg!r} commented/neutral until M4"
        )


def test_ci_workflow_defines_test_job_offline_without_secrets() -> None:
    content = _read_text(".github/workflows/ci.yml")
    _assert_no_secrets(content, ".github/workflows/ci.yml")

    assert re.search(r"(?m)^jobs:\s*$", content), "ci.yml must define a top-level 'jobs:' block"
    assert re.search(r"(?m)^\s+test:\s*$", content), "ci.yml must define job 'test' under 'jobs:'"
    assert re.search(r"\bpytest\b", content), "ci.yml must run pytest"
    assert not re.search(r"secrets\.[A-Za-z0-9_]*LLM|LLM_API_KEY", content), (
        "ci.yml must run offline without embedding or requiring LLM API secrets"
    )


def test_pr_template_and_review_log_have_expected_sections() -> None:
    pr_template = _read_text(".github/pull_request_template.md")
    _assert_no_secrets(pr_template, ".github/pull_request_template.md")
    assert pr_template.strip(), ".github/pull_request_template.md must not be empty"
    assert re.search(r"(?m)^#{1,3}\s+", pr_template), "PR template must contain markdown section headings"
    assert re.search(r"closes\s*#|issue", pr_template, re.IGNORECASE), "PR template must reference an Issue link"
    assert re.search(r"spec|especificaci", pr_template, re.IGNORECASE), "PR template must reference specification link"
    assert re.search(r"pytest|test|prueba", pr_template, re.IGNORECASE), "PR template must include test evidence section"
    assert re.search(r"\b(ai|ia)\b", pr_template, re.IGNORECASE), "PR template must include AI usage/verification notes"
    assert "- [ ]" in pr_template, "PR template must include a reviewer checklist"

    review_log = _read_text("docs/review_log.md")
    _assert_no_secrets(review_log, "docs/review_log.md")
    assert review_log.strip(), "docs/review_log.md must not be empty"
    assert re.search(r"(?m)^#{1,3}\s+", review_log), "docs/review_log.md must contain markdown headings"
    for module_id in ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8"):
        assert re.search(rf"\b{module_id}\b", review_log), f"docs/review_log.md must include row/entry for {module_id}"
