"""Locate bundled runtime data from a Git checkout or an installed PyPI wheel.

When Room by Room runs from a repository checkout (or editable install), runtime
data files live in top-level repository directories:

- ``skills/blender-interiors/scripts/room_assets/catalogue.json``
- ``examples/parametric-demo/``
- ``templates/``
- ``docs/brand/room-by-room.svg``

When installed from a PyPI wheel (for example via ``uvx room-by-room`` or
``pip install room-by-room``), setuptools maps the same source files into
``room_by_room/_bundled/`` without duplicating files in Git. Each helper checks
the repository checkout location first and falls back to the bundled wheel copy.
"""

from __future__ import annotations

from pathlib import Path

_PACKAGE_DIR: Path = Path(__file__).resolve().parent
_REPO_ROOT: Path = _PACKAGE_DIR.parent
_BUNDLED_DIR: Path = _PACKAGE_DIR / "_bundled"


def is_repo_checkout() -> bool:
    """Return True when running from a source repository checkout."""
    catalogue = (
        _REPO_ROOT
        / "skills"
        / "blender-interiors"
        / "scripts"
        / "room_assets"
        / "catalogue.json"
    )
    templates = _REPO_ROOT / "templates"
    return catalogue.is_file() and (templates / "house").is_dir()


def find_asset_catalogue() -> Path:
    """Locate ``catalogue.json`` for the deterministic Blender room asset library."""
    candidates = (
        _REPO_ROOT
        / "skills"
        / "blender-interiors"
        / "scripts"
        / "room_assets"
        / "catalogue.json",
        _BUNDLED_DIR / "room_assets" / "catalogue.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    searched = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Room by Room asset catalogue.json not found. Searched: {searched}"
    )


def find_room_assets_scripts_dir() -> Path:
    """Locate the parent scripts directory containing the ``room_assets`` package."""
    candidates = (
        _REPO_ROOT / "skills" / "blender-interiors" / "scripts",
        _BUNDLED_DIR,
    )
    for candidate in candidates:
        if (candidate / "room_assets" / "catalogue.json").is_file():
            return candidate.resolve()
    searched = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Room by Room room_assets scripts directory not found. Searched: {searched}"
    )


def find_parametric_examples_dir() -> Path:
    """Locate the curated parametric demo JSON specifications directory."""
    candidates = (
        _REPO_ROOT / "examples" / "parametric-demo",
        _BUNDLED_DIR / "examples",
    )
    for candidate in candidates:
        if candidate.is_dir() and any(candidate.glob("*.json")):
            return candidate.resolve()
    searched = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Room by Room parametric examples directory not found. Searched: {searched}"
    )


def find_templates_dir() -> Path:
    """Locate the house and room starter templates directory."""
    candidates = (
        _REPO_ROOT / "templates",
        _BUNDLED_DIR / "templates",
    )
    for candidate in candidates:
        if (candidate / "room.md").is_file() and (candidate / "house").is_dir():
            return candidate.resolve()
    searched = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Room by Room templates directory not found. Searched: {searched}"
    )


def find_brand_svg() -> Path | None:
    """Locate the Room by Room brand mark SVG if available, else return None."""
    candidates = (
        _REPO_ROOT / "docs" / "brand" / "room-by-room.svg",
        _BUNDLED_DIR / "brand" / "room-by-room.svg",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None
