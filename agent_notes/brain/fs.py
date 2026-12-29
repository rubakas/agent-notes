"""Atomic note file operations and brain folder layout."""

from __future__ import annotations
import errno
import os
import secrets
import sys
from pathlib import Path
from typing import Iterator

from . import note as notemod

_NO_HARD_LINKS = frozenset(
    getattr(errno, name) for name in ("EPERM", "ENOTSUP", "EOPNOTSUPP", "ENOSYS", "EXDEV", "EMLINK")
    if hasattr(errno, name)
)
GLOBAL_DIR = "_global"
REVIEW_DIR = "Review"


def held_for_review(note: notemod.Note, foreign: bool = False) -> bool:
    """External text, a global note nobody vouched for as the user's, and a note addressed to
    another project than the caller's (`foreign`) wait in Review/."""
    return foreign or note.source == "external" or (note.scope == "global" and note.source != "user")


def note_folder(brain: Path, note: notemod.Note, foreign: bool = False) -> Path:
    if held_for_review(note, foreign):
        folder = brain / REVIEW_DIR
    elif note.scope == "global":
        folder = brain / GLOBAL_DIR
    else:
        folder = brain / note.project
    if not folder.resolve().is_relative_to(brain.resolve()):
        raise ValueError(f"refusing to write outside the brain: {folder}")
    return folder


def _private_dirs(folder: Path) -> None:
    """Create *folder* and its missing parents as 0700 whatever the umask; existing ones are
    left as they are."""
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for path in reversed(missing):
        path.mkdir(mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)


def init_brain(brain: Path) -> None:
    for folder in (brain, brain / GLOBAL_DIR, brain / REVIEW_DIR):
        _private_dirs(folder)
    try:
        os.chmod(brain, 0o700)   # an older brain: closing the root closes everything under it
    except OSError as exc:
        print(f"warning: cannot make the brain folder private: {exc}", file=sys.stderr)


def note_files(brain: Path) -> Iterator[Path]:
    """Yield every Markdown file that reindex considers, skipping Review and hidden folders."""
    if not brain.is_dir():
        return
    for root, dirs, files in os.walk(brain):
        here = Path(root)
        dirs[:] = sorted(
            d for d in dirs
            if not d.startswith(".") and not (here == brain and d == REVIEW_DIR)
        )
        for name in sorted(files):
            if name.endswith(".md") and not name.startswith("."):
                yield here / name


def _write_temp(folder: Path, text: str) -> Path:
    temp = folder / f".tmp-{secrets.token_hex(6)}"
    with os.fdopen(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as fh:
        os.chmod(temp, 0o600)
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    return temp


def _publish(temp: Path, final: Path) -> None:
    """Move temp to final without replacing an existing file."""
    try:
        os.link(temp, final)
    except FileExistsError:
        raise
    except OSError as exc:
        if exc.errno not in _NO_HARD_LINKS:
            raise
        print("warning: hard links unavailable; using an existence check", file=sys.stderr)
        if final.exists():
            raise FileExistsError(str(final))
        os.replace(temp, final)
        return
    temp.unlink(missing_ok=True)


def create_note(brain: Path, note: notemod.Note, foreign: bool = False) -> Path:
    """Write a new note file. Retry once with a fresh id suffix on a name clash."""
    folder = note_folder(brain, note, foreign)
    _private_dirs(folder)
    for attempt in range(2):
        temp = _write_temp(folder, notemod.render(note))
        final = folder / notemod.filename(note)
        try:
            _publish(temp, final)
            return final
        except FileExistsError:
            temp.unlink(missing_ok=True)
            if attempt:
                raise
            note.id = notemod.new_id(note.created)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    raise AssertionError("unreachable")


def rewrite_note(brain: Path, note: notemod.Note) -> Path:
    """Replace a note file in place (used for session notes)."""
    folder = note_folder(brain, note)
    _private_dirs(folder)
    final = folder / notemod.filename(note)
    temp = _write_temp(folder, notemod.render(note))
    try:
        os.replace(temp, final)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return final
