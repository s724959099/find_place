"""The pre-commit secret scan must block real-looking keys and any .env file."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_secrets.py"
GIT_PATH = shutil.which("git")


def git_exe() -> str:
    """The absolute git path, so the hook tests run the git we expect."""
    if GIT_PATH is None:
        pytest.skip("git is required")
    return GIT_PATH


# Built at runtime so this test file itself never contains a key-shaped literal.
FAKE_GOOGLE_KEY = "AIza" + "Sy" + "A" * 33
FAKE_OPENROUTER_KEY = "sk-or-v1-" + "0123456789abcdef" * 4


# Git hooks export GIT_DIR / GIT_INDEX_FILE. Inherited by these subprocesses, they would make
# the throwaway repo's `git add` write into the real repository's index instead.
ISOLATED_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(repo: Path, *args: str) -> None:
    subprocess.run([git_exe(), *args], cwd=repo, check=True, capture_output=True, env=ISOLATED_ENV)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    return tmp_path


def _scan(snapshot: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(snapshot)],
        capture_output=True,
        text=True,
    )


def test_clean_file_passes(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("API_KEY = settings.google_maps_api_key\n")

    result = _scan(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr


def test_google_key_in_python_is_blocked(tmp_path: Path) -> None:
    (tmp_path / "config.py").write_text(f'KEY = "{FAKE_GOOGLE_KEY}"\n')

    result = _scan(tmp_path)

    assert result.returncode == 1
    assert "config.py:1" in result.stdout
    assert "Google API key" in result.stdout
    # The report must not echo the secret back into logs.
    assert FAKE_GOOGLE_KEY not in result.stdout


def test_openrouter_key_in_nested_markdown_is_blocked(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text(
        f"# setup\n\nexport OPENROUTER_API_KEY={FAKE_OPENROUTER_KEY}\n"
    )

    result = _scan(tmp_path)

    assert result.returncode == 1
    assert "docs/notes.md:3" in result.stdout
    assert "OpenRouter API key" in result.stdout


def test_env_file_is_blocked(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("JWT_SECRET=whatever\n")

    result = _scan(tmp_path)

    assert result.returncode == 1
    assert ".env" in result.stdout


def test_env_example_with_empty_values_passes(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("OPENROUTER_API_KEY=\nGOOGLE_MAPS_API_KEY=\n")

    result = _scan(tmp_path)

    assert result.returncode == 0, result.stdout


def test_missing_snapshot_dir_is_a_usage_error(tmp_path: Path) -> None:
    assert _scan(tmp_path / "nope").returncode == 2


def _install_hook(repo: Path) -> None:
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


def _commit(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [git_exe(), "commit", "-m", "change"],
        cwd=repo,
        capture_output=True,
        text=True,
        env=ISOLATED_ENV,
    )


def _has_commits(repo: Path) -> bool:
    log = subprocess.run([git_exe(), "log"], cwd=repo, capture_output=True, env=ISOLATED_ENV)
    return log.returncode == 0


def test_installed_pre_commit_hook_blocks_a_real_commit(repo: Path) -> None:
    _install_hook(repo)
    (repo / "settings.py").write_text(f'GOOGLE = "{FAKE_GOOGLE_KEY}"\n')
    _git(repo, "add", "settings.py")

    result = _commit(repo)

    assert result.returncode != 0
    assert "settings.py:1" in result.stdout + result.stderr
    assert not _has_commits(repo)


def test_hook_scans_the_staged_content_not_the_working_tree(repo: Path) -> None:
    _install_hook(repo)
    (repo / "settings.py").write_text(f'GOOGLE = "{FAKE_GOOGLE_KEY}"\n')
    _git(repo, "add", "settings.py")
    (repo / "settings.py").write_text("GOOGLE = settings.google_maps_api_key\n")  # not staged

    result = _commit(repo)

    assert result.returncode != 0
    assert "settings.py:1" in result.stdout + result.stderr
    assert not _has_commits(repo)


def test_hook_blocks_a_force_added_env_file(repo: Path) -> None:
    _install_hook(repo)
    (repo / ".env").write_text("JWT_SECRET=whatever\n")
    _git(repo, "add", "-f", ".env")

    result = _commit(repo)

    assert result.returncode != 0
    assert ".env" in result.stdout + result.stderr
    assert not _has_commits(repo)


def test_symlink_is_scanned_as_its_target_path_not_followed(tmp_path: Path) -> None:
    # Git stores a symlink as its target path; following it would scan files outside the commit.
    outside = tmp_path / "outside.py"
    outside.write_text(f'KEY = "{FAKE_GOOGLE_KEY}"\n')
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "link.py").symlink_to("../outside.py")

    result = _scan(snapshot)

    assert result.returncode == 0, result.stdout
