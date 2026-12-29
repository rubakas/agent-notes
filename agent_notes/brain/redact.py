"""Pattern-based secret redaction applied before any brain write."""

from __future__ import annotations
import re

# Anywhere in the text, not only at a line start: a pasted .env line, `export A=1 B_TOKEN=x`, or
# `FOO_KEY=x cmd`. The lookbehind makes each name start at the beginning of an identifier, which keeps
# the scan linear.
_ENV_ASSIGNMENT = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9_]*)([ \t]*=[ \t]*)(?!\[REDACTED)\S+")
_ENV_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|PASS")


def _redact_env(text: str) -> tuple[str, int]:
    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        if not _ENV_NAME.search(match.group(1)):
            return match.group(0)
        count += 1
        return f"{match.group(1)}{match.group(2)}[REDACTED:env-assignment]"

    return _ENV_ASSIGNMENT.sub(replace, text), count


_TOKEN_SHAPES = (
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}",
    r"gh[opsur]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,}",
    r"sk-[A-Za-z0-9_-]{20,}|(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}",
    r"xox[abprs]-[A-Za-z0-9-]{10,}",
    r"glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{36}|hf_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{35}",
    r"eyJ[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{10,4096}\.[A-Za-z0-9_-]{10,4096}",
)

# Every quantifier below is a bounded or a single class run, and every match starts at a fixed
# anchor, so a hostile input costs a bounded amount per character.
_SIMPLE: list[tuple[str, re.Pattern[str], str]] = [
    ("private-key", re.compile(
        r"-----BEGIN [A-Z ]{0,32}PRIVATE KEY(?: BLOCK)?-----.*?"
        r"(?:-----END [A-Z ]{0,32}PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S),
     "[REDACTED:private-key]"),
    ("provider-key", re.compile("|".join(_TOKEN_SHAPES)), "[REDACTED:provider-key]"),
    ("url-credentials", re.compile(r"(://[^/\s:@]{1,256}:)[^@\s/]{1,512}@"),
     r"\1[REDACTED:url-credentials]@"),
    ("basic-auth", re.compile(r"(Authorization[\"']?\s{0,8}[:=]\s{0,8}Basic\s{1,32})(?!\[REDACTED)\S+", re.I),
     r"\1[REDACTED:basic-auth]"),
    ("bearer", re.compile(r"(bearer\s{1,32})(?!\[REDACTED)\S+", re.I), r"\1[REDACTED:bearer]"),
    # Any other scheme: the value must end the header (or a quoted string) or look generated, so a
    # sentence after "Authorization:" stays.
    ("auth-params", re.compile(
        r"(Authorization[\"']?\s{0,8}[:=]\s{0,8}[\"']?(?:Digest|AWS4-HMAC-SHA256)[ \t]{1,32})(?!\[REDACTED)[^\n]+",
        re.I), r"\1[REDACTED:authorization]"),
    ("authorization", re.compile(
        r"(Authorization[\"']?\s{0,8}[:=]\s{0,8}[\"']?[A-Za-z][A-Za-z0-9_-]{0,32}[ \t]{1,32})(?!\[REDACTED)"
        r"(?:(?=[^\s\"']{8})(?=[^\s\"']{0,256}[0-9])[^\s\"']{8,4096}"
        # at the end of the header a digit is enough, or 8 characters that do not read as a word
        r"|(?:(?=[^\s\"']{0,256}[0-9])|(?=[^\s\"']{8})(?-i:(?=[^\s\"']{0,256}(?:[a-z][A-Z]|[+/=~_]))))"
        r"[^\s\"']{1,4096}(?=[\"']|[ \t]{0,8}(?:\r?$)))", re.I | re.M),
     r"\1[REDACTED:authorization]"),
    ("secret-flag", re.compile(
        r"(--[A-Za-z-]{0,32}(?:password|passwd|pwd|token|secret|key)[A-Za-z-]{0,32}[ \t]{1,16})"
        r"(?![\[-]|REDACTED)\S+", re.I),
     r"\1[REDACTED:flag-value]"),
]

# A command line up to the next newline, pipe, ";" or "&" outside quotes. Each command is consumed once
# and its flags are searched inside it, which keeps the scan linear.
_COMMAND_REST = r"""(?:[^\n|;&"'\\]+|"[^"\n]*"|'[^'\n]*'|\\\r?\n|[^\n|;&])*"""
_CURL = re.compile(r"\bcurl\b" + _COMMAND_REST)
_MYSQL = re.compile(r"\b(?:mysql|mysqldump|mariadb)\b" + _COMMAND_REST)

_USER_FLAG = r"[ \t](?:-[A-Za-z]{0,16}u[ \t]{0,8}|--user(?:[ \t]{1,8}|=))"
# user:value, with the whole argument, the user or the value quoted
_CURL_USER = re.compile(
    rf"""({_USER_FLAG}"[^":\n]{{1,256}}:)(?!\[REDACTED)[^"\n]+"""
    rf"""|({_USER_FLAG}'[^':\n]{{1,256}}:)(?!\[REDACTED)[^'\n]+"""
    rf"""|({_USER_FLAG}(?:"[^":\n]{{0,256}}"|'[^':\n]{{0,256}}'|[^\s:"']{{1,256}}):)(?!\[REDACTED)"""
    r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s"']+)""")
# -p glued to its value, alone or after other short flags that take none
_MYSQL_FLAG = re.compile(
    r"""([ \t]-[ABCEGNXbcfinqrstvw]{0,8}p)(?!\[REDACTED)(?:"[^"\n]*"|'[^'\n]*'|[^\s;|&"']+)""")


def _redact_commands(text: str) -> tuple[str, int]:
    count = 0
    for command, flag, label in ((_CURL, _CURL_USER, "url-credentials"), (_MYSQL, _MYSQL_FLAG, "flag-value")):

        def replace(match: re.Match[str]) -> str:
            nonlocal count
            line, n = flag.subn(lambda m: f"{m.group(m.lastindex)}[REDACTED:{label}]", match.group(0))
            count += n
            return line

        text = command.sub(replace, text)
    return text, count


# `name: value` or `name=value`, with or without quotes. The name and separator are matched first and
# the value only for a secret name, so nothing is scanned twice.
_ASSIGNED_NAME = re.compile(r"""(?<![A-Za-z0-9_.-])["']?([A-Za-z0-9_.-]+)["']?\s{0,8}[:=]\s{0,8}""")
# A quoted value is replaced up to its closing quote.
_VALUE = re.compile(r"""(?!\[REDACTED)(?:"[^"\n]{0,1024}"|'[^'\n]{0,1024}'|\S+)""")
# Matched anywhere in a name, glued or not. The "key" compounds also count mid-name: secretkeybase.
_SECRET_IN_NAME = re.compile(
    r"password|passwd|pwd|secret|token"
    r"|(?:api|access|secret|private|auth|client|master|signing|encryption|consumer|app|ssh)key", re.I)
_HARMLESS = re.compile(r"tokeni[sz](?:e[rd]?s?|ations?|ing)|secretar(?:y|ies|iat)", re.I)
# A segment ending like this counts too (sessionkey, storepass), unless it is an ordinary word. Segments
# end at _ - . and at a change of case: apiKey, APIKey.
_SECRET_ENDINGS = ("key", "keys", "keypass", "storepass")
_ORDINARY_WORDS = frozenset({"monkey", "donkey", "turkey", "hockey", "jockey", "whiskey", "turnkey", "hotkey"})
_SEGMENT_END = re.compile(r"[_.-]|(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_WORD_BEFORE = re.compile(r"(?<![A-Za-z])([A-Za-z]+)[ \t]{1,8}$")
# "secret key: ..." names a secret whatever follows.
_KEY_QUALIFIERS = frozenset({"secret", "access", "api", "private", "auth", "client", "master", "signing",
                             "encryption", "license", "deploy", "session"})
_GENERATED = re.compile(r"[0-9]|[a-z][A-Z]|[^A-Za-z0-9._-]")


def _is_secret_name(name: str) -> bool:
    if _SECRET_IN_NAME.search(_HARMLESS.sub("", name)):
        return True
    for part in _SEGMENT_END.split(name):
        word = part.lower().rstrip("0123456789")
        if word.endswith(_SECRET_ENDINGS) and word not in _ORDINARY_WORDS \
                and word.removesuffix("s") not in _ORDINARY_WORDS:
            return True
    return False


def _is_prose(match: re.Match[str], value: str) -> bool:
    """"the primary key: id" is prose: after a word, a bare "key:" counts only before a value that
    looks generated, unless the word says what kind of key it is."""
    if match.group(1).lower() not in ("key", "keys") or ":" not in match.group(0):
        return False
    before = _WORD_BEFORE.search(match.string, max(0, match.start() - 40), match.start())
    if not before or before.group(1).lower() in _KEY_QUALIFIERS:
        return False
    value = value.strip("\"'").rstrip(".,;:!?)")
    return len(value) < 8 or not _GENERATED.search(value)


def _redact_inline(text: str) -> tuple[str, int]:
    out: list[str] = []
    done = pos = count = 0
    while match := _ASSIGNED_NAME.search(text, pos):
        pos = match.end()
        if not _is_secret_name(match.group(1)):
            continue
        value = _VALUE.match(text, pos)
        if value and not _is_prose(match, value.group(0)):
            out += [text[done:pos], "[REDACTED:inline-assignment]"]
            done = pos = value.end()
            count += 1
    out.append(text[done:])
    return "".join(out), count


def redact(text: str) -> tuple[str, int]:
    """Return (redacted text, number of replacements). Key names stay; only values are replaced."""
    total = 0
    for _kind, pattern, repl in _SIMPLE:
        text, n = pattern.subn(repl, text)
        total += n
    for step in (_redact_commands, _redact_env, _redact_inline):
        text, n = step(text)
        total += n
    return text, total
