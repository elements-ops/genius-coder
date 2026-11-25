"""Bundled and user-editable skills. A skill is Markdown plus optional template files."""

from __future__ import annotations

import shutil
from pathlib import Path

from genius_coder.paths import home

BUNDLED = Path(__file__).resolve().parent / "skillpacks"


def user_skills_dir() -> Path:
    path = home() / "skills"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_skills() -> list[dict]:
    found: dict[str, dict] = {}
    for root, source in ((BUNDLED, "bundled"), (user_skills_dir(), "user")):
        if not root.is_dir():
            continue
        for skill in sorted(path for path in root.iterdir() if path.is_dir()):
            readme = skill / "SKILL.md"
            if not readme.is_file():
                continue
            found[skill.name] = {
                "name": skill.name,
                "source": source,
                "summary": _summary(readme.read_text(encoding="utf-8")),
                "path": str(readme),
                "has_template": (skill / "files").is_dir(),
            }
    return list(found.values())


def read_skill(name: str) -> str:
    path = _skill_dir(name) / "SKILL.md"
    if not path.is_file():
        raise FileNotFoundError(name)
    return path.read_text(encoding="utf-8")


def write_skill(name: str, markdown: str) -> Path:
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("技能名只能是一个目录名。")
    path = user_skills_dir() / name
    path.mkdir(parents=True, exist_ok=True)
    target = path / "SKILL.md"
    target.write_text(markdown, encoding="utf-8")
    bundled = BUNDLED / name / "files"
    if bundled.is_dir() and not (path / "files").exists():
        shutil.copytree(bundled, path / "files")
    return target


def apply_template(name: str, destination: Path) -> list[str]:
    skill = _skill_dir(name)
    files = skill / "files"
    if not files.is_dir():
        raise FileNotFoundError(f"{name} 没有模板文件。")
    destination.mkdir(parents=True, exist_ok=True)
    written = []
    for path in files.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(files)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        written.append(str(relative).replace("\\", "/"))
    return sorted(written)


def _skill_dir(name: str) -> Path:
    user = user_skills_dir() / name
    if (user / "SKILL.md").is_file():
        return user
    bundled = BUNDLED / name
    if (bundled / "SKILL.md").is_file():
        return bundled
    raise FileNotFoundError(name)


def _summary(markdown: str) -> str:
    for line in markdown.splitlines():
        text = line.strip("# ").strip()
        if text:
            return text[:80]
    return ""
