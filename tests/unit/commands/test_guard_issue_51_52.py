"""Regression matrix for issues #51 (missed secrets) and #52 (false positives).

Only path strings are passed to the guard functions; nothing is opened.
"""
import pytest

from agent_notes.commands.hook import (
    _bash_reads_credential,
    evaluate_credential_access,
    is_credential_path,
)

DENY_PATHS_51 = [
    "~/.ssh/id_ed25519",
    "~/.ssh/id_rsa",
    "~/.ssh/id_ecdsa_sk",
    "~/.ssh/git_signing",
    "/home/u/.ssh/deploy",
    "/etc/ssh/ssh_host_ed25519_key",
    "backup/etc/ssh/ssh_host_rsa_key",
    "backup/id_rsa",
    "~/keys/server.ppk",
    "~/.aws/credentials",
    "~/.git-credentials",
    "~/.netrc",
    "~/.pgpass",
    "~/.docker/config.json",
    "~/.kube/config",
    "~/.config/gh/hosts.yml",
    "backup/home/u/.aws/credentials",
    "config/secrets/prod.yml",
    "deploy/tokens/github.txt",
]

ALLOW_PATHS_51 = [
    "~/.ssh/id_ed25519.pub",
    "~/.ssh/config",
    "~/.ssh/known_hosts",
    "~/.ssh/known_hosts.old",
    "~/.ssh/authorized_keys",
    "~/.ssh/allowed_signers",
    "src/tokenizer.py",
    "PasswordResetToken.tsx",
]

DENY_COMMANDS_51 = [
    "cat ~/.ssh/id_ed25519",
    "cp ~/.ssh/id_rsa /tmp/x",
]

ALLOW_COMMANDS_51 = [
    "ls -la ~/.ssh",
    "ssh-keygen -lf ~/.ssh/id_ed25519.pub",
]


@pytest.mark.parametrize("path", DENY_PATHS_51)
def test_51_path_is_denied(path):
    assert is_credential_path(path)
    assert evaluate_credential_access("Read", {"file_path": path}) is not None


@pytest.mark.parametrize("path", ALLOW_PATHS_51)
def test_51_path_is_allowed(path):
    assert not is_credential_path(path)
    assert evaluate_credential_access("Read", {"file_path": path}) is None


@pytest.mark.parametrize("command", DENY_COMMANDS_51)
def test_51_command_is_denied(command):
    assert _bash_reads_credential(command)


@pytest.mark.parametrize("command", ALLOW_COMMANDS_51)
def test_51_command_is_allowed(command):
    assert not _bash_reads_credential(command)


@pytest.mark.parametrize("path", ["config/credentials/prod.yml", "a/apikeys/x.txt"])
def test_51_plural_keywords_match(path):
    assert is_credential_path(path)


ALLOW_COMMANDS_52 = [
    """python -I -c 'from agent_notes.commands.hook._guard import _is_credential_path; print(_is_credential_path("/tmp/x"))'""",
    """python -I -c 'import agent_notes.commands.hook._guard as g; print(g._is_credential_path)'""",
    """gh api user/keys --jq '.[] | "\\(.id)\\t\\(.key)"'""",
    """gh api user/keys --jq '.[] | .id'""",
    "echo '- [Notes](github-access-token-only.md)' >> MEMORY.md",
    "grep -rn 'rotate' docs/token-rotation.md",
]

DENY_COMMANDS_52 = [
    "bash -c 'cat ~/.env'",
    """python -c "print(open('/home/u/.env').read())\"""",
    'cat "/home/u/my docs/.env"',
    "sh -c 'cp prod.key /tmp/'",
]


@pytest.mark.parametrize("command", ALLOW_COMMANDS_52)
def test_52_command_is_allowed(command):
    assert not _bash_reads_credential(command)


@pytest.mark.parametrize("command", DENY_COMMANDS_52)
def test_52_command_is_denied(command):
    assert _bash_reads_credential(command)


@pytest.mark.parametrize("path", ["notes/github-access-token-only.md", "docs/token-rotation.md", "docs/guide.rst", "a/token.markdown"])
def test_52_markdown_notes_are_allowed(path):
    assert evaluate_credential_access("Read", {"file_path": path}) is None


@pytest.mark.parametrize("path", ["docs/secret/notes.md", "notes.md.key"])
def test_52_markdown_still_denied_by_directory_or_extension(path):
    assert evaluate_credential_access("Read", {"file_path": path}) is not None


@pytest.mark.parametrize("command", [
    'cat "secret key.txt"',
    'cat "my token.json"',
    'cat "/h/my credentials file/x"',
])
def test_52_spaced_paths_are_checked_whole(command):
    assert _bash_reads_credential(command)


@pytest.mark.parametrize("path", [".env.md", "notes/.env.local.md"])
def test_52_dotenv_notes_stay_denied(path):
    assert evaluate_credential_access("Read", {"file_path": path}) is not None


@pytest.mark.parametrize("path", [
    "node_modules/js-tokens/index.js",
    "src/design-tokens/colors.ts",
    "packages/tokens/src/index.ts",
    "lib/secrets/manager.py",
    "docs/secrets/README.md",
    "src/tokenizer.py",
    "PasswordResetToken.tsx",
])
def test_51_plural_keywords_do_not_deny_code_and_docs(path):
    assert not is_credential_path(path)


@pytest.mark.parametrize("path", [
    "deploy/tokens/github.txt",
    "config/secrets/prod.yml",
    "deploy/github-tokens/x.txt",
    "secret/config.py",
    "src/design-tokens/colors.json",  # data file under a plural folder: accepted deny
])
def test_51_plural_keywords_deny_data_files(path):
    assert is_credential_path(path)


def test_a_dotenv_like_name_is_allowed_as_a_pattern_but_denied_as_a_file():
    # `x.env` can be a real env file: denied in a file position, but the
    # pattern position of grep is not a file.
    assert not _bash_reads_credential("grep -n brain_env.env src/app.py")
    assert _bash_reads_credential("grep -n x brain_env.env")
