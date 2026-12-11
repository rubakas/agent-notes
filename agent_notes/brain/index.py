"""Derived SQLite FTS5 index over the brain's note files. Files stay the source of truth."""

from __future__ import annotations
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from . import fs, note as notemod

BUSY_TIMEOUT_MS = 2000
STALE_LOCK_SECONDS = 120
MAX_TERMS = 12
SNIPPET_CHARS = 200
_BM25_WEIGHTS = "0.0, 3.0, 1.0"

STOP_WORDS = frozenset(
    "a about all also am an and any are as at be been but by can could did do does for from "
    "had has have how i if in into is it its just me my no not of on or our please so some "
    "than that the their them then there these they this to up us was we were what when "
    "where which who why will with would you your".split()
)

_SCHEMA = """
CREATE TABLE notes (
    id TEXT PRIMARY KEY, path TEXT NOT NULL, project TEXT NOT NULL, scope TEXT NOT NULL,
    source TEXT NOT NULL, type TEXT NOT NULL, created TEXT NOT NULL, title TEXT NOT NULL,
    size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, sha256 TEXT NOT NULL
);
CREATE INDEX notes_project ON notes(project, scope);
CREATE VIRTUAL TABLE notes_fts USING fts5(id UNINDEXED, title, body);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class IndexMissing(Exception):
    """No index file exists."""


class IndexBusy(Exception):
    """The index is locked by another writer."""


class IndexUnreadable(Exception):
    """The index file cannot be read."""


@dataclass
class Hit:
    id: str
    path: str
    project: str
    scope: str
    type: str
    created: str
    title: str
    snippet: str = ""


def index_path() -> Path:
    from ..config import cache_dir
    return cache_dir() / "brain" / "index.sqlite"


def fts5_available() -> bool:
    try:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE VIRTUAL TABLE probe USING fts5(x)")
            conn.execute("INSERT INTO probe VALUES ('hello')")
            return conn.execute("SELECT count(*) FROM probe WHERE probe MATCH 'hello'").fetchone()[0] == 1
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def _classify(exc: sqlite3.Error) -> Exception:
    if "locked" in str(exc) or "busy" in str(exc):
        return IndexBusy(str(exc))
    return IndexUnreadable(str(exc))


def root_key(root: Path) -> str:
    return str(Path(root).expanduser().resolve())


def connect(path: Path | None = None, root: Path | None = None) -> sqlite3.Connection:
    """Open the index. With `root`, an index built for another brain folder counts as missing."""
    path = path or index_path()
    if not path.is_file():
        raise IndexMissing(str(path))
    conn = None
    try:
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)
        conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        conn.execute("SELECT 1 FROM notes LIMIT 1")
        stored = conn.execute("SELECT value FROM meta WHERE key='brain_root'").fetchone()
    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()
        raise _classify(exc) from exc
    if root is not None and (stored is None or stored[0] != root_key(root)):
        conn.close()
        raise IndexMissing(f"{path} was built for another brain folder")
    return conn


def _lock_path(index: Path) -> Path:
    return index.with_name(index.name + ".lock")


def _lock_is_stale(lock: Path) -> bool:
    """A lock nobody has touched for STALE_LOCK_SECONDS belongs to a rebuild that died."""
    try:
        return time.time() - lock.stat().st_mtime > STALE_LOCK_SECONDS
    except OSError:
        return False


def _owns(lock: Path, token: str) -> bool:
    try:
        return lock.read_text() == token
    except OSError:
        return False


def _release(lock: Path, token: str) -> None:
    """Remove the lock only when it is still ours; a stale-lock takeover may have replaced it."""
    if _owns(lock, token):
        lock.unlink(missing_ok=True)


def _acquire_lock(index: Path) -> tuple[Path, str]:
    """Exclusive lock file around a rebuild, holding a token only this rebuild knows; waits up to
    the busy timeout, then reports busy."""
    lock = _lock_path(index)
    token = f"{os.getpid()}-{os.urandom(8).hex()}"
    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                os.write(fd, token.encode())
            finally:
                os.close(fd)
            return lock, token
        except FileExistsError:
            try:
                if _lock_is_stale(lock):
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            if time.monotonic() >= deadline:
                raise IndexBusy(f"a rebuild holds {lock}")
            time.sleep(0.02)


def _wait_unlocked(index: Path) -> None:
    lock = _lock_path(index)
    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    while lock.exists() and not _lock_is_stale(lock):
        if time.monotonic() >= deadline:
            raise IndexBusy(f"a rebuild holds {lock}")
        time.sleep(0.02)


def query_terms(text: str) -> list[str]:
    seen: list[str] = []
    for word in re.findall(r"[^\W_]+", text.lower()):
        if word in STOP_WORDS or len(word) < 2 or word in seen:
            continue
        seen.append(word)
        if len(seen) == MAX_TERMS:
            break
    return seen


def _row(note: notemod.Note, path: Path) -> tuple:
    stat = path.stat()
    return (
        note.id, str(path), note.project, note.scope, note.source, note.type,
        note.created, note.title, stat.st_size, stat.st_mtime_ns,
        notemod.body_hash(note.body, note.project, note.type),
    )


def _put(conn: sqlite3.Connection, note: notemod.Note, path: Path) -> None:
    conn.execute("DELETE FROM notes WHERE id=?", (note.id,))
    conn.execute("DELETE FROM notes_fts WHERE id=?", (note.id,))
    conn.execute("INSERT INTO notes VALUES (?,?,?,?,?,?,?,?,?,?,?)", _row(note, path))
    conn.execute("INSERT INTO notes_fts(id, title, body) VALUES (?,?,?)",
                 (note.id, note.title, note.body))


def upsert(note: notemod.Note, path: Path, index: Path | None = None, root: Path | None = None) -> None:
    """Write-through for one note, in a single transaction. Waits out a running rebuild."""
    _wait_unlocked(index or index_path())
    conn = connect(index, root)
    try:
        with conn:
            _put(conn, note, path)
    except sqlite3.Error as exc:
        raise _classify(exc) from exc
    finally:
        conn.close()


def find_duplicate(conn: sqlite3.Connection, body: str, project: str, note_type: str) -> str | None:
    digest = notemod.body_hash(body, project, note_type)
    row = conn.execute("SELECT id FROM notes WHERE sha256=? LIMIT 1", (digest,)).fetchone()
    return row[0] if row else None


def scan(brain: Path) -> tuple[list[tuple[Path, notemod.Note]], list[tuple[Path, str]]]:
    """Every valid, indexable note under the brain, and the files that were skipped with a reason."""
    notes: list[tuple[Path, notemod.Note]] = []
    skipped: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for path in fs.note_files(brain):
        try:
            note = notemod.parse(path.read_text(encoding="utf-8"))
        except (notemod.NoteError, OSError, UnicodeDecodeError) as exc:
            skipped.append((path, str(exc)))
            continue
        if note.id in seen:
            skipped.append((path, f"duplicate id: {note.id}"))
            continue
        seen.add(note.id)
        if note.scope == "global" and path.parent.name != fs.GLOBAL_DIR:
            skipped.append((path, f"a global note must sit in {fs.GLOBAL_DIR}/"))
            continue
        notes.append((path, note))
    return notes, skipped


def reindex(brain: Path, index: Path | None = None) -> tuple[int, list[tuple[Path, str]]]:
    """Rebuild the index from files. Returns (indexed count, skipped files with reasons)."""
    index = index or index_path()
    try:
        return _reindex(brain, index)
    except sqlite3.Error as exc:
        raise _classify(exc) from exc
    except OSError as exc:
        raise IndexUnreadable(str(exc)) from exc


def _reindex(brain: Path, index: Path) -> tuple[int, list[tuple[Path, str]]]:
    index.parent.mkdir(parents=True, exist_ok=True)
    index.parent.chmod(0o700)
    lock, token = _acquire_lock(index)
    tmp = index.with_name(f"{index.name}.{os.getpid()}.tmp")
    leftovers = (tmp, tmp.with_name(tmp.name + "-wal"), tmp.with_name(tmp.name + "-shm"))
    try:
        for stale in leftovers:
            stale.unlink(missing_ok=True)
        notes, skipped = scan(brain)
        os.close(os.open(tmp, os.O_CREAT | os.O_WRONLY, 0o600))
        conn = sqlite3.connect(tmp)
        try:
            conn.executescript(_SCHEMA)
            for path, note in notes:
                _put(conn, note, path)
            conn.execute("INSERT INTO meta VALUES ('reindexed_at', ?)", (notemod.utc_now(),))
            conn.execute("INSERT INTO meta VALUES ('brain_root', ?)", (root_key(brain),))
            conn.commit()
            conn.execute("PRAGMA journal_mode=WAL")
        finally:
            conn.close()
        if not _owns(lock, token):
            raise IndexBusy(f"the lock {lock} was taken over during the rebuild")
        os.replace(tmp, index)
    finally:
        for stale in leftovers:
            stale.unlink(missing_ok=True)
        _release(lock, token)
    return len(notes), skipped


def _scope_filter(project: str, scope: str | None, all_projects: bool) -> tuple[str, list]:
    """Scope condition; a note whose source is external is never recalled, wherever it sits."""
    cond, args = _scope_condition(project, scope, all_projects)
    return f"n.source != 'external' AND ({cond})", args


def _scope_condition(project: str, scope: str | None, all_projects: bool) -> tuple[str, list]:
    if scope == "private":
        return "n.project=? AND n.scope='private'", [project]
    if scope == "global":
        return "n.scope='global'", []
    if scope == "project":
        if all_projects:
            return "n.scope='project'", []
        return "n.project=? AND n.scope='project'", [project]
    if all_projects:
        return "n.scope IN ('project','global')", []
    return "((n.project=? AND n.scope='project') OR n.scope='global')", [project]


def search(conn: sqlite3.Connection, text: str, project: str, *, limit: int = 10,
           scope: str | None = None, all_projects: bool = False,
           exclude_types: tuple[str, ...] = ()) -> list[Hit]:
    terms = query_terms(text)
    if not terms:
        return []
    where, args = _scope_filter(project, scope, all_projects)
    if exclude_types:
        where += f" AND n.type NOT IN ({','.join('?' * len(exclude_types))})"
        args += list(exclude_types)
    sql = (
        "SELECT n.id, n.path, n.project, n.scope, n.type, n.created, n.title, "
        f"snippet(notes_fts, 2, '', '', '…', 32) FROM notes_fts JOIN notes n ON n.id = notes_fts.id "
        f"WHERE notes_fts MATCH ? AND {where} "
        f"ORDER BY bm25(notes_fts, {_BM25_WEIGHTS}), n.created DESC, n.id LIMIT ?"
    )
    match = " OR ".join(f'"{t}"' for t in terms)
    try:
        rows = conn.execute(sql, [match, *args, limit]).fetchall()
    except sqlite3.Error as exc:
        raise _classify(exc) from exc
    return [Hit(*r[:7], snippet=(r[7] or "")[:SNIPPET_CHARS]) for r in rows]


def recall(conn: sqlite3.Connection, project: str, limit: int = 10, max_sessions: int = 3) -> list[Hit]:
    where, args = _scope_filter(project, None, False)
    sql = (
        "SELECT n.id, n.path, n.project, n.scope, n.type, n.created, n.title FROM notes n "
        f"WHERE {where} ORDER BY n.created DESC, n.id DESC"
    )
    try:
        rows = conn.execute(sql, args).fetchall()
    except sqlite3.Error as exc:
        raise _classify(exc) from exc
    hits: list[Hit] = []
    sessions = 0
    for row in rows:
        if row[4] == "session":
            if sessions == max_sessions:
                continue
            sessions += 1
        hits.append(Hit(*row))
        if len(hits) == limit:
            break
    return hits


def counts(conn: sqlite3.Connection) -> tuple[int, str]:
    rows = conn.execute("SELECT count(*) FROM notes").fetchone()[0]
    row = conn.execute("SELECT value FROM meta WHERE key='reindexed_at'").fetchone()
    return rows, row[0] if row else ""
