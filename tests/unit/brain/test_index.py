import sqlite3

import pytest

from agent_notes.brain import fs, index, note as n


def add(brain, title, body, project="proj-a", scope="project", type="context", source="agent",
        idx=None, **extra):
    created = extra.pop("created", "2026-12-08T10:15:02Z")
    note = n.Note(id=n.new_id(created), created=created, project=project, scope=scope,
                  source=source, type=type, title=title, body=body, **extra)
    path = fs.create_note(brain, note)
    if idx is not None:
        index.upsert(note, path, idx)
    return note


@pytest.fixture
def brain(tmp_path):
    root = tmp_path / "brain"
    fs.init_brain(root)
    return root


@pytest.fixture
def idx(tmp_path):
    return tmp_path / "cache" / "index.sqlite"


def build(brain, idx):
    count, skipped = index.reindex(brain, idx)
    return count, skipped


def test_fts5_probe_passes():
    assert index.fts5_available()


def test_missing_index_raises(idx):
    with pytest.raises(index.IndexMissing):
        index.connect(idx)


def test_query_terms_drop_stop_words_and_cap():
    assert index.query_terms("How do we use the FTS5 search?") == ["use", "fts5", "search"]
    assert len(index.query_terms(" ".join(f"word{i}" for i in range(30)))) == 12
    assert index.query_terms("the and of") == []


def test_reindex_and_search(brain, idx):
    add(brain, "Use FTS5", "We decided on sqlite full text search")
    add(brain, "Other", "Completely unrelated gardening")
    count, skipped = build(brain, idx)
    assert (count, skipped) == (2, [])
    conn = index.connect(idx)
    hits = index.search(conn, "sqlite search", "proj-a")
    assert [h.title for h in hits] == ["Use FTS5"]
    assert "sqlite" in hits[0].snippet


def test_title_outweighs_body(brain, idx):
    # Same token counts in title and body, and the body match is the newer note, so only the
    # title weight can put the title match first.
    add(brain, "zebra heading", "alpha gamma delta", created="2026-01-01T00:00:00Z")
    add(brain, "plain heading", "zebra gamma delta", created="2026-06-01T00:00:00Z")
    for n in range(6):  # a term in every note has no weight; the filler gives "zebra" a positive idf
        add(brain, f"filler {n}", f"padding words number {n}", created="2026-03-01T00:00:00Z")
    build(brain, idx)
    hits = index.search(index.connect(idx), "zebra", "proj-a")
    assert [h.title for h in hits] == ["zebra heading", "plain heading"]


def test_ties_break_newest_first(brain, idx):
    add(brain, "same", "tiebreak token", created="2026-01-01T00:00:00Z")
    add(brain, "same", "tiebreak token", created="2026-06-01T00:00:00Z")
    build(brain, idx)
    hits = index.search(index.connect(idx), "tiebreak", "proj-a")
    assert [h.created for h in hits] == ["2026-06-01T00:00:00Z", "2026-01-01T00:00:00Z"]


def test_scope_filters(brain, idx):
    add(brain, "mine", "needle", project="proj-a")
    add(brain, "theirs", "needle", project="proj-b")
    add(brain, "shared", "needle", project="proj-b", scope="global", source="user")
    add(brain, "secret", "needle", project="proj-a", scope="private")
    add(brain, "other secret", "needle", project="proj-b", scope="private")
    build(brain, idx)
    conn = index.connect(idx)
    titles = lambda **kw: sorted(h.title for h in index.search(conn, "needle", "proj-a", **kw))
    assert titles() == ["mine", "shared"]
    assert titles(all_projects=True) == ["mine", "shared", "theirs"]
    assert titles(scope="private") == ["secret"]
    assert titles(scope="private", all_projects=True) == ["secret"]
    assert titles(scope="global") == ["shared"]


def test_exclude_types(brain, idx):
    add(brain, "digest", "needle", type="session", session="s1")
    add(brain, "decision", "needle", type="decision")
    build(brain, idx)
    hits = index.search(index.connect(idx), "needle", "proj-a", exclude_types=("session",))
    assert [h.title for h in hits] == ["decision"]


def test_recall_newest_first_with_session_cap(brain, idx):
    for i in range(5):
        add(brain, f"s{i}", "x", type="session", session=f"s{i}", created=f"2026-02-0{i + 1}T00:00:00Z")
    add(brain, "old decision", "x", type="decision", created="2026-01-01T00:00:00Z")
    build(brain, idx)
    hits = index.recall(index.connect(idx), "proj-a", limit=10)
    assert [h.title for h in hits] == ["s4", "s3", "s2", "old decision"]


def test_review_folder_is_not_indexed(brain, idx):
    add(brain, "external fact", "needle", source="external")
    count, _ = build(brain, idx)
    assert count == 0


def test_reindex_names_each_bad_file(brain, idx):
    add(brain, "good", "body")
    (brain / "proj-a" / "bad.md").write_text("no frontmatter")
    (brain / "proj-a" / "partial.md").write_text('---\nid: "x"\n---\nbody')
    count, skipped = build(brain, idx)
    assert count == 1
    assert sorted(p.name for p, _ in skipped) == ["bad.md", "partial.md"]


def test_rebuild_gives_same_hits(brain, idx, tmp_path):
    for i in range(30):
        add(brain, f"note {i}", f"alpha{i % 5} beta{i % 3} shared words", project=f"p{i % 3}")
    build(brain, idx)
    queries = [f"alpha{i} beta{j}" for i in range(5) for j in range(3)] + ["shared", "note 7", "zzz", "alpha1", "words"]
    before = [[h.id for h in index.search(index.connect(idx), q, "p1", all_projects=True)] for q in queries]
    idx.unlink()
    build(brain, idx)
    after = [[h.id for h in index.search(index.connect(idx), q, "p1", all_projects=True)] for q in queries]
    assert len(queries) == 20
    assert before == after


def test_upsert_replaces_row(brain, idx):
    note = add(brain, "title", "first body")
    build(brain, idx)
    note.body = "second body"
    path = next(fs.note_files(brain))
    index.upsert(note, path, idx)
    conn = index.connect(idx)
    assert conn.execute("SELECT count(*) FROM notes").fetchone()[0] == 1
    assert index.search(conn, "second", "proj-a")
    assert not index.search(conn, "first", "proj-a")


def test_find_duplicate(brain, idx):
    note = add(brain, "title", "Same   body")
    build(brain, idx)
    conn = index.connect(idx)
    assert index.find_duplicate(conn, "same body", "proj-a", "context") == note.id
    assert index.find_duplicate(conn, "same body", "proj-b", "context") is None


def test_reader_keeps_old_file_during_reindex(brain, idx):
    add(brain, "before", "needle")
    build(brain, idx)
    reader = index.connect(idx)
    cursor = reader.execute("SELECT title FROM notes")
    add(brain, "after", "needle")
    build(brain, idx)
    assert [r[0] for r in cursor.fetchall()] == ["before"]
    assert reader.execute("SELECT count(*) FROM notes").fetchone()[0] == 1
    assert index.connect(idx).execute("SELECT count(*) FROM notes").fetchone()[0] == 2


def test_busy_index_raises_index_busy(brain, idx, monkeypatch):
    note = add(brain, "title", "body")
    build(brain, idx)
    monkeypatch.setattr(index, "BUSY_TIMEOUT_MS", 50)
    blocker = sqlite3.connect(idx, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(index.IndexBusy):
            index.upsert(note, next(fs.note_files(brain)), idx)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()


def test_corrupt_index_raises_unreadable(idx):
    idx.parent.mkdir(parents=True)
    idx.write_bytes(b"not a database" * 100)
    with pytest.raises(index.IndexUnreadable):
        index.connect(idx)


def test_external_note_outside_review_is_never_recalled(brain, idx):
    note = add(brain, "moved but still external", "needle", source="external")
    review = next((brain / "Review").glob("*.md"))
    target = brain / "proj-a"
    target.mkdir()
    review.rename(target / review.name)
    index.reindex(brain, idx)
    conn = index.connect(idx)
    assert conn.execute("SELECT count(*) FROM notes").fetchone()[0] == 1
    assert index.search(conn, "needle", "proj-a") == []
    assert index.search(conn, "needle", "proj-a", all_projects=True) == []
    assert index.recall(conn, "proj-a") == []
    assert note.source == "external"


def test_index_of_another_brain_folder_counts_as_missing(brain, idx, tmp_path):
    add(brain, "a", "body")
    index.reindex(brain, idx)
    index.connect(idx, root=brain).close()
    with pytest.raises(index.IndexMissing):
        index.connect(idx, root=tmp_path / "elsewhere")


def test_brain_backend_init_rebuilds_for_a_new_folder(tmp_path, monkeypatch):
    from agent_notes.memory.memory_backend import get_backend

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    first, second = tmp_path / "first", tmp_path / "second"
    fs.init_brain(first)
    add(first, "only in first", "needle")
    get_backend("brain").init(first)
    fs.init_brain(second)
    get_backend("brain").init(second)
    conn = index.connect(root=second)
    assert conn.execute("SELECT count(*) FROM notes").fetchone()[0] == 0
    assert index.search(conn, "needle", "proj-a", all_projects=True) == []


def test_scan_separates_valid_notes_from_skipped_files(brain):
    add(brain, "good", "body")
    (brain / "proj-a" / "Welcome.md").write_text("no frontmatter")
    notes, skipped = index.scan(brain)
    assert len(notes) == 1 and [p.name for p, _ in skipped] == ["Welcome.md"]


def test_reindex_holds_an_exclusive_lock_and_reports_busy(brain, idx, monkeypatch):
    monkeypatch.setattr(index, "BUSY_TIMEOUT_MS", 100)
    idx.parent.mkdir(parents=True)
    (idx.parent / (idx.name + ".lock")).write_text("")
    with pytest.raises(index.IndexBusy):
        index.reindex(brain, idx)
    assert (idx.parent / (idx.name + ".lock")).exists()


def test_stale_lock_is_taken_over(brain, idx, monkeypatch):
    import os
    idx.parent.mkdir(parents=True)
    lock = idx.parent / (idx.name + ".lock")
    lock.write_text("")
    os.utime(lock, (0, 0))
    index.reindex(brain, idx)
    assert not lock.exists()


def test_failed_rebuild_cleans_tmp_files_and_lock(brain, idx, monkeypatch):
    add(brain, "good", "body")

    def boom(*a, **k):
        raise RuntimeError("swap failed")

    monkeypatch.setattr(index.os, "replace", boom)
    with pytest.raises(RuntimeError):
        index.reindex(brain, idx)
    assert list(idx.parent.iterdir()) == []


def test_write_through_waits_for_a_running_rebuild(brain, idx, monkeypatch):
    note = add(brain, "title", "body")
    index.reindex(brain, idx)
    monkeypatch.setattr(index, "BUSY_TIMEOUT_MS", 100)
    (idx.parent / (idx.name + ".lock")).write_text("")
    with pytest.raises(index.IndexBusy):
        index.upsert(note, next(fs.note_files(brain)), idx)


def test_concurrent_rebuilds_all_succeed(brain, idx):
    import threading

    for i in range(20):
        add(brain, f"n{i}", f"body {i}")
    errors = []

    def run():
        try:
            index.reindex(brain, idx)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert index.connect(idx, root=brain).execute("SELECT count(*) FROM notes").fetchone()[0] == 20


def test_a_rebuild_that_lost_its_lock_aborts_and_leaves_the_new_owners_lock(brain, idx, monkeypatch):
    add(brain, "good", "body")
    index.reindex(brain, idx)
    before = idx.stat().st_mtime_ns
    lock = idx.parent / (idx.name + ".lock")
    real_scan = index.scan

    def taken_over(root):
        lock.write_text("someone-else")
        return real_scan(root)

    monkeypatch.setattr(index, "scan", taken_over)
    with pytest.raises(index.IndexBusy):
        index.reindex(brain, idx)
    assert lock.read_text() == "someone-else"
    assert idx.stat().st_mtime_ns == before


def test_a_finished_rebuild_removes_its_own_lock(brain, idx):
    index.reindex(brain, idx)
    assert not (idx.parent / (idx.name + ".lock")).exists()


def test_a_stale_lock_does_not_stop_write_through(brain, idx, monkeypatch):
    import os
    monkeypatch.setattr(index, "BUSY_TIMEOUT_MS", 100)
    add(brain, "seed", "body")
    index.reindex(brain, idx)
    lock = idx.parent / (idx.name + ".lock")
    lock.write_text("dead-rebuild")
    os.utime(lock, (0, 0))
    note = add(brain, "later", "needle later")
    index.upsert(note, next(brain.rglob("*later*.md")), idx)
    assert [h.title for h in index.search(index.connect(idx), "needle", "proj-a")] == ["later"]


def test_a_fresh_lock_still_makes_write_through_wait_and_report_busy(brain, idx, monkeypatch):
    monkeypatch.setattr(index, "BUSY_TIMEOUT_MS", 100)
    index.reindex(brain, idx)
    (idx.parent / (idx.name + ".lock")).write_text("live-rebuild")
    note = add(brain, "later", "needle later")
    with pytest.raises(index.IndexBusy):
        index.upsert(note, next(brain.rglob("*later*.md")), idx)
