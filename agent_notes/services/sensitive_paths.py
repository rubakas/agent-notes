"""Which paths hold credentials. Pure string checks: nothing here reads a file.

Shared by the credential guard hook and by commands that must not copy a secret file's text
somewhere else (the brain's --body-file).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache

# Template markers denoting non-secret scaffolding files. A basename is a
# template when one of these is a dotted component (.env.example,
# credentials.example.yml, secrets.sample.json, config.template.yml) — these
# hold placeholders, never real secrets.
_TEMPLATE_MARKERS = frozenset({"example", "sample", "template", "dist"})

# Extensions that are NEVER exempt, even if a template marker is also present
# (guards against e.g. foo.example.key). Encrypted stores + key material.
_HARD_SECRET_EXTS = (
    ".enc", ".key", ".pem", ".p12", ".pfx", ".jks", ".keystore", ".truststore", ".ppk",
)

# Source-code extensions. A file of source is code, not a credential store —
# `credentials.py` is a module, not a secret. Deliberately narrow: every data
# and config extension (.toml/.yaml/.yml/.json/.ini/.env/...) stays denied,
# because those are the formats credentials are actually stored in.
_SOURCE_EXTS = (
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".go", ".rs", ".rb", ".java", ".kt", ".swift", ".c", ".h",
    ".cc", ".cpp", ".hpp", ".cs", ".php",
    # Views and styles: templates and stylesheets, not stores.
    ".html.erb", ".haml", ".slim", ".vue", ".svelte",
    ".css", ".scss", ".sass", ".less",
)

# Markdown and reStructuredText are notes and docs, not credential stores: exempt from keyword
# matches on the basename (directory keywords and hard-secret extensions still apply).
_DOC_EXTS = (".md", ".markdown", ".rst")

# Filename-level patterns: matched against the basename of the path.
# Order: most specific first; the .env allowlist check runs BEFORE these.
_DOTENV_PREFIX = re.compile(r"^\.env(?:[.-]|rc$|$)", re.IGNORECASE)
_KEYSTORE_RULE = "private key or keystore file"
_CREDENTIAL_BASENAME_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^service-account.*\.json$", re.IGNORECASE), "credentials file"),
    (re.compile(r"^credentials\.", re.IGNORECASE), "credentials file"),
    (re.compile(r"^secrets\.", re.IGNORECASE), "secrets file"),
    (re.compile(r"^.*-secrets\.", re.IGNORECASE), "secrets file"),
    (re.compile(r"^.+\.env$", re.IGNORECASE), "dotenv file"),   # bare *.env
    (_DOTENV_PREFIX, "dotenv file"),                            # .env, .env.production, etc.
    (re.compile(r"^.+\.key$", re.IGNORECASE), _KEYSTORE_RULE),
    (re.compile(r"^.+\.pem$", re.IGNORECASE), _KEYSTORE_RULE),
    (re.compile(r"^.+\.p12$", re.IGNORECASE), _KEYSTORE_RULE),
    (re.compile(r"^.+\.pfx$", re.IGNORECASE), _KEYSTORE_RULE),
    (re.compile(r"^.+\.jks$", re.IGNORECASE), _KEYSTORE_RULE),
    (re.compile(r"^.+\.keystore$", re.IGNORECASE), _KEYSTORE_RULE),
    (re.compile(r"^.+\.truststore$", re.IGNORECASE), _KEYSTORE_RULE),
]
_CREDENTIAL_BASENAME_PATTERNS: list[re.Pattern[str]] = [p for p, _ in _CREDENTIAL_BASENAME_RULES]

# Word-boundary separators for keyword matching within a path segment.
# A keyword only matches when surrounded by start/end of segment or one of these.
_SEG_SEPS = re.compile(r"[-_.\s]")

# Path-segment keywords: match only as DELIMITED words within a segment.
# E.g. "token" matches "auth-token.json" and "my_token" but NOT "tokenizer.py"
# or "PasswordResetToken.tsx". Boundaries are start/end of segment or [-_.\s].
_CREDENTIAL_SEGMENT_KEYWORDS = (
    "secret",
    "credential",
    "token",
    "apikey",
    "auth-key",
    "private-key",
)


# `credentials` (no dot: the AWS file's name), shell-client password stores, and the folders that
# hold cloud logins.
_DOTLESS_CREDENTIAL_FILES = frozenset({"credentials", ".netrc", ".pgpass", ".npmrc", ".pypirc"})
_CREDENTIAL_FOLDERS = frozenset({".aws", ".gnupg"})

# Everything inside `.ssh` is a credential except these public or non-secret files.
_SSH_FOLDER = ".ssh"
_SSH_PUBLIC_BASENAMES = frozenset({
    "config", "known_hosts", "known_hosts.old", "authorized_keys", "allowed_signers",
})

# Standard SSH private key names, wherever a copy or backup lives.
_SSH_KEY_BASENAME = re.compile(
    r"^(id_(rsa|dsa|ecdsa|ed25519|ecdsa_sk|ed25519_sk|xmss)|ssh_host_\w+_key)(\.(?!pub$)[\w.-]+)?$",
    re.IGNORECASE,
)

# Well-known secret files matched as path suffixes, so copies under any home or backup folder match.
_CREDENTIAL_PATH_SUFFIXES = (
    (".aws", "credentials"),
    (".git-credentials",),
    (".netrc",),
    (".pgpass",),
    (".docker", "config.json"),
    (".kube", "config"),
    (".config", "gh", "hosts.yml"),
)


def _is_template_file(basename: str) -> bool:
    """Return True if basename is a non-secret template/scaffolding file.

    A template marker (example / sample / template / dist) appearing as a dotted
    component marks a placeholder file checked into the repo. A file that also
    ends in a hard-secret extension (.enc / .key / .pem / ...) is never a template.

    A marker appearing BEFORE a `.env` suffix does not make the file a template:
    `.env.example` is scaffolding (marker is the suffix), but `example.env` and
    `prod.template.env` are live credential stores (`.env` is the suffix).

    A dotenv name is a template only when the marker is its LAST component: `.env.sample.local`
    is a live file.
    """
    lower = basename.lower()
    if lower.endswith(_HARD_SECRET_EXTS):
        return False
    if lower.startswith(".env"):
        return lower.rsplit(".", 1)[-1] in _TEMPLATE_MARKERS
    # Marker before .env does not exempt — example.env / prod.template.env are real.
    if lower.endswith(".env"):
        return False
    return bool(set(lower.split(".")) & _TEMPLATE_MARKERS)


def _keyword_in_segment(keyword: str, segment: str, allow_plural: bool = False) -> bool:
    """Return True if keyword appears as a delimited word within segment.

    Boundaries are start/end of segment or a separator character (-, _, ., space).
    With allow_plural, a `s` may follow the keyword (credentials, secrets, tokens).
    Case-insensitive. Multi-word keywords like "auth-key" are matched as a unit.
    """
    seg_lower = segment.lower()
    kw_lower = keyword.lower()
    kw_len = len(kw_lower)
    seg_len = len(seg_lower)

    start = 0
    while True:
        idx = seg_lower.find(kw_lower, start)
        if idx == -1:
            break
        # Check left boundary
        left_ok = (idx == 0) or bool(_SEG_SEPS.match(seg_lower[idx - 1]))
        # Check right boundary
        right_idx = idx + kw_len
        if allow_plural and right_idx < seg_len and seg_lower[right_idx] == "s":
            right_idx += 1
        right_ok = (right_idx == seg_len) or bool(_SEG_SEPS.match(seg_lower[right_idx]))
        if left_ok and right_ok:
            return True
        start = idx + 1
    return False


@dataclass(frozen=True)
class CredentialMatch:
    """Which rule made a path a credential. `kind` is "named" (a specific credential file or
    folder), "keyword-file" (keyword in the basename) or "keyword-folder" (keyword only in a
    directory segment). `name` is the basename only, so it is safe to show."""

    rule: str
    kind: str
    name: str


# Backslashes are separators only in a path that is Windows-shaped as a whole; elsewhere they are
# plain characters (`Rails\.env` is one odd name, not a folder and a dotenv file).
_WINDOWS_PATH = re.compile(r"^(?:[A-Za-z]:\\|\\\\)")
# A path given to a tool (Read, --body-file) is judged more strictly: relative Windows forms and
# any path with two backslashes count too. Shell tokens use the narrow form.
_WINDOWS_PATH_STRICT = re.compile(r"^(?:[A-Za-z]:\\|\\\\|~\\|\.{1,2}\\|[^\\]*\\[^\\]*\\)")


def _path_segments(path_str: str, strict: bool = True) -> list[str]:
    if (_WINDOWS_PATH_STRICT if strict else _WINDOWS_PATH).match(path_str):
        path_str = path_str.replace("\\", "/")
    segments: list[str] = []
    for part in path_str.split("/"):
        if part == "..":
            if segments:
                segments.pop()
        elif part and part != ".":
            segments.append(part)
    return segments


def _folder_or_key_rule(segments: list[str], basename: str) -> str | None:
    """Rule label for the credential folders and SSH private keys, or None.

    These run before the template exemption: nothing inside `.ssh` is scaffolding.
    """
    lower = [s.lower() for s in segments]
    lower_basename = lower[-1]
    lower_folders = lower[:-1]
    if lower_basename == _SSH_FOLDER:
        return "SSH folder"
    if lower_basename in _CREDENTIAL_FOLDERS or any(f in _CREDENTIAL_FOLDERS for f in lower_folders):
        return "credential folder"
    if _SSH_FOLDER in lower_folders and not (
        lower_basename.endswith(".pub") or lower_basename in _SSH_PUBLIC_BASENAMES
    ):
        return "SSH folder"
    if _SSH_KEY_BASENAME.match(basename):
        return "SSH private key"
    return None


def _basename_rule(basename: str) -> str | None:
    for pattern, rule in _CREDENTIAL_BASENAME_RULES:
        if rule == "dotenv file" and "\\" in basename:
            continue
        if pattern.match(basename):
            return rule
    return None


def _keyword_match(segments: list[str], is_source_file: bool, name: str) -> CredentialMatch | None:
    """Delimited keyword in a path segment. A basename hit outranks a folder hit.

    Source and doc files skip only the BASENAME check, so secret/config.py is denied (folder
    "secret") while src/apikey.py is allowed.
    """
    allow_plural = not is_source_file
    folder_hit = None
    for seg in segments[:-1]:
        for keyword in _CREDENTIAL_SEGMENT_KEYWORDS:
            if folder_hit is None and _keyword_in_segment(keyword, seg, allow_plural=allow_plural):
                folder_hit = CredentialMatch(f"keyword '{keyword}' in folder name", "keyword-folder", name)
    if not is_source_file:
        for keyword in _CREDENTIAL_SEGMENT_KEYWORDS:
            if _keyword_in_segment(keyword, segments[-1], allow_plural=allow_plural):
                return CredentialMatch(f"keyword '{keyword}' in file name", "keyword-file", name)
    return folder_hit


@lru_cache(maxsize=4096)
def credential_match(path_str: str, strict: bool = True) -> CredentialMatch | None:
    """Return the rule that makes path_str a credential, or None.

    `strict` is for paths given to a tool: relative Windows forms also count as Windows paths.
    Shell tokens pass strict=False.

    Checks (in order):
    1. Credential folders and SSH private keys. A path ending in `.ssh`, `.aws` or `.gnupg` is
       the folder itself. These come before the template exemption.
    2. Explicit allow: non-secret template files (.env.example, credentials.example.yml …)
    3. Well-known secret files, then hard-secret extensions (.enc, .key, .pem, …)
    4. Dotenv names, then basename patterns (skipped for source files).
    5. Credential-related DELIMITED keywords in path segments.
       Source files are only exempt from BASENAME keyword checks, not directory checks.
       e.g. secret/config.py → denied (directory "secret"); src/apikey.py → allowed.

    This function ONLY inspects the path string — it never reads file contents.
    """
    if not path_str:
        return None
    segments = _path_segments(path_str, strict)
    if not segments:
        return None

    basename = segments[-1]
    lower_basename = basename.lower()

    rule = _folder_or_key_rule(segments, basename)
    if rule:
        return CredentialMatch(rule, "named", basename)

    # Allow non-secret template files before any other deny pattern fires
    if _is_template_file(basename):
        return None

    lower_segments = tuple(s.lower() for s in segments)
    if lower_basename in _DOTLESS_CREDENTIAL_FILES or any(
        lower_segments[-len(suffix):] == suffix for suffix in _CREDENTIAL_PATH_SUFFIXES
    ):
        return CredentialMatch("well-known secret file", "named", basename)

    # Hard-secret extensions are always denied. A stem is required: "id_rsa.key" is a key file,
    # but a bare ".key" is not a filename — it appears as a jq/JSON selector fragment when a
    # command string is decomposed, and denying it blocks benign commands.
    if any(
        lower_basename.endswith(ext) and len(lower_basename) > len(ext)
        for ext in _HARD_SECRET_EXTS
    ):
        return CredentialMatch(_KEYSTORE_RULE, "named", basename)

    is_source_only = lower_basename.endswith(_SOURCE_EXTS)
    is_source_file = is_source_only or lower_basename.endswith(_DOC_EXTS)

    # A dotenv name stays a dotenv file even with a source or view extension (.env.css, .env.py).
    if is_source_only and _DOTENV_PREFIX.match(basename):
        return CredentialMatch("dotenv file", "named", basename)

    # credentials.py is a module, not a secret
    if not is_source_only:
        rule = _basename_rule(basename)
        if rule:
            return CredentialMatch(rule, "named", basename)

    return _keyword_match(segments, is_source_file, basename)


def is_credential_path(path_str: str) -> bool:
    """Return True if path_str refers to a credential file. See credential_match."""
    return credential_match(path_str) is not None


GLOB_CHARS = "*?[{"
_MAX_GLOB_LENGTH = 512        # of the last path part
_MAX_GLOB_PATH_LENGTH = 4096  # of the whole glob, braces and folders included
_MAX_GLOB_EXPANSIONS = 64
_INNERMOST_BRACES = re.compile(r"\{([^{}]*,[^{}]*)\}")
# Names a glob must not be able to match. Short on purpose: one sample per kind of secret file.
_SECRET_SAMPLES = (
    ".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "x.pem", "x.key", "x.p12",
    "credentials", "credentials.json", "secrets.yml", ".netrc", ".npmrc", ".pypirc", ".pgpass",
)
# A glob is only judged when its literal text holds one of these, so `*.json`, `*.y*ml` and
# `[a-z]*` are never a credential glob. A glob that starts with `.env` counts too.
_SECRET_MARKERS = (
    "id_", ".pem", ".key", ".p12", ".pfx", ".jks", "keystore", "truststore", "secret", "credential",
    ".netrc", ".npmrc", ".pypirc", ".pgpass",
)
_BRACKET_EXPRESSION = re.compile(r"\[[^\]]*\]?")


def _expand_braces(pattern: str) -> tuple[list[str], bool]:
    """Brace-expand a glob. The flag says the expansion was cut short at the cap."""
    done: list[str] = []
    todo = [pattern]
    while todo and len(done) < _MAX_GLOB_EXPANSIONS:
        current = todo.pop()
        match = _INNERMOST_BRACES.search(current)
        if match is None:
            done.append(current)
            continue
        head, tail = current[:match.start()], current[match.end():]
        todo.extend(head + alt + tail for alt in match.group(1).split(","))
    return done, bool(todo)


def _has_secret_marker(text: str) -> bool:
    lower = text.lower()
    return ".env" in lower or any(marker in lower for marker in _SECRET_MARKERS)


def _glob_can_match_secret(base: str) -> bool:
    # Nothing inside [...] is literal: it stands for one character out of several.
    literal = _BRACKET_EXPRESSION.sub("*", base).lower()
    if not (literal.startswith(".env") or any(marker in literal for marker in _SECRET_MARKERS)):
        return False
    return any(
        fnmatchcase(sample, base)
        for sample in _SECRET_SAMPLES
        if not (sample.startswith(".") and base[0] in "*?[")  # a shell `*` does not match a leading dot
    )


def glob_credential_match(pattern: str) -> CredentialMatch | None:
    """Return a match when a glob (braces included) could name a credential file, or None.

    Only the last path part is tested, against a short list of sample secret names, and only when
    its literal text holds a secret marker. The caller decides whether the text is a glob at all:
    quoted text and patterns are not.
    """
    if not pattern or not any(ch in pattern for ch in GLOB_CHARS):
        return None
    base = pattern.rsplit("/", 1)[-1]
    # Too long or too branching to expand: fail closed when it holds a secret marker.
    if len(base) > _MAX_GLOB_LENGTH or len(pattern) > _MAX_GLOB_PATH_LENGTH:
        return _glob_match(base) if _has_secret_marker(base) else None
    expansions, truncated = _expand_braces(pattern)
    for expanded in expansions:
        name = expanded.rsplit("/", 1)[-1]
        if name and (_glob_can_match_secret(name) or (len(name) > _MAX_GLOB_LENGTH and _has_secret_marker(name))):
            return _glob_match(name)
    if truncated and _has_secret_marker(pattern):
        return _glob_match(base)
    return None


def _glob_match(name: str) -> CredentialMatch:
    return CredentialMatch("glob can match a secret file", "named", name[:_MAX_GLOB_LENGTH])
