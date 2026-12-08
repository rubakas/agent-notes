import pytest

from agent_notes.brain.redact import redact

FIXTURES = {
    "private-key": "-----BEGIN RSA PRIVATE KEY-----\nFAKEFAKEFAKE\n-----END RSA PRIVATE KEY-----",
    "provider-key-aws": "key AKIA" + "ABCDEFGHIJKLMNOP",
    "provider-key-ghp": "ghp_" + "a" * 36,
    "provider-key-pat": "github_pat_" + "B" * 25,
    "provider-key-sk": "sk-" + "fakefake" * 4,
    "provider-key-slack": "xoxb-" + "1234567890",
    "env-assignment": "MY_SERVICE_TOKEN=fake-value-123",
    "inline-assignment": "the password: hunter-fake-2",
}


@pytest.mark.parametrize("name", sorted(FIXTURES))
def test_each_pattern_is_redacted(name):
    text, count = redact(FIXTURES[name])
    assert count == 1
    assert "[REDACTED:" in text
    assert "FAKEFAKE" not in text and "hunter-fake" not in text and "fake-value" not in text


def test_control_string_is_unchanged():
    control = "We chose SQLite. The password policy and token budget are documented."
    assert redact(control) == (control, 0)


def test_private_key_block_removed_entirely():
    text, _ = redact("before\n" + FIXTURES["private-key"] + "\nafter")
    assert "FAKEFAKEFAKE" not in text
    assert text.startswith("before") and text.endswith("after")


def test_env_line_counts_once():
    _, count = redact("API_KEY=abc123fake")
    assert count == 1
