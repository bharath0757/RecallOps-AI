"""Ensure Vercel's Python runtime and the container install the same packages."""

from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.9/3.10 local compatibility environment
    import tomli as tomllib


def test_vercel_runtime_dependencies_match_requirements():
    root = Path(__file__).resolve().parents[2]
    requirements = [
        line.strip()
        for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    with (root / "pyproject.toml").open("rb") as manifest:
        project = tomllib.load(manifest)["project"]
    assert sorted(project["dependencies"]) == sorted(requirements)
    assert any(dependency.startswith("fastapi==") for dependency in project["dependencies"])
