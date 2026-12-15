"""Before a repository goes public, every file version ever committed must pass the secret scan.

A key that was committed and deleted in a later commit is still readable in the history.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "scripts" / "export_history.sh"
SCAN = ROOT / "scripts" / "check_secrets.py"
GIT_PATH = shutil.which("git")
SH_PATH = shutil.which("sh")

# Built at runtime so this test file itself never contains a key-shaped literal.
FAKE_GOOGLE_KEY = "AIza" + "Sy" + "B" * 33

# Git hooks export GIT_DIR / GIT_INDEX_FILE; inherited, they would aim git at the real repo.
ISOLATED_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(repo: Path, *args: str) -> None:
    if GIT_PATH is None:
        pytest.skip("git is required")
    subprocess.run([GIT_PATH, *args], cwd=repo, check=True, capture_output=True, env=ISOLATED_ENV)


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A", "-f")
    _git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "app.py").write_text("KEY = settings.google_maps_api_key\n")
    _commit_all(repo, "start")
    return repo


def _scan_history(repo: Path, snapshot: Path) -> subprocess.CompletedProcess[str]:
    if SH_PATH is None:
        pytest.skip("sh is required")
    snapshot.mkdir()
    subprocess.run([SH_PATH, str(EXPORT), str(snapshot)], cwd=repo, check=True, env=ISOLATED_ENV)
    return subprocess.run(
        [sys.executable, str(SCAN), str(snapshot)], capture_output=True, text=True
    )


def test_clean_history_passes(repo: Path, tmp_path: Path) -> None:
    result = _scan_history(repo, tmp_path / "snapshot")

    assert result.returncode == 0, result.stdout


def test_key_deleted_in_a_later_commit_is_still_found(repo: Path, tmp_path: Path) -> None:
    (repo / "settings.py").write_text(f'GOOGLE = "{FAKE_GOOGLE_KEY}"\n')
    _commit_all(repo, "oops")
    (repo / "settings.py").write_text("GOOGLE = settings.google_maps_api_key\n")
    _commit_all(repo, "move key to .env")

    result = _scan_history(repo, tmp_path / "snapshot")

    assert result.returncode == 1
    assert "settings.py:1" in result.stdout
    assert FAKE_GOOGLE_KEY not in result.stdout


def test_env_file_removed_from_git_is_still_found(repo: Path, tmp_path: Path) -> None:
    (repo / ".env").write_text("JWT_SECRET=whatever\n")
    _commit_all(repo, "oops")
    _git(repo, "rm", "-q", "--cached", ".env")
    _git(repo, "commit", "-q", "-m", "untrack .env")

    result = _scan_history(repo, tmp_path / "snapshot")

    assert result.returncode == 1
    assert ".env" in result.stdout


def test_key_only_on_another_branch_is_found(repo: Path, tmp_path: Path) -> None:
    _git(repo, "switch", "-q", "-c", "side")
    (repo / "notes.md").write_text(f"key: {FAKE_GOOGLE_KEY}\n")
    _commit_all(repo, "side note")
    _git(repo, "switch", "-q", "-")

    result = _scan_history(repo, tmp_path / "snapshot")

    assert result.returncode == 1
    assert "notes.md:1" in result.stdout


def test_export_outside_a_repository_fails_instead_of_passing_empty(tmp_path: Path) -> None:
    if SH_PATH is None:
        pytest.skip("sh is required")
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()

    result = subprocess.run(
        [SH_PATH, str(EXPORT), str(snapshot)], cwd=tmp_path, capture_output=True, env=ISOLATED_ENV
    )

    assert result.returncode != 0
