"""`agent-notes brain` — add, search, recall, reindex and status for the single brain."""

from __future__ import annotations
import os
import sys
import tempfile
from pathlib import Path

from ..brain import fs, index, note as notemod
from ..services.install_ownership import home_is_valid
from ..services.sensitive_paths import is_credential_path
from ..brain.project import project_slug, remote_of, repo_root
from ..brain.recall import clamp_limit, format_hits, hits_json, with_snippets
from ..brain.redact import redact
from ..brain.settings import BrainPathError, brain_root

MISSING_INDEX = "brain index missing; run: agent-notes brain reindex"
UNREADABLE_INDEX = "brain index unreadable; run: agent-notes brain reindex"
NO_BRAIN = "no brain configured; run: agent-notes config memory"
BUSY_NOTE = "note saved; index busy, run: agent-notes brain reindex"


def _err(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def _temp_roots() -> list[Path]:
    return [Path(tempfile.gettempdir()), Path("/tmp"), Path("/private/tmp")]


def _may_be_body(real: Path) -> bool:
    """`brain add` is auto-allowed for agents, so it reads only from the project or a temp folder.
    "/", HOME and the folders above it are not a project."""
    project = repo_root(Path.cwd().resolve())
    roots = [*([project] if home_is_valid(project) else []), *_temp_roots()]
    return any(real.is_relative_to(os.path.realpath(root)) for root in roots)


def _read_body(body_file: str | None) -> str:
    if not body_file:
        return ""
    if body_file == "-":
        return sys.stdin.read()
    path = Path(body_file).expanduser()
    real = Path(os.path.realpath(path))
    if is_credential_path(str(path)) or is_credential_path(str(real)):
        raise PermissionError(f"{path.name} looks like a credential file; it will not be copied into a note")
    if not _may_be_body(real) or (real.exists() and not real.is_file()):
        raise PermissionError(f"{path.name} is not a file in this project or a temp folder; "
                              "pass the text on stdin: --body-file -")
    return real.read_text(encoding="utf-8")


def _open_index_for_write(root: Path):
    """Connection for write-through; builds the index first when it does not exist yet."""
    try:
        return index.connect(root=root)
    except index.IndexMissing:
        index.reindex(root)
        return index.connect(root=root)


def _duplicate_of(root: Path, note: notemod.Note) -> str | None:
    try:
        conn = _open_index_for_write(root)
    except (index.IndexBusy, index.IndexUnreadable):
        return None
    try:
        return index.find_duplicate(conn, note.body, note.project, note.type)
    finally:
        conn.close()


def _build_note(args, title: str, body: str, redactions: int) -> notemod.Note:
    created = notemod.utc_now()
    return notemod.Note(
        id=notemod.new_id(created), created=created,
        project=args.project or project_slug(Path.cwd()), scope=args.scope,
        source=args.source, type=args.type, title=title, body=body,
        session=notemod.safe_session_id(args.session or ""), redactions=redactions,
    )


def add(args) -> int:
    root = brain_root()
    if root is None:
        return _err(NO_BRAIN)
    if len(args.title.strip()) > notemod.MAX_TITLE_CHARS:
        return _err(f"title is over {notemod.MAX_TITLE_CHARS} characters")
    title, title_hits = redact(args.title.strip())
    try:
        body = _read_body(args.body_file)
    except OSError as exc:
        return _err(f"cannot read body: {exc}")
    if args.description:
        body = f"{notemod.one_line(args.description)}\n\n{body}"
    if len(body) > notemod.MAX_BODY_CHARS:
        return _err(f"body is over {notemod.MAX_BODY_CHARS} characters")
    body, body_hits = redact(body)
    if not body.strip():
        return _err("body is empty")
    note = _build_note(args, title, body, title_hits + body_hits)
    on_terminal = sys.stdin.isatty() and sys.stdout.isatty()
    if note.source == "user" and not on_terminal:
        note.source = "agent"
        print("source recorded as agent: --source user needs a terminal", file=sys.stderr)
    foreign = bool(args.project) and not on_terminal and args.project != project_slug(Path.cwd())
    if foreign:
        print(f"note addressed to project {args.project!r}, not this one: --project for another "
              "project needs a terminal; held for review", file=sys.stderr)
    try:
        notemod.validate(note)
    except notemod.NoteError as exc:
        return _err(str(exc))
    fs.init_brain(root)
    duplicate = _duplicate_of(root, note)
    if duplicate:
        print(f"Duplicate of {duplicate}: not written")
        return 0
    try:
        path = fs.create_note(root, note, foreign)
    except FileExistsError:
        return _err("a note with this name already exists")
    print(f"Note saved: {path}")
    if fs.held_for_review(note, foreign):
        print(f"held in {fs.REVIEW_DIR}/ until a person moves it into the brain; it is not recalled before that")
    else:
        try:
            index.upsert(note, path, root=root)
        except (index.IndexBusy, index.IndexMissing, index.IndexUnreadable):
            print(BUSY_NOTE)
    return 0


def _open_index_for_read():
    try:
        return index.connect(root=brain_root()), ""
    except index.IndexMissing:
        return None, MISSING_INDEX
    except (index.IndexBusy, index.IndexUnreadable):
        return None, UNREADABLE_INDEX


def _run_query(args, query) -> int:
    conn, error = _open_index_for_read()
    if conn is None:
        return _err(error)
    try:
        hits = with_snippets(conn, query(conn))
        print(hits_json(hits) if args.json else format_hits(hits))
    except (index.IndexBusy, index.IndexUnreadable):
        return _err(UNREADABLE_INDEX)
    finally:
        conn.close()
    return 0


def search(args) -> int:
    return _run_query(args, lambda conn: index.search(
        conn, args.query, project_slug(Path.cwd()), limit=clamp_limit(args.limit),
        scope=args.scope, all_projects=args.all_projects,
    ))


def recall(args) -> int:
    return _run_query(args, lambda conn: index.recall(
        conn, project_slug(Path.cwd()), limit=clamp_limit(args.limit),
    ))


def reindex(args) -> int:
    root = brain_root()
    if root is None:
        return _err(NO_BRAIN)
    if not root.is_dir():
        return _err(f"brain folder missing: {root}")
    try:
        count, skipped = index.reindex(root)
    except index.IndexBusy:
        return _err("brain index busy; another rebuild is running, try again")
    except index.IndexUnreadable as exc:
        return _err(f"brain index cannot be written: {exc}")
    for path, reason in skipped:
        print(f"skipped {path}: {reason}", file=sys.stderr)
    print(f"indexed {count} notes ({len(skipped)} skipped)")
    return 0


def _index_counts(root: Path) -> tuple[int | None, str]:
    try:
        conn = index.connect(root=root)
    except (index.IndexMissing, index.IndexBusy, index.IndexUnreadable):
        return None, ""
    try:
        return index.counts(conn)
    finally:
        conn.close()


def status(args) -> int:
    root = brain_root()
    if root is None:
        return _err(NO_BRAIN)
    fts5 = index.fts5_available()
    notes, skipped = index.scan(root)
    files = len(notes)
    rows, reindexed = _index_counts(root)
    slug = project_slug(Path.cwd())
    remote = remote_of(Path.cwd())
    print(f"brain:        {root}")
    print(f"project:      {slug} (remote: {remote or 'none; derived from the folder path'})")
    print(f"index:        {index.index_path()}")
    print(f"note files:   {files}")
    print(f"skipped:      {len(skipped)} files that are not valid notes (see: agent-notes brain reindex)")
    print(f"index rows:   {'-' if rows is None else rows}")
    print(f"last reindex: {reindexed or '-'}")
    print(f"fts5:         {'ok' if fts5 else 'unavailable'}")
    if rows is None:
        return _err(MISSING_INDEX)
    if rows != files:
        return _err(f"index differs from files ({rows} rows, {files} files); run: agent-notes brain reindex")
    return 0 if fts5 else 1


_ACTIONS = {"add": add, "search": search, "recall": recall, "reindex": reindex, "status": status}


def brain(args) -> int:
    try:
        return _ACTIONS[args.action](args)
    except BrainPathError as exc:
        return _err(f"{exc}; run: agent-notes config memory")
