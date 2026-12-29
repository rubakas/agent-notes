"""Credential guard: holes from the last security round of #92.

Only strings are passed to the guard functions; nothing is opened.
"""
import pytest

from agent_notes.commands.hook import evaluate_credential_access
from agent_notes.services.sensitive_paths import glob_credential_match


def decision(tool, inp, mode=None):
    result = evaluate_credential_access(tool, inp, mode)
    if result is None:
        return "allow"
    return result["hookSpecificOutput"]["permissionDecision"]


def bash(cmd):
    return {"command": cmd}


DENY = [
    # 1. a redirect attached inside a token
    "grep .</home/u/proj/.env",
    "grep -e.</home/u/proj/.env",
    "rg .<.env",
    "jq -R .<api_token.txt",
    "gh issue comment 1 --body-file - -t x<.env",
    "cat <.env*",
    "cat x>/dev/null <.env",
    # 2. a compound command piped to a consumer
    'for d in .; do find "$d" -name .env; done | while read f; do cat "$f"; done',
    '( find . -name .env ) 2>/dev/null | while read f; do cat "$f"; done',
    'if true; then ls .env; fi | while read f; do cat "$f"; done',
    "exec > >(xargs cat); find . -name .env",
    # 3. a name passed through a file or a here-string, then used
    'echo .env > l; while read f; do cat "$f"; done < l',
    'read f <<<.env; cat "$f"',
    'mapfile -t a <<<.env; cat "${a[0]}"',
    "find . -name .env | head -1 > l; tar -cOf - -T l",
    # 4. a script written on the line, then run on the line
    "cat > x.py <<'E'\nprint(open('.env').read())\nE\npython3 x.py",
    "cat > x.mjs <<'E'\nreadFileSync('.env')\nE\nnode x.mjs",
    "cat > x.rb <<'E'\nFile.read('.env')\nE\nruby x.rb",
    "cat > x.pl <<'E'\nopen(F, '.env');\nE\nperl x.pl",
    "cat > x.mk <<'E'\nall:\n\tcat .env\nE\nmake -f x.mk",
    "cat > x.awk <<'E'\nBEGIN { getline l < \".env\" }\nE\nawk -f x.awk",
    "echo 'cat .env' > x; PATH=.:$PATH x",
    "tee x.sh <<'E'\ncat .env\nE\nbash x.sh",
    # 5. $[ arithmetic
    "echo $[1<<x ]\ncat .env\nx",
    # 6. globs that a program expands itself
    "find . -name '.env*' -exec cat {} +",
    "find . -name '.env*' | xargs cat",
    "grep -r '' . --include='.env*'",
    "rg -uu '' -g '.env*'",
    "git grep --no-index '' -- '.env*'",
    "find /home/u -name 'id_rsa*' -exec cat {} +",
    "bash -c 'cat .env*'",
    "sh -c \"bash -c 'cat .env*'\"",
    "eval 'cat .env*'",
    # 7. inert sinks that read files
    "find . -name .env -print0 | sort --files0-from=-",
    "ls .env | wc --files0-from=-",
    "ls .env | sort --compress-program=sh",
]

ALLOW = [
    "ls 2>&1",
    "echo hi >&2",
    "true &>/dev/null",
    "grep -n x file.txt 2>&1 | head",
    "ls .env* 2>/dev/null | head",
    "find . -name '*.json'",
    "rg -g '*.ts' x",
    "grep -r x . --include='*.rb'",
    "git grep -n x -- '*.rb'",
    "bash -c 'echo hi'",
    "cat > a.md <<'E'\nrotate .env\nE\nwc -l other.md",
    "cat .en*",
    "cat cred*",
    "for d in .; do ls \"$d\"; done",
    "for d in a b; do echo $d; done | sort",
]


@pytest.mark.parametrize("cmd", DENY)
def test_bash_is_denied(cmd):
    assert decision("Bash", bash(cmd)) == "deny"


@pytest.mark.parametrize("cmd", ALLOW)
def test_bash_is_allowed(cmd):
    assert decision("Bash", bash(cmd)) == "allow"


# 8. the Grep tool glob given as a list
@pytest.mark.parametrize("glob", ["*.md .env*", "*.md,.env*", "*.{md,txt} .env*", "*.pem, *.md"])
def test_grep_tool_glob_list_is_denied(glob):
    inp = {"pattern": ".", "glob": glob, "output_mode": "content"}
    assert decision("Grep", inp) == "deny"


@pytest.mark.parametrize("glob", ["*.md *.txt", "*.{md,txt}", "*.rb,*.py"])
def test_grep_tool_glob_list_is_allowed(glob):
    assert decision("Grep", {"pattern": ".", "glob": glob}) == "allow"


# 9. the glob caps fail closed
def test_long_glob_with_marker_matches():
    assert glob_credential_match(".env" + "x" * 600 + "*") is not None


def test_long_path_with_short_glob_is_judged_by_its_base():
    assert glob_credential_match("/" + "d/" * 400 + ".env*") is not None


def test_many_expansions_with_marker_match():
    assert glob_credential_match("{a,b}" * 8 + ".env*") is not None


def test_many_expansions_without_marker_do_not_match():
    assert glob_credential_match("{a,b}" * 8 + "*.txt") is None
