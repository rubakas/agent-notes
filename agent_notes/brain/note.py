"""Brain note model: schema, rendering, parsing, filenames and duplicate hash."""

from __future__ import annotations
import hashlib
import json
import re
import secrets
from dataclasses import dataclass

from ..services._memory_utils import now_iso, slugify
from .project import valid_slug

SCOPES = ("project", "global", "private")
SOURCES = ("user", "agent", "external")
TYPES = ("pattern", "decision", "mistake", "context", "feedback", "session")
REQUIRED_KEYS = ("id", "created", "project", "scope", "source", "type", "title")
MAX_BODY_CHARS = 20_000
MAX_TITLE_CHARS = 200

_SESSION_ID_RE = re.compile(r"[A-Za-z0-9-]+")
_LINE_BREAKS_RE = re.compile("[\n\r\u0085\u2028\u2029]+")


def one_line(text: str) -> str:
    """Collapse every line-break character to a space, so a title cannot add frontmatter lines."""
    return _LINE_BREAKS_RE.sub(" ", text).strip()


class NoteError(ValueError):
    """A note that violates the schema."""


@dataclass
class Note:
    id: str
    created: str
    project: str
    scope: str
    source: str
    type: str
    title: str
    body: str = ""
    session: str = ""
    updated: str = ""
    redactions: int = 0

    def __post_init__(self) -> None:
        self.title = one_line(self.title)


def utc_now() -> str:
    return now_iso()


def compact_time(iso: str) -> str:
    return iso.replace("-", "").replace(":", "")


def new_id(created: str) -> str:
    return f"{compact_time(created)}-{secrets.token_hex(3)}"


def safe_session_id(session_id: str) -> str:
    return "".join(_SESSION_ID_RE.findall(session_id or ""))


def validate(note: Note) -> None:
    """Raise NoteError when a required key is empty or a value is not allowed."""
    for key in REQUIRED_KEYS:
        if not str(getattr(note, key) or "").strip():
            raise NoteError(f"missing required key: {key}")
    if not valid_slug(note.project):
        raise NoteError(f"invalid project: {note.project!r}")
    if note.scope not in SCOPES:
        raise NoteError(f"invalid scope: {note.scope}")
    if note.source not in SOURCES:
        raise NoteError(f"invalid source: {note.source}")
    if note.type not in TYPES:
        raise NoteError(f"invalid type: {note.type}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", note.created):
        raise NoteError(f"created is not UTC ISO 8601 with Z suffix: {note.created}")
    if note.type == "session" and not note.session:
        raise NoteError("missing required key: session")


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def render(note: Note) -> str:
    validate(note)
    lines = [
        "---",
        f"id: {_quote(note.id)}",
        f"created: {_quote(note.created)}",
        f"project: {_quote(note.project)}",
        f"scope: {note.scope}",
        f"source: {note.source}",
        f"type: {note.type}",
        f"title: {_quote(note.title)}",
    ]
    if note.session:
        lines.append(f"session: {_quote(note.session)}")
    if note.updated:
        lines.append(f"updated: {_quote(note.updated)}")
    if note.redactions:
        lines.append(f"redactions: {note.redactions}")
    lines += ["---", "", note.body.rstrip("\n"), ""]
    return "\n".join(lines)


def _unquote(value: str) -> str:
    value = value.strip()
    if value.startswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return value.strip('"')
    return value


def parse(text: str) -> Note:
    """Parse a note file. Raise NoteError when it is not a valid brain note."""
    if not text.startswith("---"):
        raise NoteError("no frontmatter")
    end = text.find("\n---", 3)
    if end == -1:
        raise NoteError("no frontmatter")
    fields: dict[str, str] = {}
    for line in text[3:end].split("\n"):
        key, sep, value = line.partition(":")
        if sep and key.strip():
            fields[key.strip()] = _unquote(value)
    body = text[end + 4:].lstrip("\n").rstrip("\n")
    try:
        redactions = int(fields.get("redactions", "0") or 0)
    except ValueError:
        redactions = 0
    note = Note(
        id=fields.get("id", ""), created=fields.get("created", ""),
        project=fields.get("project", ""), scope=fields.get("scope", ""),
        source=fields.get("source", ""), type=fields.get("type", ""),
        title=fields.get("title", ""), body=body,
        session=fields.get("session", ""), updated=fields.get("updated", ""),
        redactions=redactions,
    )
    validate(note)
    return note


def filename(note: Note) -> str:
    if note.type == "session":
        return f"session-{safe_session_id(note.session)}.md"
    suffix = note.id.rsplit("-", 1)[-1]
    slug = slugify(note.title) or "note"
    return f"{compact_time(note.created)}_{suffix}_{slug}.md"


def body_hash(body: str, project: str, note_type: str) -> str:
    normal = " ".join(body.split()).lower()
    return hashlib.sha256(f"{project}\0{note_type}\0{normal}".encode()).hexdigest()
