"""Deterministic session digest from a Claude Code transcript. No model, no network."""

from __future__ import annotations
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import fs, index, note as notemod
from .project import project_slug
from .redact import redact

TAIL_BYTES = 8 * 1024 * 1024
MAX_PROMPTS, PROMPT_CHARS = 20, 300
MAX_OUTCOMES, OUTCOME_CHARS = 20, 400
MAX_FILES = 50
MAX_COMMANDS, COMMAND_CHARS = 30, 120
BODY_CAP = 6000
SECTION_BUDGETS = (1800, 1800, 1100, 1100, 200)
TRUNCATED_NOTE = "Only the end of a long transcript was read; the title is a fallback."
INDEX_NOTE = "session note saved; index busy or unreadable, run: agent-notes brain reindex"
TITLE_CHARS = 120
EDIT_TOOLS = ("Edit", "Write", "MultiEdit")
_INJECTED_PREFIXES = ("<command-", "<local-command", "<system-reminder", "<user-prompt-submit-hook",
                      "<task-notification")


@dataclass
class Parsed:
    prompts: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    redactions: int = 0

    def clean(self, text: str) -> str:
        """Redact the raw text while its lines are intact, then collapse whitespace.
        Callers truncate afterwards so a cut cannot leave half a secret."""
        text, count = redact(text)
        self.redactions += count
        return " ".join(text.split())


def read_tail(path: Path, limit: int = TAIL_BYTES) -> tuple[list[str], bool]:
    """Last `limit` bytes of the file as lines, and whether earlier bytes were left unread."""
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        start = max(0, size - limit)
        fh.seek(start)
        data = fh.read()
    lines = data.decode("utf-8", errors="replace").split("\n")
    if lines and not lines[-1]:
        lines.pop()
    if start and lines:
        lines = lines[1:]
    return lines, start > 0


def _blocks(content) -> list[dict]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def _text_of(blocks: list[dict]) -> str:
    parts = [b["text"] for b in blocks if b.get("type") == "text" and isinstance(b.get("text"), str)]
    return "\n".join(parts)


def _is_prompt(text: str) -> bool:
    text = text.strip()
    return bool(text) and not text.startswith(_INJECTED_PREFIXES)


def _add_unique(items: list[str], value: str, cap: int) -> None:
    if value and value not in items and len(items) < cap:
        items.append(value)


def _record_tool_use(block: dict, parsed: Parsed) -> None:
    name, tool_input = block.get("name"), block.get("input")
    if not isinstance(tool_input, dict):
        return
    if name in EDIT_TOOLS and isinstance(tool_input.get("file_path"), str):
        _add_unique(parsed.files, tool_input["file_path"], MAX_FILES)
    elif name == "Bash" and isinstance(tool_input.get("command"), str):
        command = parsed.clean(tool_input["command"])
        _add_unique(parsed.commands, command[:COMMAND_CHARS], MAX_COMMANDS)


def _flush_outcome(parsed: Parsed, last_text: str) -> None:
    if last_text and len(parsed.outcomes) < MAX_OUTCOMES:
        parsed.outcomes.append(parsed.clean(last_text)[:OUTCOME_CHARS])


def parse_transcript(lines: list[str]) -> Parsed:
    """Collect prompts, per-turn final answers, edited files and commands. Never raises."""
    parsed = Parsed()
    last_text = ""
    in_turn = False
    for line in lines:
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("isSidechain") or obj.get("isMeta") \
                or obj.get("isCompactSummary"):
            continue
        message = obj.get("message")
        if not isinstance(message, dict):
            continue
        blocks = _blocks(message.get("content"))
        role = message.get("role")
        if role == "user" and not obj.get("toolUseResult"):
            text = _text_of(blocks)
            if _is_prompt(text):
                if in_turn:
                    _flush_outcome(parsed, last_text)
                if len(parsed.prompts) < MAX_PROMPTS:
                    parsed.prompts.append(parsed.clean(text)[:PROMPT_CHARS])
                in_turn, last_text = True, ""
        elif role == "assistant":
            for block in blocks:
                if block.get("type") == "tool_use":
                    _record_tool_use(block, parsed)
            text = _text_of(blocks)
            if text.strip():
                last_text = text
    if in_turn:
        _flush_outcome(parsed, last_text)
    return parsed


def _section(heading: str, items: list[str], code: bool = False) -> list[str]:
    fmt = "- `{}`" if code else "- {}"
    return [f"## {heading}", *(fmt.format(i) for i in items), ""] if items else []


def _fit_section(lines: list[str], budget: int) -> list[str]:
    """The heading and as many items as fit in the budget; nothing when not even one item fits."""
    if len(lines) < 2:
        return []
    out: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > budget:
            break
        out.append(line)
        used += len(line) + 1
    return out if len(out) > 1 else []


def render_body(parsed: Parsed, truncated: bool) -> str:
    """Each section gets its own budget, so long prompts cannot erase the files and commands.
    Budget a section does not use passes on to the sections after it."""
    sections = [
        _section("Prompts", parsed.prompts),
        _section("Outcomes", parsed.outcomes),
        _section("Files edited", parsed.files),
        _section("Commands run", parsed.commands, code=True),
        _section("Notes", [TRUNCATED_NOTE]) if truncated else [],
    ]
    out: list[str] = []
    carried = 0
    for lines, budget in zip(sections, SECTION_BUDGETS):
        kept = _fit_section(lines, budget + carried)
        carried = budget + carried - sum(len(line) + 1 for line in kept)
        out.extend(kept)
    return "\n".join(out).rstrip()


def _existing(brain: Path, note: notemod.Note) -> notemod.Note | None:
    path = fs.note_folder(brain, note) / notemod.filename(note)
    try:
        return notemod.parse(path.read_text(encoding="utf-8"))
    except (OSError, notemod.NoteError):
        return None


def _title(parsed: Parsed, truncated: bool, session_id: str) -> str:
    if parsed.prompts and not truncated:
        return parsed.prompts[0][:TITLE_CHARS]
    return f"Session {session_id[:8]}"


def build_note(parsed: Parsed, truncated: bool, session_id: str, project: str) -> notemod.Note:
    title, title_hits = redact(_title(parsed, truncated, session_id))
    body, body_hits = redact(render_body(parsed, truncated))
    created = notemod.utc_now()
    return notemod.Note(
        id=notemod.new_id(created), created=created, project=project, scope="project",
        source="agent", type="session", title=title, body=body, session=session_id,
        redactions=parsed.redactions + title_hits + body_hits,
    )


def write_digest(brain: Path, session_id: str, transcript: Path, cwd: Path) -> Path | None:
    """Write or replace the session note for this session id. None when there is nothing to write."""
    session_id = notemod.safe_session_id(session_id)
    if not session_id or not transcript.is_file():
        return None
    lines, truncated = read_tail(transcript)
    parsed = parse_transcript(lines)
    if not parsed.prompts:
        return None
    note = build_note(parsed, truncated, session_id, project_slug(cwd))
    previous = _existing(brain, note)
    if previous is not None:
        note.id, note.created, note.updated = previous.id, previous.created, notemod.utc_now()
    fs.init_brain(brain)
    path = fs.rewrite_note(brain, note)
    _index(brain, note, path)
    return path


def _index(brain: Path, note: notemod.Note, path: Path) -> None:
    try:
        index.upsert(note, path, root=brain)
    except index.IndexMissing:
        _reindex_or_report(brain)
    except (index.IndexBusy, index.IndexUnreadable):
        print(INDEX_NOTE, file=sys.stderr)


def _reindex_or_report(brain: Path) -> None:
    try:
        index.reindex(brain)
    except (index.IndexBusy, index.IndexUnreadable):
        print(INDEX_NOTE, file=sys.stderr)
