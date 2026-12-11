"""Block commits that would publish a secret.

Usage:
    python scripts/check_secrets.py --staged   # what is about to be committed (pre-commit)
    python scripts/check_secrets.py --all      # every tracked file (pre-push / CI)

Exit code 1 lists each finding as ``path:line  kind``; the secret value itself is never printed.
"""

import re
import subprocess
import sys
from dataclasses import dataclass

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


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout  # noqa: S603, S607


def _staged_files() -> list[tuple[str, bytes]]:
    names = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split(b"\0")
    return [(n.decode(), _git("show", f":{n.decode()}")) for n in names if n]


def _tracked_files() -> list[tuple[str, bytes]]:
    names = _git("ls-files", "-z").split(b"\0")
    return [(n.decode(), _git("show", f":{n.decode()}")) for n in names if n]


def scan(files: list[tuple[str, bytes]]) -> list[Finding]:
    findings: list[Finding] = []
    for path, blob in files:
        findings += scan_path_policy(path)
        if b"\0" in blob[:8000]:  # binary
            continue
        findings += scan_text(path, blob.decode("utf-8", errors="replace"))
    return findings


def main(argv: list[str]) -> int:
    if argv == ["--staged"]:
        files = _staged_files()
    elif argv == ["--all"]:
        files = _tracked_files()
    else:
        print(__doc__, file=sys.stderr)
        return 2
    findings = scan(files)
    if not findings:
        return 0
    print("Secret scan blocked this change:")
    for finding in findings:
        print(f"  {finding}")
    print("Move the value into .env (git-ignored) and read it from settings instead.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
