"""Exception classes in src/ end in Error or Exception (PEP 8 / Starlette style)."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
SUFFIXES = ("Error", "Exception")


def misnamed_exceptions(source: str) -> list[str]:
    """Names of classes that inherit a *Error/*Exception base but do not end in one."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = [b.id for b in node.bases if isinstance(b, ast.Name)]
        if any(b.endswith(SUFFIXES) for b in bases) and not node.name.endswith(SUFFIXES):
            found.append(node.name)
    return found


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("class ApiProblem(Exception): ...", ["ApiProblem"]),
        ("class Oops(UpstreamError): ...", ["Oops"]),
        ("class ApiException(Exception): ...", []),
        ("class UpstreamError(Exception): ...", []),
        ("class Problem(BaseModel): ...", []),
    ],
)
def test_misnamed_exceptions_detects_bad_names(source: str, expected: list[str]) -> None:
    assert misnamed_exceptions(source) == expected


def test_src_exceptions_follow_naming() -> None:
    bad = {
        str(path.relative_to(SRC)): names
        for path in SRC.rglob("*.py")
        if (names := misnamed_exceptions(path.read_text()))
    }
    assert bad == {}
