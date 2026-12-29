"""Project identity: a stable slug from the enclosing git repository."""

from __future__ import annotations
import hashlib
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

MAX_SLUG = 80
GIT_TIMEOUT = 2

_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://")
_USERINFO_RE = re.compile(r"^[^@/]*@")
# The scp form's userinfo; "git@" is the conventional ssh account, not something to hide.
_SCP_USERINFO_RE = re.compile(r"^(?!git@)[^/]*@")
_TRANSPORT_RE = re.compile(r"^[A-Za-z0-9+.-]+::")
_UNSAFE_RE = re.compile(r"[^a-z0-9.-]")
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9.-]{0,79}")
_RESERVED = frozenset({"review", "_global"})


def valid_slug(slug: str) -> bool:
    """A slug is one safe folder name: never a path, never `.` or `..`, never a layout folder."""
    return bool(_SLUG_RE.fullmatch(slug)) and slug not in _RESERVED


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
    """Path separators become `--`; a remote the mapping would blur gets a hash so it stays distinct."""
    url = _SCHEME_RE.sub("", url.strip().lower())
    url = _USERINFO_RE.sub("", url)
    url = re.sub(r"\.git/?$", "", url)
    name = url.replace("/", "--").replace(":", "--")
    lossy = "--" in url or bool(_UNSAFE_RE.search(name))
    name = _UNSAFE_RE.sub("-", name).strip("-.")
    return f"{name}-{_hash8(url)}" if name and lossy else name


def _hash8(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:8]


def _fit(name: str, suffix_source: str) -> str:
    if len(name) <= MAX_SLUG:
        return name
    return f"{name[:MAX_SLUG - 9].rstrip('-.')}-{_hash8(suffix_source)}"


def _shown_remote(url: str) -> str:
    """*url* without userinfo, query or fragment."""
    helper = _TRANSPORT_RE.match(url)
    if helper:   # <transport>::<address>
        return helper.group(0) + _shown_remote(url[helper.end():])
    if "://" not in url:   # the scp form, or a path
        return _SCP_USERINFO_RE.sub("", url.partition("?")[0])
    try:
        parts = urlsplit(url)
        # An unencoded "/", "?" or "#" in a password ends the netloc early: cut at the last "@".
        if ":" in parts.netloc and "@" not in parts.netloc and "@" in url.split(parts.netloc, 1)[1]:
            parts = urlsplit(f"{parts.scheme}://{url.rpartition('@')[2]}")
    except ValueError:
        return "(unreadable URL)"
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", ""))


def remote_of(cwd: Path | str) -> str:
    """The `remote.origin.url` the project slug is derived from, made safe to print, or empty."""
    url = _git(repo_root(Path(cwd).resolve()), "config", "--get", "remote.origin.url")
    return _shown_remote(url)


def project_slug(cwd: Path | str) -> str:
    root = repo_root(Path(cwd).resolve())
    remote = normalise_remote(_git(root, "config", "--get", "remote.origin.url"))
    if remote and valid_slug(_fit(remote, remote)):
        return _fit(remote, remote)
    base = _UNSAFE_RE.sub("-", root.name.lower()).strip("-.") or "project"
    return _fit(f"{base}-{_hash8(str(root))}", str(root))
