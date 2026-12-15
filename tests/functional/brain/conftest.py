import io
import subprocess
import sys
import traceback
from types import SimpleNamespace

import pytest


@pytest.fixture
def brain_env(brain_env, monkeypatch, capsys):
    """The root `brain_env`, with two ways to run `agent-notes <args>` inside it.

    `cli(*args, stdin="", cwd=None)` calls `agent_notes.cli.main()` in this process: the same
    argument parsing and dispatch, without a new interpreter. `process(...)` is the real
    subprocess, for the tests that are about the process itself (exit status of a crashed or
    malformed run, the installed command line). Both return `returncode`, `stdout`, `stderr`."""
    from agent_notes import cli as agent_notes_cli

    def cli(*args, stdin="", cwd=None):
        monkeypatch.chdir(cwd or brain_env.repo)
        monkeypatch.setattr(sys, "argv", ["agent-notes", *args])
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        capsys.readouterr()
        code = 0
        try:
            agent_notes_cli.main()
        except SystemExit as exit_:
            code = exit_.code if isinstance(exit_.code, int) else (0 if exit_.code is None else 1)
        except Exception:
            code = 1
            sys.stderr.write(traceback.format_exc())
        out, err = capsys.readouterr()
        return SimpleNamespace(returncode=code, stdout=out, stderr=err)

    def process(*args, stdin="", cwd=None):
        return subprocess.run([sys.executable, "-m", "agent_notes", *args], input=stdin,
                              capture_output=True, text=True, env=brain_env.env,
                              cwd=cwd or brain_env.repo)

    brain_env.cli = cli
    brain_env.process = process
    return brain_env
