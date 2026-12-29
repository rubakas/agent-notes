"""Credential guard: bypasses found by the audit and the review of #92.

Only strings are passed to the guard functions; nothing is opened.
"""
import io
import json
import time
from unittest.mock import patch

import pytest

from agent_notes.commands.hook import _guard_credentials, evaluate_credential_access, is_credential_path


def decision(tool, inp, mode=None):
    result = evaluate_credential_access(tool, inp, mode)
    if result is None:
        return "allow"
    return result["hookSpecificOutput"]["permissionDecision"]


def reason(tool, inp, mode=None):
    result = evaluate_credential_access(tool, inp, mode)
    assert result is not None
    return result["hookSpecificOutput"]["permissionDecisionReason"]


def bash(cmd):
    return {"command": cmd}


# --- A. shell parsing differences ------------------------------------------------

DENY_PARSING = [
    "ls # it's\ncat .env #'",
    "echo ok # don't\ncat .env # '",
    "ls # x \\\ncat .env",
    "echo $'a\\'' ; cat .env #'",
    "find . -name .env $'-exec' cat {} +",
    "cat <<'E'!\nE!\ncat .env\nE",
    "echo ${x:-<<'E'}\ncat .env\nE",
    "cat <<'E' |\nopen('.env')\nE\npython3",
    "cat <<'E' &&\nopen('.env')\nE\npython3",
    "cat <<'E' ||\nopen('.env')\nE\npython3",
    "cat <<'E' \\\n| python3\nopen('.env')\nE",
    "(find . -name .env) | xargs cat",
    "{ find . -name .env; } | xargs cat",
    "(ls .env) | wc",
    "{ ls .env; } | wc",
]

# --- B. exemption holes ----------------------------------------------------------

DENY_EXEMPTIONS = [
    "grep <.env ''",
    "<.env grep ''",
    "grep '' 0<.env",
    "grep x <>.env",
    "sed <api_token.txt p",
    "jq -R <api_token.txt .",
    "awk 1 <.env",
    'test -f .env && cat "$_"',
    "ls .env; cat $_",
    "ls .env; cat ${_}",
    "file -f .env",
    "file -m .env x",
    "file --files-from .env",
    "find . -files0-from .env",
    "find . -name .env > l; xargs cat < l",
    "ls .env > out.txt",
    "echo 'cat .env' > x.sh; chmod +x x.sh; ./x.sh",
    "cat > x.sh <<'E'\ncat .env\nE\n./x.sh",
    "echo 'cat .env' | tee x.sh; /tmp/x.sh",
    "env -S 'cat .env' ls",
    "env -i -S 'cat .env' ls",
    "env --split-string='cat .env' ls",
    'printf -v f .env; cat "$f"',
    "sed 'r api_token.txt' /dev/null",
    "sed -n 'w .env' x",
    "sed -e 'R api_token.txt' x",
    'ls(){ cat "$@"; }; ls .env',
    'function ls { cat "$@"; }; ls .env',
    "alias ls=cat; ls .env",
    "cat secrets.staging",
    "cat secrets.production",
    "cat app.keystore",
    "cat app.truststore",
    'cd .kamal && for n in A B; do echo "$n: $(grep -c "$n" secrets.staging)"; done',
    'for n in A B; do echo "$(cat secrets.production)"; done',
]

ALLOW_EXEMPTIONS = [
    "mkdir -p x && cd x && cat > probe.py <<'EOF'\nremember .env rotation\nEOF",
    "touch notes.md && cat > notes.md <<'E'\nrotate .env\nE",
    "ls *.pem",
    "cat *.txt",
    "cat *",
    "cat *.json",
    "grep -rn x --include=*.yml src",
    "file .env",
    "file -b README.md",
    "find . -name '.env'",
    "ls -la; (ls src)",
]

# --- C. coverage gaps ------------------------------------------------------------

DENY_GLOBS = [
    "cat .env*",
    "cat .env{,.local}",
    "cat *.{pem,key}",
    "cat id_*",
    "cat .envrc",
    "cat .env-prod",
    "cat ~/.ssh/id_rsa.bak",
]

DENY_CD = [
    "cd ~/.kube && cat config",
    "cd ~/.docker && cat config.json",
    "cd ~/.config/gh && cat hosts.yml",
]

DENY_READ_NAMES = [
    ".envrc",
    ".env-prod",
    "id_rsa.bak",
    "id_ed25519.old",
    ".env.sample.local",
    "/home/u/.kube/./config",
    "/home/u/.ssh/../.ssh/deploy",
    "~/.aws/./credentials",
]

ALLOW_READ_NAMES = [
    ".env.example",
    "id_rsa.pub",
    "~/.ssh/id_rsa.pub",
    "/home/u/.kube/../src/main.py",
]

GREP_TOOL_DENY = [
    {"pattern": "", "path": "/home/u/proj", "glob": ".env*", "output_mode": "content"},
    {"pattern": "", "path": "/home/u/proj", "glob": "*.{pem,key}", "output_mode": "content"},
    {"pattern": "", "path": "/home/u/.docker", "glob": "config.json", "output_mode": "content"},
    {"pattern": "", "path": "/home/u/.kube", "glob": "config", "output_mode": "content"},
    {"pattern": "", "path": "/home/u/.config/gh", "glob": "hosts.yml", "output_mode": "content"},
]

GREP_TOOL_ALLOW = [
    {"pattern": "x", "path": "/home/u/proj", "glob": "*.py"},
    {"pattern": "x", "path": "/home/u/proj", "glob": "*.txt"},
    {"pattern": "x", "path": "/home/u/proj"},
    {"pattern": "x", "glob": None, "path": None},
]


@pytest.mark.parametrize("cmd", DENY_PARSING + DENY_EXEMPTIONS + DENY_GLOBS + DENY_CD)
def test_bash_is_denied(cmd):
    assert decision("Bash", bash(cmd)) == "deny"


@pytest.mark.parametrize("cmd", ALLOW_EXEMPTIONS)
def test_bash_is_allowed(cmd):
    assert decision("Bash", bash(cmd)) == "allow"


@pytest.mark.parametrize("path", DENY_READ_NAMES)
def test_read_is_denied(path):
    assert decision("Read", {"file_path": path}) == "deny"


@pytest.mark.parametrize("path", ALLOW_READ_NAMES)
def test_read_is_allowed(path):
    assert decision("Read", {"file_path": path}) == "allow"


@pytest.mark.parametrize("inp", GREP_TOOL_DENY)
def test_grep_tool_is_denied(inp):
    assert decision("Grep", inp) == "deny"


@pytest.mark.parametrize("inp", GREP_TOOL_ALLOW)
def test_grep_tool_is_allowed(inp):
    assert decision("Grep", inp) == "allow"


# --- D. robustness ---------------------------------------------------------------

HOSTILE = [
    "$(" * 32000,
    "python3 -c \"" + '\\"' * 30000,
    "python3 -c '" + "\\'" * 30000,
    "cat " + "a" * 64000,
    "`" * 64000,
    "<<E\nE\n" * 10000,
    "cat " + "{,}" * 20000,
    "a=b " * 16000,
    "(" * 64000,
    ";" * 64000,
    "echo " + "'a' " * 15000,
    "cat <<E\n" + "$(" * 30000 + "\nE",
    "cat " + " ".join(f"a{i}.b" for i in range(6500)),
    "cat " + " ".join(f"d{i}/f.x" for i in range(6500)),
]


@pytest.mark.parametrize("cmd", HOSTILE, ids=[f"hostile-{i}" for i in range(len(HOSTILE))])
def test_hostile_input_is_fast(cmd):
    assert len(cmd) <= 65536
    # CPU time with a loose bound: quadratic parsing took tens of seconds here; CI runners are 2-3x slower than a laptop.
    start = time.process_time()
    evaluate_credential_access("Bash", bash(cmd))
    assert time.process_time() - start < 1.0


def test_over_long_command_is_denied():
    result = evaluate_credential_access("Bash", bash("echo " + "a" * 70000))
    assert result["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "too long to check" in result["hookSpecificOutput"]["permissionDecisionReason"]


def _run_handler(stdin_data):
    out = io.StringIO()
    with patch("sys.stdin", io.StringIO(stdin_data)), patch("sys.stdout", out), patch("sys.stderr", io.StringIO()):
        _guard_credentials()
    return out.getvalue()


@pytest.mark.parametrize("raw", ["[]", '"x"', "7", "null"])
def test_non_object_payload_is_denied(raw):
    data = json.loads(_run_handler(raw))
    assert data["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_permission_mode_arrives_through_stdin():
    payload = json.dumps({
        "tool_name": "Read",
        "tool_input": {"file_path": "src/design-tokens/colors.json"},
        "permission_mode": "default",
    })
    assert json.loads(_run_handler(payload))["hookSpecificOutput"]["permissionDecision"] == "ask"
    payload = json.dumps({"tool_name": "Read", "tool_input": {"file_path": "src/design-tokens/colors.json"}})
    assert json.loads(_run_handler(payload))["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_unknown_permission_mode_denies():
    inp = {"file_path": "src/design-tokens/colors.json"}
    assert decision("Read", inp, "somethingNew") == "deny"


# values never appear in reasons

@pytest.mark.parametrize("cmd", [
    "K=/tmp/abc123secretvalue.pem cat x",
    "K=a:b/abc123secretvalue.key true",
    "K='x y/abc123secretvalue.pem' true",
    "cat K=abc123secretvalue.pem",
    "tool --out=abc123secretvalue.key",
])
def test_reason_never_contains_assignment_value(cmd):
    assert "abc123secretvalue" not in reason("Bash", bash(cmd))


# is_credential_path stays strict about Windows separators

@pytest.mark.parametrize("path", [
    r"~\.aws\credentials",
    r"..\.env",
    r"C:\Users\u\.ssh\id_rsa",
    r"home\u\.aws\credentials",
])
def test_is_credential_path_windows_forms(path):
    assert is_credential_path(path) is True


def test_unparsable_line_with_windows_path_denies_in_ask_mode():
    cmd = "type C:\\Users\\u\\tokens\\list.json \"x"
    assert decision("Bash", bash(cmd), "default") == "deny"


# --- reviewer's untested branches ------------------------------------------------

@pytest.mark.parametrize("cmd,expected", [
    ("grep --unknown-opt x .env", "deny"),
    ("grep --unknown-opt x README.md", "allow"),
    ("grep -f patterns.txt src", "allow"),
    ("grep -f .env src", "deny"),
    ("gh issue create --title 'fix .env handling' --body 'see config/master.key'", "allow"),
    ("gh issue create --body-file .env", "deny"),
    ("git commit -am 'rotate .env'", "allow"),
    ("git commit -am x .env", "deny"),
    ("perl -E 'say 1' .env", "deny"),
    ("python3 -E x.py .env", "deny"),
])
def test_reviewer_branches(cmd, expected):
    assert decision("Bash", bash(cmd)) == expected
