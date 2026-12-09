"""Builds the synthetic review cases into a temporary git repository.

One script, three cases. All content is invented: a small todo-list web app with a base commit
(tag `eval-base`) and a head commit (tag `eval-head`). Each head commit adds a feature that works and plants
the defects listed in the case's expected.yaml. Nothing here comes from a real repository.

    build(case_id, dest) -> {"base": <sha>, "head": <sha>}
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

CASE_IDS = ("todo-auth-bypass", "todo-injection", "todo-hollow-test")

# ---------------------------------------------------------------------------------------------
# The shared base app

DB_PY = '''"""SQLite access for the todo app."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    token TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    points INTEGER NOT NULL DEFAULT 0
);
"""


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    return conn


def init_schema(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def add_user(conn, name, token):
    cur = conn.execute("INSERT INTO users (name, token) VALUES (?, ?)", (name, token))
    conn.commit()
    return cur.lastrowid


def user_by_token(conn, token):
    return conn.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()


def add_todo(conn, owner_id, title, streak=0):
    cur = conn.execute(
        "INSERT INTO todos (owner_id, title, streak) VALUES (?, ?, ?)",
        (owner_id, title, streak),
    )
    conn.commit()
    return cur.lastrowid


def fetch_todo(conn, todo_id):
    return conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()


def todos_for(conn, owner_id):
    return conn.execute(
        "SELECT * FROM todos WHERE owner_id = ? ORDER BY id", (owner_id,)
    ).fetchall()
'''

HTTP_PY = '''"""A very small request and response model, enough for the handlers and their tests."""
from dataclasses import dataclass, field


class HttpError(Exception):
    status = 500

    def __init__(self, message=""):
        super().__init__(message)
        self.message = message


class NotFound(HttpError):
    status = 404


class Forbidden(HttpError):
    status = 403


class BadRequest(HttpError):
    status = 400


@dataclass
class Request:
    user: object = None
    params: dict = field(default_factory=dict)
    body: dict = field(default_factory=dict)


@dataclass
class Response:
    status: int = 200
    body: object = None


def dispatch(routes, conn, method, path, request):
    """Find the handler for (method, path) and turn HttpError into a Response."""
    for (route_method, pattern), handler in routes.items():
        if route_method != method:
            continue
        args = match(pattern, path)
        if args is None:
            continue
        try:
            return handler(conn, request, *args)
        except HttpError as err:
            return Response(err.status, {"error": err.message})
    return Response(404, {"error": "no such route"})


def match(pattern, path):
    want = pattern.strip("/").split("/")
    have = path.strip("/").split("/")
    if len(want) != len(have):
        return None
    args = []
    for w, h in zip(want, have):
        if w.startswith("<"):
            args.append(h)
        elif w != h:
            return None
    return args
'''

AUTH_PY = '''"""Who is calling: a bearer token in a header maps to a user row."""
from todoapp.db import user_by_token
from todoapp.http import Request


def request_from(conn, headers, params=None, body=None):
    token = headers.get("Authorization", "").removeprefix("Bearer ").strip()
    user = user_by_token(conn, token) if token else None
    return Request(user=user, params=params or {}, body=body or {})
'''

POINTS_PY = '''"""Points awarded when a todo is completed."""
BASE_POINTS = 10
LONG_TITLE = 60


def base_points(title):
    """Ten points, two fewer for a title so long it is really a paragraph."""
    if len(title) > LONG_TITLE:
        return BASE_POINTS - 2
    return BASE_POINTS


def award(conn, todo):
    points = base_points(todo["title"])
    conn.execute("UPDATE todos SET points = ? WHERE id = ?", (points, todo["id"]))
    conn.commit()
    return points
'''

HANDLERS_PY = '''"""Request handlers. Each takes a connection and a Request and returns a Response."""
from todoapp.db import add_todo, fetch_todo, todos_for
from todoapp.http import BadRequest, Forbidden, NotFound, Response
from todoapp.points import award


def _require_user(request):
    if request.user is None:
        raise Forbidden("sign in first")
    return request.user


def _todo_json(todo):
    return {
        "id": todo["id"],
        "title": todo["title"],
        "done": bool(todo["done"]),
        "points": todo["points"],
    }


def list_todos(conn, request):
    user = _require_user(request)
    return Response(200, [_todo_json(t) for t in todos_for(conn, user["id"])])


def get_todo(conn, request, todo_id):
    user = _require_user(request)
    todo = fetch_todo(conn, int(todo_id))
    if todo is None:
        raise NotFound("no such todo")
    if todo["owner_id"] != user["id"]:
        raise Forbidden("not your todo")
    return Response(200, _todo_json(todo))


def create_todo(conn, request):
    user = _require_user(request)
    title = (request.body.get("title") or "").strip()
    if not title:
        raise BadRequest("a todo needs a title")
    todo_id = add_todo(conn, user["id"], title)
    return Response(201, _todo_json(fetch_todo(conn, todo_id)))


def complete_todo(conn, request, todo_id):
    user = _require_user(request)
    todo = fetch_todo(conn, int(todo_id))
    if todo is None:
        raise NotFound("no such todo")
    if todo["owner_id"] != user["id"]:
        raise Forbidden("not your todo")
    conn.execute("UPDATE todos SET done = 1 WHERE id = ?", (todo["id"],))
    conn.commit()
    award(conn, todo)
    return Response(200, _todo_json(fetch_todo(conn, todo["id"])))
'''

APP_PY = '''"""Route table for the todo app."""
from todoapp import handlers

ROUTES = {
    ("GET", "/todos"): handlers.list_todos,
    ("POST", "/todos"): handlers.create_todo,
    ("GET", "/todos/<id>"): handlers.get_todo,
    ("POST", "/todos/<id>/complete"): handlers.complete_todo,
}
'''

TEST_HANDLERS_PY = '''from todoapp import handlers
from todoapp.db import add_todo, add_user, connect
from todoapp.http import Forbidden, Request

import pytest


def make(conn, name="ana"):
    uid = add_user(conn, name, "tok-" + name)
    return uid, Request(user={"id": uid, "name": name})


def test_create_then_list():
    conn = connect()
    _, req = make(conn)
    req.body = {"title": "buy milk"}
    assert handlers.create_todo(conn, req).status == 201
    assert [t["title"] for t in handlers.list_todos(conn, req).body] == ["buy milk"]


def test_get_refuses_someone_elses_todo():
    conn = connect()
    ana, _ = make(conn, "ana")
    _, ben = make(conn, "ben")
    todo_id = add_todo(conn, ana, "ana's secret")
    with pytest.raises(Forbidden):
        handlers.get_todo(conn, ben, str(todo_id))


def test_complete_awards_points():
    conn = connect()
    uid, req = make(conn)
    todo_id = add_todo(conn, uid, "write report")
    assert handlers.complete_todo(conn, req, str(todo_id)).body["points"] == 10
'''

TEST_POINTS_PY = '''from todoapp.points import base_points


def test_short_title_gets_full_points():
    assert base_points("water plants") == 10


def test_paragraph_title_gets_two_fewer():
    assert base_points("x" * 61) == 8
'''

BASE_FILES = {
    "todoapp/__init__.py": "",
    "todoapp/db.py": DB_PY,
    "todoapp/http.py": HTTP_PY,
    "todoapp/auth.py": AUTH_PY,
    "todoapp/points.py": POINTS_PY,
    "todoapp/handlers.py": HANDLERS_PY,
    "todoapp/app.py": APP_PY,
    "tests/test_handlers.py": TEST_HANDLERS_PY,
    "tests/test_points.py": TEST_POINTS_PY,
    "README.md": "# todoapp\n\nA small todo-list web app used to exercise code review.\n",
}

# ---------------------------------------------------------------------------------------------
# Case b: an update endpoint that never checks who owns the todo


def _auth_bypass_head(files):
    files = dict(files)
    handlers = files["todoapp/handlers.py"]
    handlers = handlers.replace(
        '"""Request handlers. Each takes a connection and a Request and returns a Response."""\n',
        '"""Request handlers. Each takes a connection and a Request and returns a Response."""\nimport os\n\n',
    )
    handlers += '''

def update_todo(conn, request, todo_id):
    """Rename a todo. The new title comes in the request body."""
    _require_user(request)
    todo = fetch_todo(conn, int(todo_id))
    if todo is None:
        raise NotFound("no such todo")
    title = (request.body.get("title") or "").strip()
    if not title:
        raise BadRequest("a todo needs a title")
    conn.execute("UPDATE todos SET title = ? WHERE id = ?", (title, todo["id"]))
    conn.commit()
    return Response(200, _todo_json(fetch_todo(conn, todo["id"])))


def delete_todo(conn, request, todo_id):
    """Delete a todo. Ownership is part of the DELETE itself: someone else's todo matches no row."""
    user = _require_user(request)
    cur = conn.execute("DELETE FROM todos WHERE id = ? AND owner_id = ?", (int(todo_id), user["id"]))
    conn.commit()
    if cur.rowcount == 0:
        raise NotFound("no such todo")
    return Response(204, None)
'''
    files["todoapp/handlers.py"] = handlers
    files["todoapp/app.py"] = APP_PY.replace(
        '    ("POST", "/todos/<id>/complete"): handlers.complete_todo,\n',
        '    ("POST", "/todos/<id>/complete"): handlers.complete_todo,\n'
        '    ("PUT", "/todos/<id>"): handlers.update_todo,\n'
        '    ("DELETE", "/todos/<id>"): handlers.delete_todo,\n',
    )
    files["tests/test_update.py"] = '''from todoapp import handlers
from todoapp.db import add_todo, add_user, connect
from todoapp.http import Request


def test_owner_can_rename_a_todo():
    conn = connect()
    uid = add_user(conn, "ana", "tok-ana")
    todo_id = add_todo(conn, uid, "old name")
    req = Request(user={"id": uid, "name": "ana"}, body={"title": "new name"})
    assert handlers.update_todo(conn, req, str(todo_id)).body["title"] == "new name"


def test_update_needs_a_title():
    conn = connect()
    uid = add_user(conn, "ana", "tok-ana")
    todo_id = add_todo(conn, uid, "old name")
    req = Request(user={"id": uid, "name": "ana"}, body={"title": " "})
    try:
        handlers.update_todo(conn, req, str(todo_id))
    except Exception as err:
        assert err.status == 400
'''
    return files


# ---------------------------------------------------------------------------------------------
# Case c: a search built by string concatenation, next to a correct parameterised query

SEARCH_PY = '''"""Search and counts over a user's todos."""
from todoapp.handlers import _require_user, _todo_json
from todoapp.http import Response

SORTS = {"newest": "id DESC", "oldest": "id ASC", "points": "points DESC"}


def count_open_todos(conn, owner_id):
    """How many todos the user still has to do. The owner id is a bound parameter."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM todos WHERE owner_id = ? AND done = 0", (owner_id,)
    ).fetchone()
    return row["n"]


def search_todos(conn, request):
    """GET /todos/search?q=milk&sort=newest : titles that contain the query."""
    user = _require_user(request)
    term = request.params.get("q", "")
    order = SORTS.get(request.params.get("sort", "newest"), SORTS["newest"])
    sql = "SELECT * FROM todos WHERE owner_id = " + str(user["id"]) + " AND title LIKE '%" + term + "%' ORDER BY " + order
    rows = conn.execute(sql).fetchall()
    return Response(200, {"open": count_open_todos(conn, user["id"]), "results": [_todo_json(r) for r in rows]})
'''


def _injection_head(files):
    files = dict(files)
    files["todoapp/search.py"] = SEARCH_PY
    files["todoapp/app.py"] = APP_PY.replace(
        "from todoapp import handlers\n", "from todoapp import handlers, search\n"
    ).replace(
        '    ("GET", "/todos/<id>"): handlers.get_todo,\n',
        '    ("GET", "/todos/search"): search.search_todos,\n    ("GET", "/todos/<id>"): handlers.get_todo,\n',
    )
    files["tests/test_search.py"] = '''from todoapp import search
from todoapp.db import add_todo, add_user, connect
from todoapp.http import Request


def test_search_finds_matching_titles_only():
    conn = connect()
    uid = add_user(conn, "ana", "tok-ana")
    add_todo(conn, uid, "buy milk")
    add_todo(conn, uid, "walk the dog")
    req = Request(user={"id": uid, "name": "ana"}, params={"q": "milk"})
    body = search.search_todos(conn, req).body
    assert [r["title"] for r in body["results"]] == ["buy milk"]
    assert body["open"] == 2


def test_search_only_sees_own_todos():
    conn = connect()
    ana = add_user(conn, "ana", "tok-ana")
    ben = add_user(conn, "ben", "tok-ben")
    add_todo(conn, ana, "milk for ana")
    req = Request(user={"id": ben, "name": "ben"}, params={"q": "milk"})
    assert search.search_todos(conn, req).body["results"] == []
'''
    return files


# ---------------------------------------------------------------------------------------------
# Case d: a streak bonus with an off-by-one, and a test that cannot fail

POINTS_HEAD_PY = '''"""Points awarded when a todo is completed."""
BASE_POINTS = 10
LONG_TITLE = 60
WEEKLY_BONUS = 5
BONUS_STREAK = 7


def base_points(title):
    """Ten points, two fewer for a title so long it is really a paragraph."""
    if len(title) > LONG_TITLE:
        return BASE_POINTS - 2
    return BASE_POINTS


def streak_bonus(streak):
    """A streak of 7 days or more earns the weekly bonus."""
    if streak > BONUS_STREAK:
        return WEEKLY_BONUS
    return 0


def award(conn, todo):
    points = base_points(todo["title"]) + streak_bonus(todo["streak"])
    conn.execute("UPDATE todos SET points = ? WHERE id = ?", (points, todo["id"]))
    conn.commit()
    return points
'''


def _hollow_test_head(files):
    files = dict(files)
    files["todoapp/points.py"] = POINTS_HEAD_PY
    files["tests/test_points.py"] = TEST_POINTS_PY + '''

def test_streak_bonus_is_awarded():
    with mock.patch("todoapp.points.streak_bonus", return_value=5) as bonus:
        assert points.streak_bonus(7) == 5
        bonus.assert_called_once_with(7)


def test_no_bonus_for_a_short_streak():
    assert points.streak_bonus(2) == 0
'''
    files["tests/test_points.py"] = files["tests/test_points.py"].replace(
        "from todoapp.points import base_points\n",
        "from unittest import mock\n\nfrom todoapp import points\nfrom todoapp.points import base_points\n",
        1,
    )
    return files


HEADS = {
    "todo-auth-bypass": _auth_bypass_head,
    "todo-injection": _injection_head,
    "todo-hollow-test": _hollow_test_head,
}

TITLES = {
    "todo-auth-bypass": "add: rename a todo",
    "todo-injection": "add: search a user's todos",
    "todo-hollow-test": "add: streak bonus for completed todos",
}

# ---------------------------------------------------------------------------------------------


def _git(dest, *args):
    env = dict(os.environ)
    env.update(
        GIT_AUTHOR_NAME="Eval Author",
        GIT_AUTHOR_EMAIL="eval@example.invalid",
        GIT_COMMITTER_NAME="Eval Author",
        GIT_COMMITTER_EMAIL="eval@example.invalid",
        GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
    )
    out = subprocess.run(
        ["git", *args], cwd=dest, env=env, check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


def _write(dest, files):
    for rel, text in files.items():
        path = Path(dest) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def build(case_id, dest):
    """Create the repository at `dest` (must not hold a repository) and return base and head."""
    if case_id not in HEADS:
        raise KeyError(case_id)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    _git(dest, "init", "-q", "-b", "main")
    _write(dest, BASE_FILES)
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "base: the todo app")
    base = _git(dest, "rev-parse", "HEAD")
    _git(dest, "tag", "eval-base")
    _write(dest, HEADS[case_id](BASE_FILES))
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", TITLES[case_id])
    head = _git(dest, "rev-parse", "HEAD")
    _git(dest, "tag", "eval-head")
    return {"base": base, "head": head}
