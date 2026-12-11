import subprocess
import sys

from agent_notes.brain import index, note as notemod

WORKERS = 4
PER_WORKER = 50

WORKER = """
import io, sys
from argparse import Namespace
from agent_notes.commands import brain as cmd

cmd.project_slug = lambda cwd: "load-test"  # the writers act as that project, so nothing is held
worker = sys.argv[1]
for i in range({per}):
    sys.stdin = io.StringIO(f"body of worker {{worker}} note {{i}}")
    rc = cmd.brain(Namespace(action="add", title=f"note {{worker}}-{{i}}", type="context", scope="project",
                             source="agent", project="load-test", session="", description="", body_file="-"))
    assert rc == 0, rc
""".format(per=PER_WORKER)


def test_four_writers_lose_no_note(brain_env):
    procs = [subprocess.Popen([sys.executable, "-c", WORKER, str(n)], env=brain_env.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for n in range(WORKERS)]
    results = [(p.wait(timeout=300), p.stderr.read()) for p in procs]
    assert all(rc == 0 for rc, _ in results), results

    folder = brain_env.root / "load-test"
    files = sorted(folder.glob("*.md"))
    assert len(files) == WORKERS * PER_WORKER
    assert not [p for p in folder.iterdir() if p.suffix != ".md"], "temp files left behind"
    titles = {notemod.parse(f.read_text()).title for f in files}
    assert len(titles) == WORKERS * PER_WORKER

    conn = index.connect(root=brain_env.root)
    assert conn.execute("SELECT count(*) FROM notes").fetchone()[0] == WORKERS * PER_WORKER
    conn.close()

    count, skipped = index.reindex(brain_env.root)
    assert (count, skipped) == (WORKERS * PER_WORKER, [])
    conn = index.connect()
    assert len(index.search(conn, "worker", "load-test", limit=20)) == 20
