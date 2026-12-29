"""Credential guard: everyday commands that the bypass fixes must not block (#92).

Only strings are passed to the guard functions; nothing is opened.
"""
import pytest

from agent_notes.commands.hook import evaluate_credential_access


def decision(tool, inp, mode=None):
    result = evaluate_credential_access(tool, inp, mode)
    if result is None:
        return "allow"
    return result["hookSpecificOutput"]["permissionDecision"]


def bash(cmd):
    return {"command": cmd}


ALLOW = [
    # text bash never expands as a glob
    "grep -o '[a-z]*' f.txt",
    "grep -rn '<task-id>[A-Za-z0-9_-]*</task-id>' src",
    "sed -n 's/[a-z_]*//p' f.txt",
    "case $x in *[!0-9.]*) echo bad;; esac",
    "X='*[0-9]*'; echo done",
    "X=*[0-9]* true",
    "du -sh * .[a-z]*",
    "cat *.json",
    "cat *.y*ml",
    "cat *en*",
    "ls *.pem",
    "awk '/x*/ {print}' f.txt",
    # code that mentions credentials is not a file
    "python3 - <<'EOF'\nx = 'credentials'\nprint('.key', 'secret')\nEOF",
    "ruby -e 'Rails.application.credentials.dig(:x)'",
    "cat > config.rb <<'EOF'\nRails.application.credentials.dig(:x)\nEOF",
    # redirects that do not write a file
    "ls -la .env* 2>/dev/null",
    "ls .env 2>&1",
    "ls .env 2>err.txt",
    "ls .env >/dev/null",
    "ls .env &>/dev/null",
    # listings that are only filtered or counted
    "ls .env* 2>/dev/null | head",
    "ls config/credentials* 2>/dev/null | head -2",
    "find . -name '.env' | wc -l",
    # a dollar sign before a closing quote is a regex anchor, not $'...' quoting
    "ls | grep -v -E '\\.env$' | head -40",
    "git ls-files | grep -iE '\\.pem|\\.key$' | head",
    "sed -e 's/<%= Rails.application.credentials.dig(:x) %>/y/' f.rb",
    "grep -E '[0-9]{1,3}|x' log.txt | cut -c1-20; git ls-files config/secrets.yml",
    # a quoted redirect character is text
    "grep '>' README.md",
    "grep 'a>b' src",
    "grep -n \"<div>\" index.html",
    # heredocs written to files by a sink
    "cat >> notes.md <<'EOF'\nrotate credentials, then .env\nEOF",
    "cd app && . \"$NVM_DIR/nvm.sh\" && cat > f.ts <<'TS'\nconst k = '.env'\nTS",
    "mkdir -p src && cat > src/a.md <<'EOF'\nremember .env\nEOF",
]

DENY = [
    "cat .env*",
    "cat *.{pem,key}",
    "cat .env[.]local",
    "for f in secrets*; do cat $f; done",
    "cat ~/.ssh/id_*",
    "cat secrets.staging",
    'echo "$(cat secrets.production)"',
    "cat app.keystore",
    "grep '>' x .env",
    "ls .env | while read f; do cat \"$f\"; done",
    "ls .env | tee list.txt",
    "sed 'r api_token.txt' /dev/null",
    "echo $'a\\'' ; cat .env",
    "grep x < .env",
    "ls .env > out.txt",
    "ls .env 1>out.txt",
    "echo 'cat .env' > x.sh; . ./x.sh",
    "echo 'cat .env' > x.sh; source x.sh",
    "echo 'cat .env' > x.sh; ./x.sh",
    ". /dev/stdin <<'E'\ncat .env\nE",
    "source /dev/stdin <<< 'cat .env'",
]


@pytest.mark.parametrize("cmd", ALLOW)
def test_everyday_command_is_allowed(cmd):
    assert decision("Bash", bash(cmd)) == "allow"


@pytest.mark.parametrize("cmd", DENY)
def test_exposure_is_denied(cmd):
    assert decision("Bash", bash(cmd)) == "deny"


@pytest.mark.parametrize("glob,expected", [
    ("*.json", "allow"),
    ("[a-z]*", "allow"),
    (".env*", "deny"),
    ("*.{pem,key}", "deny"),
])
def test_grep_tool_glob_needs_a_marker(glob, expected):
    inp = {"pattern": "x", "path": "/home/u/proj", "glob": glob}
    assert decision("Grep", inp) == expected
