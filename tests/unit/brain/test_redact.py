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
    "export-env": "export MY_API_KEY=fake-value-123",
    "bearer": "Authorization: Bearer fake-value-123",
    "url-credentials": "clone https://deploy:fake-value-123@example.com/repo.git",
    "quoted-json-key": '{"client_secret": "fake-value-123"}',
    "single-quoted-key": "{'password': 'fake-value-123'}",
}


@pytest.mark.parametrize("name", sorted(FIXTURES))
def test_each_pattern_is_redacted(name):
    text, count = redact(FIXTURES[name])
    assert count == 1
    assert "[REDACTED:" in text
    assert "FAKEFAKE" not in text and "hunter-fake" not in text and "fake-value" not in text


def test_key_names_stay_readable():
    assert redact("my_token=fake-value-123")[0] == "my_token=[REDACTED:inline-assignment]"
    assert redact("export MY_API_KEY=fake-value-123")[0] == "export MY_API_KEY=[REDACTED:env-assignment]"
    assert redact("https://deploy:fake-value-123@example.com")[0] == \
        "https://deploy:[REDACTED:url-credentials]@example.com"


@pytest.mark.parametrize("text", [
    "KEY" * 20000, "a" * 20000, "password" * 5000, "token " * 5000 + "x", "\n".join(["KEY=x"] * 5000),
    "-----BEGIN PRIVATE KEY-----" * 2000, "Bearer " * 3000, "://" + "a" * 20000,
])
def test_redaction_is_linear_on_hostile_input(text):
    import time
    start = time.perf_counter()
    redact(text)
    assert time.perf_counter() - start < 0.5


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


def test_assignments_mid_line_are_redacted():
    text, count = redact("run FOO_KEY=fake-1 cmd and export A=1 B_TOKEN=fake-2 done")
    assert "fake-" not in text and count == 2
    assert "FOO_KEY=[REDACTED:env-assignment]" in text


def test_url_credential_pattern_is_linear_on_hostile_input():
    import time
    for hostile in ("://a" * 100_000, "http://localhost:3000," * 20_000):
        start = time.monotonic()
        redact(hostile)
        assert time.monotonic() - start < 1.0


def test_url_credentials_are_still_redacted():
    text, count = redact("clone https://user:fake-pw@host.example/x.git now")
    assert "fake-pw" not in text and count == 1
