"""Credential guard: false blocks, per-command gaps, ask mode and messages (#92).

Only strings are passed to the guard functions; nothing is opened.
"""
import pytest

from agent_notes.commands.hook import evaluate_credential_access, is_credential_path


def _call(tool, inp, mode=None):
    # Two-argument form when no mode is given, as existing callers do.
    if mode is None:
        return evaluate_credential_access(tool, inp)
    return evaluate_credential_access(tool, inp, mode)


def decision(tool, inp, mode=None):
    result = _call(tool, inp, mode)
    if result is None:
        return "allow"
    return result["hookSpecificOutput"]["permissionDecision"]


def bash(cmd):
    return {"command": cmd}


def read(p):
    return {"file_path": p}


def reason(tool, inp, mode=None):
    result = _call(tool, inp, mode)
    assert result is not None
    return result["hookSpecificOutput"]["permissionDecisionReason"]


ALLOW_BASH = [
    "ruby -e 'puts user.token'",
    "jq '.usage.input_tokens' response.json",
    r"grep -rnE 'Rails\.env' app",
    r"grep -vE '\.env|node_modules' files.txt",
    "python3 -c \"print('== before token worked, attempts w/ status')\"",
    "git grep -n timeout -- app config ':!config/*.key'",
    "rsync -a --exclude .env src/ dst/",
    r"printf 'Rotate config/master.key after release\n' >> notes.md",
    "ruby -e 'HIDE = /token|password/i'",
    "git log --oneline -- config/master.key",
    "git check-ignore -v .env",
    'git commit -m "fix: token refresh and/or retry"',
    "cd app && test -f .env",
    "grep -rn process.env src",
    "grep -rn Rails.env app",
    "ls ~/.ssh",
    "test -f ~/.ssh/id_rsa",
]

ALLOW_HEREDOC = "cat > notes.md <<'E'\nRemember to rotate .env before release\nE"

ALLOW_READ = [
    "app/views/clients/_token.html.erb",
    "app/assets/design-tokens.css",
    "~/.ssh/id_ed25519.pub",
    "~/.ssh/known_hosts",
    "~/.ssh/config",
]

DENY_BASH = [
    # first word does not decide
    "ls && cat .env",
    "test -f .env && cat .env",
    "ls -la; cat config/master.key",
    # issue #92
    "cat id_rsa",
    "cd ~/.ssh && cat id_ed25519",
    "tar czf x.tgz ~/.ssh",
    "cp -r ~/.ssh /tmp/x",
    "find ~/.ssh -exec cat {} +",
    r"type C:\Users\u\.ssh\id_rsa",
    # must stay denied
    "grep -v '^#' .env",
    "grep -rn token config/credentials/",
    "git show HEAD:config/master.key",
    "git grep -n password -- config/master.key",
    "rg password -g '.env'",
    "cp .env /tmp/x",
    "base64 < certs/prod.pem",
    "cat notes.md .env",
    'echo "$(cat .env)"',
    "python3 -c \"print(open('.env').read())\"",
    # heredocs
    "python3 - <<'E'\nprint(open('.env').read())\nE",
    "cat > notes.md <<E\n$(cat .env)\nE",
    "cat <<E | sh\ncat .env\nE",
    # splitting and shell forms
    "ls\ncat .env",
    "ls \\\n&& cat .env",
    "{ ls; cat .env; }",
    "(ls; cat .env)",
    "ls & cat .env",
    "if test -f .env; then cat .env; fi",
    "ls .env | xargs cat",
    "find .env -print0 | xargs -0 cat",
    "echo .env | xargs cat",
    "xargs -a .env cat",
    "diff <(cat .env) x",
    # redirects
    "cat<.env",
    "<.env cat",
    "0<.env cat",
    'cat <<< "$(<.env)"',
    # quoting
    'cat ".e"nv',
    "cat .e'n'v",
    "ruby -e 'File.read \".env\"'",
    # evaluators and wrappers
    "eval 'cat .env'",
    'eval "$(echo cat .env)"',
    "echo 'cat .env' | sh",
    "printf '%s' \"$(cat .env)\"",
    "source .env",
    ". .env",
    "bash -c 'cat .env'",
    "env -i cat .env",
    "command cat .env",
    "timeout 5 cat .env",
    # grep, rg, sed, awk, jq
    "grep -rf .env /dev/null",
    "grep -e x -- .env",
    'grep -hr "" .env',
    "grep . .env",
    "rg -e foo .env",
    "sed -n p .env",
    "awk 1 .env",
    "awk 'BEGIN{while((getline l<\".env\")>0)print l}'",
    "jq . .env",
    # git
    "git log -p -- .env",
    "git log -u -- .env",
    "git log -c -- .env",
    "git log --cc -- .env",
    "git log --word-diff -- .env",
    "git status -v -- .env",
    "git check-ignore --stdin < .env",
    "git ls-files -o --exclude-from=.env",
    "git -c core.pager='cat .env' log -- x",
    "git show :.env",
    "git show :0:.env",
    # cd into a credential folder
    "cd ~/.aws && cat credentials",
    "cd ~/.ssh; cat deploy",
    # unparsable lines
    'cat ".env',
    'cat "tokens/list.json',
]

DENY_READ = [
    "~/.ssh/deploy.example",
    r"C:\Users\u\.ssh\id_rsa",
    "config/credentials.yml.erb",
    "config/secrets.json.erb",
    ".env.css",
    ".env.erb",
    "~/.npmrc",
    "~/.pypirc",
]

# Property cases: a heredoc/newline case cannot be joined with `;` meaningfully.
ALLOW_PROP = ALLOW_BASH
DENY_PROP = [c for c in DENY_BASH if "\n" not in c]


@pytest.mark.parametrize("cmd", ALLOW_BASH)
def test_bash_is_allowed(cmd):
    assert decision("Bash", bash(cmd)) == "allow"


def test_heredoc_prose_is_allowed():
    assert decision("Bash", bash(ALLOW_HEREDOC)) == "allow"


@pytest.mark.parametrize("path", ALLOW_READ)
def test_read_is_allowed(path):
    assert decision("Read", read(path)) == "allow"


@pytest.mark.parametrize("cmd", DENY_BASH)
def test_bash_is_denied(cmd):
    assert decision("Bash", bash(cmd)) == "deny"


@pytest.mark.parametrize("path", DENY_READ)
def test_read_is_denied(path):
    assert decision("Read", read(path)) == "deny"


@pytest.mark.parametrize("cmd", ALLOW_PROP)
@pytest.mark.parametrize("shape", ["ls; {}", "{}; ls"])
def test_allowed_stays_allowed_in_a_sequence(cmd, shape):
    assert decision("Bash", bash(shape.format(cmd))) == "allow"


@pytest.mark.parametrize("cmd", DENY_PROP)
@pytest.mark.parametrize("shape", ["ls; {}", "{}; ls"])
def test_denied_stays_denied_in_a_sequence(cmd, shape):
    assert decision("Bash", bash(shape.format(cmd))) == "deny"


# --- ask mode: keyword only in a folder name ---------------------------------

ASK_MODES = ["default", "acceptEdits", "plan", "auto"]
HARD_MODES = ["bypassPermissions", "dontAsk", None]

WEAK_CASES = [
    ("Read", read("src/design-tokens/colors.json")),
    ("Bash", bash("cat tokens/list.json")),
]

STRONG_CASES = [
    ("Read", read("notes/oauth_token.txt")),
    ("Bash", bash("cat data/service_credentials.csv")),
]


@pytest.mark.parametrize("mode", ASK_MODES)
@pytest.mark.parametrize("tool,inp", WEAK_CASES)
def test_weak_match_asks_in_interactive_modes(tool, inp, mode):
    assert decision(tool, inp, mode) == "ask"


@pytest.mark.parametrize("mode", HARD_MODES)
@pytest.mark.parametrize("tool,inp", WEAK_CASES)
def test_weak_match_denies_in_non_interactive_modes(tool, inp, mode):
    assert decision(tool, inp, mode) == "deny"


@pytest.mark.parametrize("mode", ASK_MODES + HARD_MODES)
@pytest.mark.parametrize("tool,inp", STRONG_CASES)
def test_strong_match_denies_in_every_mode(tool, inp, mode):
    assert decision(tool, inp, mode) == "deny"


@pytest.mark.parametrize("mode", ASK_MODES)
def test_unparsable_weak_name_denies_not_asks(mode):
    assert decision("Bash", bash('cat "tokens/list.json'), mode) == "deny"


def test_ask_result_has_hook_shape():
    result = evaluate_credential_access("Read", read("src/design-tokens/colors.json"), "default")
    out = result["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    assert out["permissionDecision"] == "ask"
    assert out["permissionDecisionReason"]


# --- messages -----------------------------------------------------------------

def test_bash_reason_names_match_and_rule():
    text = reason("Bash", bash("cat .env"))
    assert ".env" in text
    assert "dotenv" in text.lower()


def test_read_reason_names_the_file():
    assert "prod.pem" in reason("Read", read("certs/prod.pem"))


def test_reason_never_contains_assignment_value():
    text = reason("Bash", bash("API_TOKEN=abc123secretvalue cat .env"))
    assert "abc123secretvalue" not in text


# --- is_credential_path -------------------------------------------------------

@pytest.mark.parametrize("path", [
    r"C:\Users\u\.ssh\id_rsa",
    "~/.ssh",
    "/home/u/.aws",
    "~/.ssh/deploy.example",
])
def test_is_credential_path_true(path):
    assert is_credential_path(path) is True


@pytest.mark.parametrize("path", [
    r"Rails\.env",
    "app/views/x/_token.html.erb",
])
def test_is_credential_path_false(path):
    assert is_credential_path(path) is False
