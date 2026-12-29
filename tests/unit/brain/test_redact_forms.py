"""Names are matched by whole segment; command-line and header forms are covered."""
import time

import pytest

from agent_notes.brain.redact import redact

VALUE = "fake-value-123"


@pytest.mark.parametrize("text", [
    "monkey: banana", "the primary key: id", "turkey=dinner", "keyboard: qwerty", "max_tokenizer: fast",
    "docker run --user 1000:1000 image", "curl -u deploy https://example.com",
    "mysql -h db -P 3306 --protocol=tcp", "mysql prompts when -p is given", "mkdir -parents",
    "Authorization: the user has to sign in first", "Authorization: handled by the gateway.",
])
def test_prose_is_unchanged(text):
    assert redact(text) == (text, 0)


@pytest.mark.parametrize("text", [
    f"api_key={VALUE}", f"API-KEY: {VALUE}", f"db.password={VALUE}", f"apiKey: {VALUE}",
    f"accessToken={VALUE}", f"apikey={VALUE}", f"password2: {VALUE}", f"key: {VALUE}",
    f'{{"key": "{VALUE}"}}', f"url?key={VALUE}", f"monkey: api_key={VALUE}",
    f"curl -u deploy:{VALUE} https://example.com", f"curl -s --user deploy:{VALUE} https://example.com",
    f'curl -u "deploy:{VALUE} with space" https://example.com', f"curl -udeploy:{VALUE} https://example.com",
    f"curl -sS \\\n  -u deploy:{VALUE} https://example.com",
    f"mysql -u root -p{VALUE} db", f"mysqldump -p'{VALUE} x' db", f"mariadb -h db -p{VALUE}",
    f"Authorization: token {VALUE}", f"Authorization: ApiKey {VALUE}",
    f'curl -H "Authorization: Splunk {VALUE}" https://example.com',
    f'{{"Authorization": "token {VALUE}"}}', f"Proxy-Authorization: Negotiate {VALUE}",
    f'Authorization: Digest username="u", response="{VALUE}"',
])
def test_secret_forms_are_redacted(text):
    out, count = redact(text)
    assert count >= 1 and VALUE not in out, out


@pytest.mark.parametrize("text", [
    "curl " * 4000, "mysql " * 4000, "Authorization: " * 3000, "Authorization: a " * 3000,
    "monkey: " * 4000, "curl -u " * 3000, "a_key_" * 4000,
])
def test_new_forms_stay_linear(text):
    start = time.perf_counter()
    redact(text)
    assert time.perf_counter() - start < 1.0
