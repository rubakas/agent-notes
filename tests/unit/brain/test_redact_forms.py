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


@pytest.mark.parametrize("name", [
    "dbpassword", "pgpassword", "rootpasswd", "mypassword", "clientsecret", "apisecret", "webhooksecret",
    "secretkeybase", "accesstoken", "refreshtoken", "sessiontoken", "myapikey", "authkey", "clientkey",
    "masterkey", "signingkey", "encryptionkey", "secretaccesskey", "APISecret", "JWTSecret", "DBPassword",
    "DBPASSWORD", "api_keys", "tokens", "client_secrets", "passwords", "secrets", "APIKey",
])
@pytest.mark.parametrize("form", ["{n}={v}", "{n}: {v}", "{n} = {v}", '{{"{n}": "{v}"}}'])
def test_glued_acronym_and_plural_names_are_redacted(name, form):
    out, count = redact(form.format(n=name, v=VALUE))
    assert count >= 1 and VALUE not in out, out


@pytest.mark.parametrize("text", [
    "the key: Zq8mWp4xTn", "here is my key: aBcDeFgHiJ", "my key: abcd!efgh",
])
def test_a_generated_value_after_a_prose_key_is_redacted(text):
    out, count = redact(text)
    assert count == 1 and "[REDACTED:" in out, out


@pytest.mark.parametrize("text", [
    "tokenizer: bpe", "we tokenize: words", "the tokenization=subword", "secretary: Alice",
    "the key: value", "the key: important", "my key: abc1", "the primary keys: id",
    "Authorization: not required", "authorization: see below", "Authorization: entirely optional",
    "mysql -hpghost db", "mysql -P3306 db", "curl --user-agent name:1 https://example.com",
])
def test_more_prose_is_unchanged(text):
    assert redact(text) == (text, 0)


@pytest.mark.parametrize("text", [
    f"curl -su deploy:{VALUE} https://example.com", f"curl -fsSu deploy:{VALUE} https://example.com",
    f'curl -u "deploy":{VALUE} https://example.com', f'curl -u deploy:"{VALUE} x" https://example.com',
    f"curl --user=deploy:{VALUE} https://example.com", f"curl -u 'deploy:pa;{VALUE}' https://example.com",
    f"mysql -BpV{VALUE} db", f"mysqldump -qp{VALUE} db",
])
def test_more_command_forms_are_redacted(text):
    out, count = redact(text)
    assert count >= 1 and VALUE not in out, out


@pytest.mark.parametrize("unit", [
    "keyx=", "key: ", "monkey: ", "the key: ", "token", "a_key_", "curl ", "mysql ", "curl -u ",
    'curl "', "mysql -", "Authorization: ", "password", '"', "a.",
])
def test_a_megabyte_of_adversarial_input_is_fast(unit):
    text = unit * (1_000_000 // len(unit))
    start = time.process_time()
    redact(text)
    # Loose bound: quadratic scanning took minutes at this size; CI runners are 2-3x slower than a laptop.
    assert time.process_time() - start < 5.0


JOINED = ["sessionkey", "privkey", "hmackey", "jwtkey", "deploykey", "gpgkey", "accountkey", "storagekey",
          "licensekey", "subscriptionkey", "sharedkey"]


@pytest.mark.parametrize("name", JOINED + [n + "s" for n in JOINED] + ["keypass", "keystorepass", "storepass"])
@pytest.mark.parametrize("form", ["{n}={v}", "{n}: {v}", "{u}: {v}", "the {n}: {v}"])
def test_joined_names_are_redacted(name, form):
    out, count = redact(form.format(n=name, u=name.upper(), v=VALUE))
    assert count == 1 and VALUE not in out, out


@pytest.mark.parametrize("name", [
    "monkey", "donkey", "turkey", "hockey", "jockey", "whiskey", "turnkey", "hotkey", "monkeys", "hotkeys",
])
def test_harmless_words_ending_in_key_are_unchanged(name):
    for text in (f"{name}: banana", f"{name.upper()}: banana", f"my {name}: Banana42xyz"):
        assert redact(text) == (text, 0)


@pytest.mark.parametrize("text", [
    "the primary key: id", "the sort key: created_at", "the partition key: tenant_id",
])
def test_a_column_named_after_key_is_prose(text):
    assert redact(text) == (text, 0)


@pytest.mark.parametrize("word", [
    "secret", "access", "API", "private", "auth", "client", "master", "signing", "encryption", "license",
    "deploy", "session",
])
@pytest.mark.parametrize("value", ["abcdefghijkl", "short1", "abc.def-ghi"])
def test_a_qualified_key_is_never_prose(word, value):
    out, count = redact(f"{word} key: {value}")
    assert count == 1 and value not in out, out
