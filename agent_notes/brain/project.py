"""Project identity: a stable slug from the enclosing git repository."""

from __future__ import annotations
import hashlib
import re
import subprocess
from pathlib import Path

MAX_SLUG = 80
GIT_TIMEOUT = 2

_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://")
_USERINFO_RE = re.compile(r"^[^@/]*@")
_UNSAFE_RE = re.compile(r"[^a-z0-9.-]")


def _git(cwd: Path, *args: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True, text=True, timeout=GIT_TIMEOUT, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def repo_root(cwd: Path) -> Path:
    top = _git(cwd, "rev-parse", "--show-toplevel")
    return Path(top) if top else cwd


def normalise_remote(url: str) -> str:
    url = _SCHEME_RE.sub("", url.strip().lower())
    url = _USERINFO_RE.sub("", url)
    url = re.sub(r"\.git/?$", "", url)
    return _UNSAFE_RE.sub("-", url).strip("-")


def _hash8(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:8]


def _fit(name: str, suffix_source: str) -> str:
    if len(name) <= MAX_SLUG:
        return name
    return f"{name[:MAX_SLUG - 9].rstrip('-.')}-{_hash8(suffix_source)}"


def project_slug(cwd: Path | str) -> str:
    root = repo_root(Path(cwd).resolve())
    remote = normalise_remote(_git(root, "config", "--get", "remote.origin.url"))
    if remote:
        return _fit(remote, remote)
    base = _UNSAFE_RE.sub("-", root.name.lower()).strip("-") or "project"
    return _fit(f"{base}-{_hash8(str(root))}", str(root))
