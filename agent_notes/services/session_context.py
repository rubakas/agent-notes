"""Generate the session context file injected by the SessionStart hook."""
from __future__ import annotations
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from .fs import leaves_root
from .ui import printable


def _template_path() -> Path:
    return Path(__file__).parent.parent / "data" / "hooks" / "session-context.md.tpl"


def _render_skills_catalog(skills: list[Any]) -> str:
    if not skills:
        return ""
    sorted_skills = sorted(skills, key=lambda s: s.name)
    lines = ["**Skills** (invoke with /skill-name):"]
    for skill in sorted_skills:
        lines.append(f"- /{skill.name} — {skill.description}")
    return "\n".join(lines)


def render_context(agents: list[str], version: str, skills: list[Any] | None = None) -> str:
    tpl = _template_path().read_text()
    if agents:
        agents_list = "\n".join(f"- {name}" for name in sorted(agents))
    else:
        agents_list = "- (see ~/.claude/agents/ for installed agents)"
    skills_catalog = _render_skills_catalog(skills) if skills else ""
    return (tpl
            .replace("{{version}}", version)
            .replace("{{agents_list}}", agents_list)
            .replace("{{skills_catalog}}", skills_catalog))


def write_context(dest: Path, agents: list[str], version: str, skills: list[Any] | None = None,
                  root: Path | None = None) -> None:
    """Write the context file. With *root* (local scope) a symlinked *dest* is never written
    through and its folder must resolve inside that project. A global link (dotfiles) is followed."""
    if root is None:
        dest = Path(os.path.realpath(dest))
    elif dest.is_symlink():
        print(f"  SKIP     {printable(dest)} (is a symlink)", file=sys.stderr)
        return
    elif leaves_root(dest.parent, root):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = render_context(agents, version, skills)
    if dest.is_file() and dest.read_text() == text:
        return  # a reinstall rewrites nothing it need not
    tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}")
    try:
        with os.fdopen(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666), "w") as f:
            f.write(text)
        if dest.exists():
            shutil.copymode(dest, tmp)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
