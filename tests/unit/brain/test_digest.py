import time

from agent_notes.brain import digest, fs, index, note as n


def run_digest(brain_env, path, session_id="sess-1"):
    return digest.write_digest(brain_env.root, session_id, path, brain_env.repo)


def test_parse_extracts_prompts_outcomes_files_and_commands(transcript_lines):
    t = transcript_lines
    parsed = digest.parse_transcript([
        t.user("Add a retry to the fetcher"),
        t.assistant("Looking", tools=[("Read", {"file_path": "/r/a.py"})]),
        t.tool_result(),
        t.assistant("Done: retry added", tools=[("Edit", {"file_path": "/r/fetch.py"}),
                                                ("Write", {"file_path": "/r/new.py"}),
                                                ("Bash", {"command": "pytest   -q"})]),
        t.user("now document it", blocks=True),
        t.assistant("Docs written", tools=[("MultiEdit", {"file_path": "/r/fetch.py"})]),
    ])
    assert parsed.prompts == ["Add a retry to the fetcher", "now document it"]
    assert parsed.outcomes == ["Done: retry added", "Docs written"]
    assert parsed.files == ["/r/fetch.py", "/r/new.py"]
    assert parsed.commands == ["pytest -q"]


def test_tool_results_and_injected_text_are_not_prompts(transcript_lines):
    t = transcript_lines
    parsed = digest.parse_transcript([
        t.user("<system-reminder>ignore me</system-reminder>"),
        t.tool_result("secret output"),
        t.user("real prompt"),
    ])
    assert parsed.prompts == ["real prompt"]


def test_task_notifications_are_neither_prompts_nor_the_title(brain_env, transcript_lines):
    t = transcript_lines
    lines = [
        t.user("<task-notification>\n<task-id>b1</task-id> finished</task-notification>"),
        t.user("Fix the flaky test"),
    ]
    assert digest.parse_transcript(lines).prompts == ["Fix the flaky test"]
    out = run_digest(brain_env, t.write(brain_env.repo.parent / "t.jsonl", lines))
    note = n.parse(out.read_text())
    assert note.title == "Fix the flaky test"
    assert "task-notification" not in note.body


def test_caps_hold_on_large_session(transcript_lines):
    t = transcript_lines
    lines = []
    for i in range(50):
        lines.append(t.user(f"prompt {i} " + "x" * 500))
        lines.append(t.assistant("answer " + "y" * 900, tools=[
            ("Edit", {"file_path": f"/r/f{i}-{j}.py"}) for j in range(2)
        ] + [("Bash", {"command": f"cmd-{i}-{j} " + "z" * 200}) for j in range(2)]))
    parsed = digest.parse_transcript(lines)
    assert len(parsed.prompts) == 20 and all(len(p) <= 300 for p in parsed.prompts)
    assert len(parsed.outcomes) == 20 and all(len(o) <= 400 for o in parsed.outcomes)
    assert len(parsed.files) == 50
    assert len(parsed.commands) == 30 and all(len(c) <= 120 for c in parsed.commands)
    assert len(digest.render_body(parsed, truncated=False)) <= digest.BODY_CAP


def test_mixed_and_invalid_lines_are_skipped(transcript_lines):
    t = transcript_lines
    parsed = digest.parse_transcript([
        "not json at all", "", "[1, 2]", '{"message": "oops"}', '{"message": {"role": "user", "content": 7}}',
        '{"message": {"role": "assistant", "content": [{"type": "hologram", "x": 1}, 5, "str"]}}',
        '{"message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Edit", "input": "bad"}]}}',
        t.user("the only real prompt"),
        t.assistant("fine", tools=[("Edit", {"file_path": 3}), ("Edit", {"file_path": "/r/ok.py"})]),
    ])
    assert parsed.prompts == ["the only real prompt"]
    assert parsed.files == ["/r/ok.py"]


def test_no_user_prompt_writes_no_note(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [t.assistant("hi"), "garbage"])
    assert run_digest(brain_env, path) is None
    assert not brain_env.root.exists()


def test_missing_transcript_writes_nothing(brain_env, tmp_path):
    assert run_digest(brain_env, tmp_path / "absent.jsonl") is None


def test_session_note_layout_and_schema(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [
        t.user("Fix the flaky test"), t.assistant("Fixed", tools=[("Edit", {"file_path": "/r/x.py"})]),
    ])
    out = run_digest(brain_env, path, "sess-1")
    assert out == brain_env.root / brain_env.slug / "session-sess-1.md"
    note = n.parse(out.read_text())
    assert (note.type, note.source, note.scope, note.session) == ("session", "agent", "project", "sess-1")
    assert note.title == "Fix the flaky test"
    assert "## Files edited" in note.body and "/r/x.py" in note.body


def test_rerun_replaces_note_keeps_created_and_sets_updated(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [t.user("first"), t.assistant("a")])
    first = n.parse(run_digest(brain_env, path).read_text())
    t.write(path, [t.user("first"), t.assistant("a"), t.user("second"), t.assistant("b")])
    out = run_digest(brain_env, path)
    second = n.parse(out.read_text())
    assert (second.id, second.created) == (first.id, first.created)
    assert second.updated and "second" in second.body
    assert len(list(out.parent.glob("session-*.md"))) == 1
    conn = index.connect()
    assert conn.execute("SELECT count(*) FROM notes").fetchone()[0] == 1


def test_digest_is_named_after_the_session_id_and_reads_the_given_transcript(brain_env, transcript_lines):
    t = transcript_lines
    older = t.write(brain_env.repo.parent / "proj" / "aaa-old.jsonl", [t.user("old session work"), t.assistant("x")])
    t.write(brain_env.repo.parent / "proj" / "zzz-new.jsonl", [t.user("newer other session"), t.assistant("y")])
    out = run_digest(brain_env, older, "aaa-old")
    assert out.name == "session-aaa-old.md"
    assert "old session work" in out.read_text()
    assert not list(out.parent.glob("session-zzz*"))


def test_secrets_in_transcript_are_redacted(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [
        t.user("deploy with password: hunter-fake-2 now"), t.assistant("ok"),
    ])
    note = n.parse(run_digest(brain_env, path).read_text())
    assert "hunter-fake-2" not in note.body and "hunter-fake-2" not in note.title
    assert note.redactions == 1


def test_read_tail_limits_bytes(tmp_path):
    path = tmp_path / "big.jsonl"
    path.write_text("\n".join(f"line{i:05d}" for i in range(1000)) + "\n")
    lines, truncated = digest.read_tail(path, limit=100)
    assert truncated and len(lines) < 12
    assert lines[-1] == "line00999"
    assert all(len(line) == 9 for line in lines)
    assert digest.read_tail(path, limit=10**9)[1] is False


def test_large_transcript_is_digested_fast_from_the_tail(brain_env, transcript_lines):
    t = transcript_lines
    path = brain_env.repo.parent / "huge.jsonl"
    filler = t.assistant("w" * 900, tools=[("Bash", {"command": "echo " + "q" * 200})])
    with open(path, "w") as fh:
        fh.write(t.user("head prompt outside the window") + "\n")
        written = 0
        while written < 50 * 1024 * 1024:
            fh.write(filler + "\n")
            written += len(filler) + 1
        fh.write(t.user("tail prompt inside the window") + "\n" + t.assistant("end") + "\n")
    start = time.perf_counter()
    out = run_digest(brain_env, path, "big-1")
    elapsed = time.perf_counter() - start
    assert elapsed <= 5, elapsed
    note = n.parse(out.read_text())
    assert "head prompt" not in note.body and "tail prompt" in note.body
    assert note.title == "Session big-1"
    assert "## Notes" in note.body
    print(f"digest of 50 MB transcript: {elapsed:.2f}s")


def test_secret_cut_by_the_prompt_cap_is_still_redacted(transcript_lines):
    t = transcript_lines
    key = "sk-" + "q" * 30
    parsed = digest.parse_transcript([t.user("a" * 285 + " " + key), t.assistant("ok " * 200 + key)])
    assert "sk-" not in parsed.prompts[0]
    assert "sk-q" not in parsed.outcomes[0]
    assert parsed.redactions == 2


def test_long_prompts_cannot_erase_the_other_sections(transcript_lines):
    t = transcript_lines
    lines = []
    for i in range(20):
        lines.append(t.user(f"prompt {i} " + "p" * 400))
        lines.append(t.assistant(f"outcome {i} " + "o" * 380, tools=[
            ("Edit", {"file_path": f"/r/file{i}.py"}), ("Bash", {"command": f"run-{i} " + "c" * 100})]))
    parsed = digest.parse_transcript(lines)
    body = digest.render_body(parsed, truncated=True)
    for heading in ("## Prompts", "## Outcomes", "## Files edited", "## Commands run", "## Notes"):
        assert heading in body, heading
    assert len(body) <= digest.BODY_CAP
    assert "/r/file0.py" in body


def test_unused_section_budget_flows_to_later_sections(transcript_lines):
    t = transcript_lines
    lines = [t.user("only prompt")] + [
        t.assistant("x", tools=[("Bash", {"command": f"cmd-{i} " + "z" * 100}) for i in range(30)])]
    body = digest.render_body(digest.parse_transcript(lines), truncated=False)
    assert body.count("- `cmd-") > 1100 // 110


def test_u2028_inside_a_json_string_does_not_split_the_line(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [
        t.user("first half \u2028 second half of one prompt"), t.assistant("answer")])
    path.write_text(path.read_text(encoding="utf-8").replace("\\u2028", "\u2028"), encoding="utf-8")
    lines, _ = digest.read_tail(path)
    assert len(lines) == 2
    assert digest.parse_transcript(lines).prompts == ["first half second half of one prompt"]


def test_assignments_are_redacted_wherever_they_sit_in_the_text(brain_env, transcript_lines):
    t = transcript_lines
    path = t.write(brain_env.repo.parent / "t.jsonl", [
        t.user("please debug: the server reads A_TOKEN=fake-val-1 at start\nDB_PASSWORD=fake-val-2\nPLAIN=ok\n"
               "export A=1 B_SECRET_KEY=fake-val-3"),
        t.assistant("done", tools=[("Bash", {"command": "FOO_KEY=fake-val-4 ./run.sh\nnpm test"}),
                                   ("Bash", {"command": "export X=1 MY_TOKEN=fake-val-5 && go"})]),
    ])
    out = run_digest(brain_env, path)
    text = out.read_text()
    for number in range(1, 6):
        assert f"fake-val-{number}" not in text
    assert "PLAIN=ok" in text and "A_TOKEN=[REDACTED:env-assignment]" in text
    assert n.parse(text).redactions >= 5


def test_a_multi_line_paste_is_redacted_line_by_line():
    parsed = digest.parse_transcript([
        '{"message": {"role": "user", "content": "SECRET_ONE=fake-a\\nTOKEN_TWO=fake-b\\nNAME=fine"}}'])
    assert "fake-" not in parsed.prompts[0] and "NAME=fine" in parsed.prompts[0]
