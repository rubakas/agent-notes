"""Credential guard: a file written on the line and then used on the same line (#92).

Only strings are passed to the guard functions; nothing is opened.
"""
import pytest

from agent_notes.commands.hook import evaluate_credential_access


def decision(cmd):
    result = evaluate_credential_access("Bash", {"command": cmd})
    if result is None:
        return "allow"
    return result["hookSpecificOutput"]["permissionDecision"]


def heredoc(name, body, rest):
    return f"cat > {name} <<'E'\n{body}\nE\n{rest}"


DENY = [
    heredoc("x.mjs", "import fs from 'fs'; console.log(fs.readFileSync('.env','utf8'))", "node x.mjs"),
    heredoc("x.py", "print(open('.env').read())", "cp x.py y.py; python3 y.py"),
    heredoc("x.py", "print(open('.env').read())", "mv x.py y.py && python3 y.py"),
    heredoc("l", ".env", "tar -cOf - -T l"),
    heredoc("l", ".env", "tar -cOf - -Tl"),
    heredoc("l", ".env", "rsync --files-from=l . /tmp/o && cat /tmp/o/*"),
    heredoc("p.sed", "r .env", "sed -f p.sed /dev/null"),
    "printf '.env\\0' > l; sort --files0-from=l",
]

ALLOW = [
    heredoc("f.rb", "puts 1", "sed -i '' 's/1/2/' f.rb"),
    heredoc("f.ts", "const k = cfg.credentials", "git add f.ts && git diff --cached --stat"),
]


@pytest.mark.parametrize("cmd", DENY)
def test_written_then_used_is_denied(cmd):
    assert decision(cmd) == "deny"


@pytest.mark.parametrize("cmd", ALLOW)
def test_written_then_handled_is_allowed(cmd):
    assert decision(cmd) == "allow"
