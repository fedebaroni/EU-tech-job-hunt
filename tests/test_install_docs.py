"""Keep the install manifests bounded and the test runner explicit."""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
BOUNDED = re.compile(r"^([A-Za-z0-9_.-]+)>=(\d+(?:\.\d+)*),<(\d+(?:\.\d+)*)$")


def _requirements(filename):
    return [line.strip() for line in (ROOT / filename).read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def _bounded(lines):
    found = {}
    for line in lines:
        match = BOUNDED.fullmatch(line)
        assert match is not None, f"Unbounded or invalid requirement: {line}"
        name, lower, upper = match.groups()
        assert tuple(map(int, lower.split("."))) < tuple(map(int, upper.split("."))), line
        found[name.lower().replace("_", "-")] = (lower, upper)
    return found


def test_runtime_dependencies_are_bounded():
    assert set(_bounded(_requirements("requirements.txt"))) == {
        "pyyaml", "requests", "python-jobspy", "playwright", "pymupdf"
    }


def test_dev_dependencies_include_runtime_and_bounded_pytest():
    lines = _requirements("requirements-dev.txt")
    assert lines.count("-r requirements.txt") == 1
    assert set(_bounded([line for line in lines if not line.startswith("-r ")])) == {"pytest"}
