"""Which paths hold credentials. Pure string checks: nothing here reads a file.

Shared by the credential guard hook and by commands that must not copy a secret file's text
somewhere else (the brain's --body-file).
"""

from __future__ import annotations

import re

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
)

# Markdown and reStructuredText are notes and docs, not credential stores: exempt from keyword
# matches on the basename (directory keywords and hard-secret extensions still apply).
_DOC_EXTS = (".md", ".markdown", ".rst")

# Filename-level patterns: matched against the basename of the path.
# Order: most specific first; the .env allowlist check runs BEFORE these.
_CREDENTIAL_BASENAME_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"^service-account.*\.json$", re.IGNORECASE),
    re.compile(r"^credentials\.", re.IGNORECASE),
    re.compile(r"^secrets\.", re.IGNORECASE),
    re.compile(r"^.*-secrets\.", re.IGNORECASE),
    re.compile(r"^.+\.env$", re.IGNORECASE),            # bare *.env
    re.compile(r"^\.env(\.|$)", re.IGNORECASE),         # .env, .env.production, etc.
    re.compile(r"^.+\.key$", re.IGNORECASE),
    re.compile(r"^.+\.pem$", re.IGNORECASE),
    re.compile(r"^.+\.p12$", re.IGNORECASE),
    re.compile(r"^.+\.pfx$", re.IGNORECASE),
    re.compile(r"^.+\.jks$", re.IGNORECASE),
    re.compile(r"^.+\.keystore$", re.IGNORECASE),
    re.compile(r"^.+\.truststore$", re.IGNORECASE),
]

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
_DOTLESS_CREDENTIAL_FILES = frozenset({"credentials", ".netrc", ".pgpass"})
_CREDENTIAL_FOLDERS = frozenset({".aws", ".gnupg"})

# Everything inside `.ssh` is a credential except these public or non-secret files.
_SSH_FOLDER = ".ssh"
_SSH_PUBLIC_BASENAMES = frozenset({
    "config", "known_hosts", "known_hosts.old", "authorized_keys", "allowed_signers",
})

# Standard SSH private key names, wherever a copy or backup lives.
_SSH_KEY_BASENAME = re.compile(
    r"^(id_(rsa|dsa|ecdsa|ed25519|ecdsa_sk|ed25519_sk|xmss)|ssh_host_\w+_key)$", re.IGNORECASE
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
    """
    lower = basename.lower()
    if lower.endswith(_HARD_SECRET_EXTS):
        return False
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


def is_credential_path(path_str: str) -> bool:
    """Return True if path_str refers to a credential file.

    Checks (in order):
    1. Explicit allow: non-secret template files (.env.example, credentials.example.yml …)
    2. Explicit deny: hard-secret extensions (.enc, .key, .pem, …)
    3. Basename against known credential file patterns (skipped for source files).
    4. Credential-related DELIMITED keywords in path segments.
       Source files are only exempt from BASENAME keyword checks, not directory checks.
       e.g. secret/config.py → denied (directory "secret"); src/apikey.py → allowed.
    5. Explicit allow: source-code extensions (.py, .js, .ts, …) — runs last so
       directory-level keywords (step 4) are evaluated first.

    This function ONLY inspects the path string — it never reads file contents.
    """
    if not path_str:
        return False

    # Normalise separators for segment splitting
    normalised = path_str.replace("\\", "/")
    segments = [s for s in normalised.split("/") if s]
    if not segments:
        return False

    basename = segments[-1]

    # 1. Allow non-secret template files before any deny pattern fires
    if _is_template_file(basename):
        return False

    lower_basename = basename.lower()

    # 1b. Credential files with no telltale extension, and everything inside the credential folders.
    lower_folders = [s.lower() for s in segments[:-1]]
    if lower_basename in _DOTLESS_CREDENTIAL_FILES or any(f in _CREDENTIAL_FOLDERS for f in lower_folders):
        return True
    if _SSH_FOLDER in lower_folders and not (
        lower_basename.endswith(".pub") or lower_basename in _SSH_PUBLIC_BASENAMES
    ):
        return True
    if _SSH_KEY_BASENAME.match(basename):
        return True
    lower_segments = tuple(s.lower() for s in segments)
    if any(lower_segments[-len(suffix):] == suffix for suffix in _CREDENTIAL_PATH_SUFFIXES):
        return True

    # 2. Hard-secret extensions are always denied (covers .enc and reinforces
    #    .key/.pem/etc. that are also in the basename patterns below).
    #    A stem is required: "id_rsa.key" is a key file, but a bare ".key" is not
    #    a filename — it appears as a jq/JSON selector fragment when a command
    #    string is decomposed, and denying it blocks benign commands.
    if any(
        lower_basename.endswith(ext) and len(lower_basename) > len(ext)
        for ext in _HARD_SECRET_EXTS
    ):
        return True

    is_source_only = lower_basename.endswith(_SOURCE_EXTS)
    is_source_file = is_source_only or lower_basename.endswith(_DOC_EXTS)

    # 3. Basename pattern match (skipped for source files — credentials.py is a module)
    if not is_source_only:
        for pattern in _CREDENTIAL_BASENAME_PATTERNS:
            if pattern.match(basename):
                return True

    # 4. Delimited keyword match in path segments.
    #    Source extensions do NOT exempt from directory-level keyword checks;
    #    only the basename segment is skipped for source files so that
    #    secret/config.py is denied while src/apikey.py remains allowed.
    check_segments = segments[:-1] if is_source_file else segments
    for seg in check_segments:
        for keyword in _CREDENTIAL_SEGMENT_KEYWORDS:
            if _keyword_in_segment(keyword, seg, allow_plural=not is_source_file):
                return True

    # 5. Source-code files are code, not credential stores — final allow after
    #    all deny checks have run.
    if is_source_file:
        return False

    return False
