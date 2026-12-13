"""verify.sh must refuse any file under .omp/ that Git tracks or has staged."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_omp_untracked.sh"
GIT_PATH = shutil.which("git")
SH_PATH = shutil.which("sh")

# Git hooks export GIT_DIR / GIT_INDEX_FILE; inherited, they would aim `git add` at the real repo.
ISOLATED_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(repo: Path, *args: str) -> None:
    if GIT_PATH is None:
        pytest.skip("git is required")
    subprocess.run([GIT_PATH, *args], cwd=repo, check=True, capture_output=True, env=ISOLATED_ENV)


def _check(repo: Path) -> subprocess.CompletedProcess[str]:
    if SH_PATH is None:
        pytest.skip("sh is required")
    return subprocess.run(
        [SH_PATH, str(SCRIPT)],
        cwd=repo,
        capture_output=True,
        text=True,
        env=ISOLATED_ENV,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text(".omp/\n")
    (tmp_path / "app.py").write_text("x = 1\n")
    _git(tmp_path, "add", ".gitignore", "app.py")
    return tmp_path


def test_repo_without_omp_files_passes(repo: Path) -> None:
    (repo / ".omp").mkdir()
    (repo / ".omp" / "note.md").write_text("local only\n")  # ignored, never added

    result = _check(repo)

    assert result.returncode == 0, result.stdout + result.stderr


def test_force_added_omp_file_is_blocked(repo: Path) -> None:
    (repo / ".omp" / "lessons").mkdir(parents=True)
    (repo / ".omp" / "lessons" / "old.md").write_text("old lesson\n")
    _git(repo, "add", "-f", ".omp/lessons/old.md")

    result = _check(repo)

    assert result.returncode == 1
    assert ".omp/lessons/old.md" in result.stdout + result.stderr
