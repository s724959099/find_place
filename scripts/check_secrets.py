"""Block commits that would publish a secret.

Usage:
    python scripts/check_secrets.py SNAPSHOT_DIR

SNAPSHOT_DIR holds a copy of the files to check: `scripts/verify.sh` exports the staged files
(pre-commit), every tracked file and every committed version (pre-push) there, so this script
never runs git itself.

Exit code 1 lists each finding as ``path:line  kind``; the secret value itself is never printed.
"""

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("OpenRouter API key", re.compile(r"sk-or-v1-[0-9a-f]{32,}")),
    ("OpenAI-style API key", re.compile(r"sk-(?!or-)(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")),
)

# Any dotenv file except the committed template is local-only by policy.
ENV_FILE = re.compile(r"(^|/)\.env(\.[^/]*)?$")
ENV_TEMPLATE = re.compile(r"(^|/)\.env\.example$")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    kind: str

    def __str__(self) -> str:
        where = f"{self.path}:{self.line}" if self.line else self.path
        return f"{where}  {self.kind}"


def scan_text(path: str, text: str) -> list[Finding]:
    findings = []
    for number, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in PATTERNS:
            if pattern.search(line):
                findings.append(Finding(path, number, kind))
    return findings


def scan_path_policy(path: str) -> list[Finding]:
    if ENV_FILE.search(path) and not ENV_TEMPLATE.search(path):
        return [Finding(path, 0, "dotenv file must stay local (only .env.example is committed)")]
    return []


def snapshot_files(root: Path) -> list[tuple[str, bytes]]:
    """Every file under root; a symlink is read as its target path, the way git stores it."""
    files = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            content = os.readlink(path).encode()
        elif path.is_file():
            content = path.read_bytes()
        else:
            continue
        files.append((path.relative_to(root).as_posix(), content))
    return files


def scan(files: list[tuple[str, bytes]]) -> list[Finding]:
    findings: list[Finding] = []
    for path, blob in files:
        findings += scan_path_policy(path)
        if b"\0" in blob[:8000]:  # binary
            continue
        findings += scan_text(path, blob.decode("utf-8", errors="replace"))
    return findings


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not Path(argv[0]).is_dir():
        print(__doc__, file=sys.stderr)
        return 2
    findings = scan(snapshot_files(Path(argv[0])))
    if not findings:
        return 0
    print("Secret scan blocked this change:")
    for finding in findings:
        print(f"  {finding}")
    print("Move the value into .env (git-ignored) and read it from settings instead.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
