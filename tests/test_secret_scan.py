"""The pre-commit secret scan must block real-looking keys and any .env file."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_secrets.py"

# Built at runtime so this test file itself never contains a key-shaped literal.
FAKE_GOOGLE_KEY = "AIza" + "Sy" + "A" * 33
FAKE_OPENROUTER_KEY = "sk-or-v1-" + "0123456789abcdef" * 4


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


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
