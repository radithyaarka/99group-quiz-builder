from __future__ import annotations

import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]


def project_root() -> Path:
    """Directory that holds knowledge/, templates/, and static/.

    Editable installs resolve to the repository automatically. Containers and
    non-editable installs set QUIZBUILDER_ROOT to the directory with the assets.
    """
    override = os.environ.get("QUIZBUILDER_ROOT")
    return Path(override).expanduser().resolve() if override else PACKAGE_ROOT


def knowledge_path() -> Path:
    return project_root() / "knowledge" / "property_kb.json"


def templates_path() -> Path:
    return project_root() / "templates"


def static_path() -> Path:
    return project_root() / "static"


def env_path() -> Path:
    return project_root() / ".env"
