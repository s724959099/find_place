"""The pre-commit secret scan must block real-looking keys and any .env file."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_secrets.py"

# Built at runtime so this test file itself never contains a key-shaped literal.
FAKE_GOOGLE_KEY = "AIza" + "Sy" + "A" * 33
FAKE_OPENROUTER_KEY = "sk-or-v1-" + "0123456789abcdef" * 4


# Git hooks export GIT_DIR / GIT_INDEX_FILE. Inherited by these subprocesses, they would make
# the throwaway repo's `git add` write into the real repository's index instead.
ISOLATED_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=ISOLATED_ENV)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    return tmp_path


def _scan_staged(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--staged"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=ISOLATED_ENV,
    )


def test_clean_staged_file_passes(repo: Path) -> None:
    (repo / "app.py").write_text("API_KEY = settings.google_maps_api_key\n")
    _git(repo, "add", "app.py")

    result = _scan_staged(repo)

    assert result.returncode == 0, result.stdout + result.stderr


def test_google_key_in_python_is_blocked(repo: Path) -> None:
    (repo / "config.py").write_text(f'KEY = "{FAKE_GOOGLE_KEY}"\n')
    _git(repo, "add", "config.py")

    result = _scan_staged(repo)

    assert result.returncode == 1
    assert "config.py:1" in result.stdout
    assert "Google API key" in result.stdout
    # The report must not echo the secret back into logs.
    assert FAKE_GOOGLE_KEY not in result.stdout


def test_openrouter_key_in_markdown_is_blocked(repo: Path) -> None:
    (repo / "notes.md").write_text(f"# setup\n\nexport OPENROUTER_API_KEY={FAKE_OPENROUTER_KEY}\n")
    _git(repo, "add", "notes.md")

    result = _scan_staged(repo)

    assert result.returncode == 1
    assert "notes.md:3" in result.stdout
    assert "OpenRouter API key" in result.stdout


def test_force_added_env_file_is_blocked(repo: Path) -> None:
    (repo / ".env").write_text("JWT_SECRET=whatever\n")
    _git(repo, "add", "-f", ".env")

    result = _scan_staged(repo)

    assert result.returncode == 1
    assert ".env" in result.stdout


def test_env_example_with_empty_values_passes(repo: Path) -> None:
    (repo / ".env.example").write_text("OPENROUTER_API_KEY=\nGOOGLE_MAPS_API_KEY=\n")
    _git(repo, "add", ".env.example")

    result = _scan_staged(repo)

    assert result.returncode == 0, result.stdout


def test_installed_pre_commit_hook_blocks_a_real_commit(repo: Path) -> None:
    root = SCRIPT.parents[1]
    (repo / "scripts").mkdir()
    for script in ("check_secrets.py", "verify.sh"):
        (repo / "scripts" / script).write_text((root / "scripts" / script).read_text())
    (repo / ".githooks").mkdir()
    hook = repo / ".githooks" / "pre-commit"
    hook.write_text((root / ".githooks" / "pre-commit").read_text())
    hook.chmod(0o755)
    _git(repo, "config", "core.hooksPath", ".githooks")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "settings.py").write_text(f'GOOGLE = "{FAKE_GOOGLE_KEY}"\n')
    _git(repo, "add", "settings.py")

    result = subprocess.run(
        ["git", "commit", "-m", "add settings"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=ISOLATED_ENV,
    )

    assert result.returncode != 0
    assert "settings.py:1" in result.stdout + result.stderr
    log = subprocess.run(["git", "log"], cwd=repo, capture_output=True, env=ISOLATED_ENV)
    assert log.returncode != 0  # no commit was created
