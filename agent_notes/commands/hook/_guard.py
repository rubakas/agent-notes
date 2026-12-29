"""Credential guard — pure functions that detect attempts to read credential files.

All logic here is stateless: it only inspects tool_name and tool_input strings
and never reads file contents, makes network calls, or produces side effects.

A Bash line is judged command by command. The whole-line token scan is the base: every
path-shaped token, and every piece of one, is checked. An exemption applies only where the
parse is certain (a grep pattern, an exclude glob, echo text, a heredoc of prose). When the line
cannot be parsed, or a segment holds a substitution, nothing is exempt.

The entry-point function _guard_credentials lives in __init__.py so that
``patch("agent_notes.commands.hook.evaluate_credential_access", ...)``
intercepts its call correctly in tests.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from functools import lru_cache
from typing import Optional

from ...services.sensitive_paths import (  # noqa: F401 — re-exported for the hook package and its tests
    _CREDENTIAL_BASENAME_PATTERNS,
    _CREDENTIAL_SEGMENT_KEYWORDS,
    _HARD_SECRET_EXTS,
    _SEG_SEPS,
    _SOURCE_EXTS,
    _SSH_KEY_BASENAME,
    _TEMPLATE_MARKERS,
    CredentialMatch,
    _is_template_file,
    _keyword_in_segment,
    credential_match,
    glob_credential_match,
    is_credential_path,
)
from ._shell import (
    Segment, command_words, has_ansi_c_quote, mask_quoted, split_heredocs, split_segments, unmask, unquoted,
)


# ---------------------------------------------------------------------------
# Token scan (the base)
# ---------------------------------------------------------------------------

# Shell/quote/paren punctuation used to decompose compound tokens (e.g. the
# single shlex token "cat credentials.toml" inside a -c argument).
_TOKEN_SPLIT = re.compile(r"""[\s()'"<>|;&`]+""")
_SHELL_META = re.compile(r"""[()'"<>|;&`]""")
_FILE_EXTENSION = re.compile(r"\.\w{1,6}$")
# Suffixes longer than six characters that still name a secret file (secrets.staging, app.keystore).
_LONG_SECRET_SUFFIX = re.compile(r"\.(?:staging|production|development|keystore|truststore)$", re.IGNORECASE)

# POSIX shlex removes unquoted backslashes, so Windows paths are read from the raw text.
_WINDOWS_PATH_IN_TEXT = re.compile(r"""(?<![\w])([A-Za-z]:\\[^\s'"|;&<>()]+|\\\\[^\s'"|;&<>()]+)""")


@dataclass(frozen=True)
class Finding:
    """A credential match found in a command. `from_assignment` hides the name (it may hold a
    value); `conservative` marks matches from a line that could not be parsed."""

    match: CredentialMatch
    from_assignment: bool = False
    conservative: bool = False


def _is_path_shaped(token: str) -> bool:
    """Return True if token looks like a file-system path.

    A token is path-shaped when it contains a `/` (slash-separated path),
    starts with `.` (hidden file or relative ref), ends with a file
    extension (a dot followed by 1-6 alphanumeric characters), or is a bare
    SSH private key name (id_rsa).
    Non-path tokens like variable names, option arguments, or issue titles
    are not path-shaped and are not checked against credential patterns.
    """
    if not token:
        return False
    if "/" in token:
        return True
    if token.startswith("."):
        return True
    return bool(
        _FILE_EXTENSION.search(token) or _LONG_SECRET_SUFFIX.search(token) or _SSH_KEY_BASENAME.match(token)
    )


def _strip_token_punctuation(token: str) -> str:
    """Strip surrounding shell metacharacters that shlex may leave on a token.

    Handles: leading < > ' " ( and trailing ) ' " so that tokens like
    `'.env)'`, `<.env`, `"< .env`, `$(cat .env)` pass through to path check.
    """
    return token.strip("<>()'\"`")


# A name with none of these cannot be a credential path: it has no dot or slash and holds no keyword
# or key name. Checked first because most candidates of a long line are plain words.
_NAME_HINTS = ("credential", "secret", "token", "apikey", "auth-key", "private-key", "id_", "ssh_host")


def _may_be_credential(c: str) -> bool:
    if "." in c or "/" in c or "\\" in c:
        return True
    lower = c.lower()
    return any(hint in lower for hint in _NAME_HINTS)


def _candidate_finding(candidate: str, from_assignment: bool = False) -> Optional[Finding]:
    c = _strip_token_punctuation(candidate)
    if not c or not _may_be_credential(c) or not _is_path_shaped(c):
        return None
    match = credential_match(c, strict=False)
    if match is None:
        return None
    return Finding(match, from_assignment or "=" in c)


def _is_path_like(text: str) -> bool:
    """A token with spaces is one path only when it looks like one."""
    if text.startswith(("/", "~", "./", "../")):
        return True
    if _FILE_EXTENSION.search(text.rsplit("/", 1)[-1]):
        return True
    match = credential_match(text)
    return match is not None and match.kind == "named"


def _scan_token(token: str, in_code: bool = False) -> list[Finding]:
    """Findings for one shlex token: the token, its pieces, `REV:path` parts and `key=value` values.

    A token with whitespace AND another shell metacharacter is inline code: only its pieces are
    checked. A spaced token without metacharacters is checked whole only when it looks like a path.
    Inside code, a token with metacharacters is checked by its pieces only and `=` is not split.
    """
    cleaned = _strip_token_punctuation(token)
    if not cleaned:
        return []
    has_space = bool(re.search(r"\s", cleaned))
    has_meta = bool(_SHELL_META.search(cleaned))
    inline = has_space and has_meta

    bases: list[str] = []
    if not inline and not (in_code and has_meta) and (not has_space or _is_path_like(cleaned)):
        bases.append(cleaned)
    if _TOKEN_SPLIT.search(cleaned):
        bases.extend(_TOKEN_SPLIT.split(cleaned))

    # Every candidate of a key=value token may hold part of the value, so none may be shown.
    assigned = "=" in cleaned
    candidates: list[str] = []
    for base in bases:
        candidates.append(base)
        if ":" in base:
            candidates.extend(base.split(":"))
    if assigned and not inline and not in_code:
        value = cleaned.partition("=")[2]
        if not re.search(r"\s", value):
            candidates.append(value)

    found = (_candidate_finding(c, assigned) for c in dict.fromkeys(candidates))
    return [f for f in found if f is not None]


def _scan_tokens(tokens: list[str]) -> list[Finding]:
    return [f for token in tokens for f in _scan_token(token)]


def _conservative_findings(text: str) -> list[Finding]:
    """Today's whole-line scan: any match found here is a deny, never an ask."""
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    return [replace(f, conservative=True) for f in _scan_tokens(tokens)]


def _command_contains_credential_path(command: str) -> bool:
    """Return True if any path-shaped token in the command is a credential path.

    The conservative scan: no command is exempt. Tokenizes with shlex; on parse error falls back
    to whitespace splitting. Only tokens that look like file paths are checked — option values,
    issue titles, variable names, and other non-path tokens are skipped.

    Known non-goals (static string analysis cannot catch):
      - Variable-built paths: f=.env; cat $f  (path not present as literal)
      - Glob obfuscation: cat .e*              (glob expands at runtime)
    These are accepted limitations, not bugs.
    """
    return bool(_conservative_findings(command))


def _windows_findings(command: str) -> list[Finding]:
    found = []
    for hit in _WINDOWS_PATH_IN_TEXT.findall(command):
        match = credential_match(hit, strict=False)
        if match is not None:
            found.append(Finding(match))
    return found


# ---------------------------------------------------------------------------
# Code rule: inline code and heredoc bodies of interpreters, jq, sed, awk
# ---------------------------------------------------------------------------

def _string_literals(code: str) -> list[str]:
    """The text inside '…' and "…" in one pass. An unterminated literal runs to the end."""
    literals: list[str] = []
    i = 0
    n = len(code)
    while i < n:
        quote = code[i]
        if quote not in "'\"":
            i += 1
            continue
        j = i + 1
        while j < n and code[j] != quote:
            j += 2 if code[j] == "\\" else 1
        literals.append(code[i + 1:min(j, n)])
        i = j + 1
    return literals


def _code_findings(code: str) -> list[Finding]:
    """String literals count for any kind of match; everything else only for named files.

    So `open('.env')` and `x.pem` are caught while `user.token` and `/token|password/i` are not.
    """
    found: list[Finding] = []
    for literal in _string_literals(code):
        for piece in literal.split():
            found.extend(_scan_token(piece, in_code=True))
    for piece in _TOKEN_SPLIT.split(code):
        finding = _candidate_finding(piece)
        if finding is not None and finding.match.kind == "named":
            found.append(finding)
    return found


@dataclass(frozen=True)
class _ScriptSpec:
    """Options of a tool whose first positional is a program: those that carry the program, a
    file, or another value (name -> how many values)."""

    program: frozenset
    files: frozenset
    values: dict


def _split_program(spec: _ScriptSpec, args: list[str]) -> tuple[list[str], list[str]]:
    """Return (program texts, remaining arguments). Remaining arguments are checked as files."""
    programs: list[str] = []
    rest: list[str] = []
    positionals: list[str] = []
    explicit = False
    i = 0
    n = len(args)
    while i < n:
        tok = args[i]
        i += 1
        if tok == "--":
            positionals.extend(args[i:])
            break
        if tok.startswith("--"):
            opt, eq, val = tok.partition("=")
            count = 1 if eq else (1 if opt in spec.program or opt in spec.files else spec.values.get(opt, 0))
            values = [val] if eq else args[i:i + count]
            i += 0 if eq else len(values)
            explicit = explicit or opt in spec.program or opt in spec.files
            (programs if opt in spec.program else rest).extend(values)
            continue
        if tok.startswith("-") and len(tok) > 1:
            for j, letter in enumerate(tok[1:], start=2):
                opt = "-" + letter
                if opt not in spec.program and opt not in spec.files and opt not in spec.values:
                    continue
                count = spec.values.get(opt, 1)
                attached = tok[j:]
                values = [attached] if attached else args[i:i + count]
                i += 0 if attached else len(values)
                explicit = explicit or opt in spec.program or opt in spec.files
                (programs if opt in spec.program else rest).extend(values)
                break
            continue
        positionals.append(tok)
    if not explicit and positionals:
        programs.append(positionals.pop(0))
    return programs, rest + positionals


_JQ = _ScriptSpec(
    frozenset(), frozenset({"-f", "--from-file"}),
    {"--arg": 2, "--argjson": 2, "--slurpfile": 2, "--rawfile": 2, "--indent": 1, "-L": 1},
)
_SED = _ScriptSpec(
    frozenset({"-e", "--expression"}), frozenset({"-f", "--file"}), {"-l": 1, "--line-length": 1},
)
_AWK = _ScriptSpec(
    frozenset(), frozenset({"-f", "--file"}),
    {"-F": 1, "-v": 1, "--assign": 1, "--field-separator": 1},
)
_SCRIPT_TOOLS = {"jq": _JQ, "sed": _SED, "awk": _AWK, "gawk": _AWK, "mawk": _AWK}

_INTERPRETER = re.compile(r"^(python[\d.]*|ruby|node|perl|php|deno|bun)$")
_CODE_FLAGS = frozenset({"-c", "-e", "-r", "--eval"})
_CLUSTER_WITH_E = re.compile(r"^-[A-Za-z]*e$")


def _inline_code(name: str, args: list[str]) -> tuple[list[str], list[str]]:
    """Return (code texts, remaining arguments) for an interpreter command line."""
    codes: list[str] = []
    rest: list[str] = []
    i = 0
    n = len(args)
    while i < n:
        tok = args[i]
        i += 1
        is_flag = (
            tok in _CODE_FLAGS
            or (name == "perl" and tok == "-E")
            or (name in ("perl", "ruby") and _CLUSTER_WITH_E.match(tok))
        )
        if is_flag and i < n:
            codes.append(args[i])
            i += 1
        elif tok.startswith("--eval="):
            codes.append(tok.partition("=")[2])
        else:
            rest.append(tok)
    return codes, rest


# ---------------------------------------------------------------------------
# Exempt arguments: excludes, patterns, messages, echo text
# ---------------------------------------------------------------------------

_EXCLUDE_OPTIONS = frozenset({"--exclude", "--exclude-dir"})
_GLOB_OPTIONS = frozenset({"--iglob", "--glob", "-g"})


def _is_exempt_value(option: str, value: str) -> bool:
    """An exclude or negated glob names what to skip, not what to read. `--exclude-from` and
    `--include` are not here: they name or select files."""
    return option in _EXCLUDE_OPTIONS or (option in _GLOB_OPTIONS and value.startswith("!"))


def _is_exclude_pathspec(token: str) -> bool:
    return token.startswith((":!", ":^", ":(exclude", ":(top,exclude"))


def _drop_excludes(args: list[str]) -> list[str]:
    kept: list[str] = []
    i = 0
    n = len(args)
    while i < n:
        tok = args[i]
        i += 1
        opt, eq, val = tok.partition("=")
        if _is_exclude_pathspec(tok) or tok.startswith("-g!") or (eq and _is_exempt_value(opt, val)):
            continue
        if not eq and (opt in _EXCLUDE_OPTIONS or opt in _GLOB_OPTIONS) and i < n and _is_exempt_value(opt, args[i]):
            i += 1
            continue
        kept.append(tok)
    return kept


@dataclass(frozen=True)
class _GrepSpec:
    short_arg: str
    short_flag: str
    long_arg: frozenset
    long_flag: frozenset


_GREP = _GrepSpec(
    "efmABCdD",
    "EFGPiyvwxcLloqsbHhnTZaIrRuUzV",
    frozenset({
        "--regexp", "--file", "--max-count", "--context", "--after-context", "--before-context",
        "--devices", "--directories", "--label", "--exclude", "--include", "--exclude-dir",
        "--exclude-from", "--binary-files",
    }),
    frozenset({
        "--extended-regexp", "--fixed-strings", "--basic-regexp", "--perl-regexp", "--ignore-case",
        "--no-ignore-case", "--word-regexp", "--line-regexp", "--invert-match", "--count",
        "--files-with-matches", "--files-without-match", "--only-matching", "--quiet", "--silent",
        "--no-messages", "--line-number", "--with-filename", "--no-filename", "--byte-offset",
        "--initial-tab", "--null", "--null-data", "--text", "--recursive", "--dereference-recursive",
        "--no-group-separator", "--line-buffered", "--unix-byte-offsets", "--binary", "--help",
        "--version", "--color", "--colour",
    }),
)
_RG = _GrepSpec(
    "efgtTmACBjMrE",
    "abcFhHiIlLnNopPqsSuUvVwxz0",
    frozenset({
        "--glob", "--iglob", "--type", "--type-not", "--max-count", "--replace", "--pre", "--pre-glob",
        "--encoding", "--max-columns", "--threads", "--regexp", "--file", "--context",
        "--after-context", "--before-context", "--ignore-file", "--sort", "--sortr", "--color",
        "--max-depth", "--max-filesize", "--type-add", "--type-clear", "--colors", "--engine",
        "--path-separator", "--context-separator", "--field-match-separator", "--dfa-size-limit",
        "--regex-size-limit",
    }),
    frozenset({
        "--hidden", "--no-hidden", "--no-ignore", "--no-ignore-vcs", "--no-ignore-dot",
        "--no-ignore-parent", "--no-ignore-global", "--no-ignore-exclude", "--no-ignore-files",
        "--no-messages", "--no-ignore-messages", "--no-config", "--no-filename", "--with-filename",
        "--no-heading", "--heading", "--no-line-number", "--line-number", "--files",
        "--files-with-matches", "--files-without-match", "--count", "--count-matches", "--column",
        "--no-column", "--byte-offset", "--case-sensitive", "--ignore-case", "--smart-case",
        "--fixed-strings", "--follow", "--invert-match", "--json", "--line-regexp", "--word-regexp",
        "--only-matching", "--pretty", "--quiet", "--stats", "--trim", "--no-trim", "--text", "--null",
        "--null-data", "--multiline", "--multiline-dotall", "--pcre2", "--no-pcre2", "--binary",
        "--unrestricted", "--search-zip", "--crlf", "--vimgrep", "--passthru", "--type-list",
        "--version", "--help", "--sort-files", "--line-buffered", "--block-buffered", "--one-file-system",
    }),
)
_GIT_GREP = _GrepSpec(
    "efmABC",
    "aIivwHhEGPFnlLocpWqz",
    frozenset({"--max-depth", "--threads", "--context", "--after-context", "--before-context"}),
    frozenset({
        "--cached", "--no-index", "--untracked", "--exclude-standard", "--no-exclude-standard",
        "--recurse-submodules", "--text", "--ignore-case", "--word-regexp", "--invert-match",
        "--full-name", "--extended-regexp", "--basic-regexp", "--perl-regexp", "--fixed-strings",
        "--line-number", "--column", "--files-with-matches", "--name-only", "--files-without-match",
        "--only-matching", "--count", "--null", "--heading", "--break", "--show-function",
        "--function-context", "--quiet", "--and", "--or", "--not", "--all-match", "--no-color",
        "--color", "--no-recursive", "--recursive", "--textconv", "--no-textconv",
    }),
)
_GREP_SPECS = {"grep": _GREP, "egrep": _GREP, "fgrep": _GREP, "rg": _RG}
_SELECTING_GLOB_OPTIONS = frozenset({"--include", "-g", "--glob", "--iglob"})
_FIND_GLOB_TESTS = frozenset({"-name", "-iname", "-path", "-ipath", "-wholename"})
_PATTERN_OPTIONS = frozenset({"-e", "--regexp"})
_PATTERN_FILE_OPTIONS = frozenset({"-f", "--file"})


def _parse_getopt(spec: _GrepSpec, args: list[str]) -> Optional[tuple[list[tuple[str, str]], list[str]]]:
    """Split a grep-style command line into (option, value) pairs and positionals.

    Returns None when an option is unknown or malformed: the position of the pattern is then
    not certain.
    """
    pairs: list[tuple[str, str]] = []
    positionals: list[str] = []
    i = 0
    n = len(args)
    while i < n:
        tok = args[i]
        i += 1
        if tok == "--":
            positionals.extend(args[i:])
            break
        if tok.startswith("--"):
            opt, eq, val = tok.partition("=")
            if opt == "--open-files-in-pager":
                return None
            if eq:
                pairs.append((opt, val))
            elif opt in spec.long_arg:
                if i >= n:
                    return None
                pairs.append((opt, args[i]))
                i += 1
            elif opt not in spec.long_flag:
                return None
            continue
        if tok.startswith("-") and len(tok) > 1:
            for j, letter in enumerate(tok[1:], start=2):
                if letter in spec.short_arg:
                    value = tok[j:]
                    if not value:
                        if i >= n:
                            return None
                        value = args[i]
                        i += 1
                    pairs.append(("-" + letter, value))
                    break
                if letter not in spec.short_flag and not letter.isdigit():
                    return None
            continue
        positionals.append(tok)
    return pairs, positionals


def _grep_checks(spec: _GrepSpec, args: list[str]) -> list[tuple[str, str]]:
    """Check the files of a grep-style command. The pattern is not a file, so it is exempt:
    the value of -e, or else the first positional unless -f supplies the patterns."""
    parsed = _parse_getopt(spec, args)
    if parsed is None:
        return _arg_checks(args)
    pairs, positionals = parsed
    options = {opt for opt, _ in pairs}
    checks = [
        ("arg", value) for opt, value in pairs
        if opt not in _PATTERN_OPTIONS and not _is_exempt_value(opt, value)
    ]
    # The program expands these globs itself, so quoting does not hide them.
    checks += [
        ("glob", value) for opt, value in pairs
        if opt in _SELECTING_GLOB_OPTIONS and not value.startswith("!")
    ]
    if not options & (_PATTERN_OPTIONS | _PATTERN_FILE_OPTIONS):
        positionals = positionals[1:]
    return checks + _arg_checks([p for p in positionals if not _is_exclude_pathspec(p)])


def _arg_checks(tokens: list[str]) -> list[tuple[str, str]]:
    return [("arg", t) for t in tokens]


_GIT_GLOBAL_FLAGS = frozenset({"--no-pager", "--no-optional-locks"})


def _git_subcommand(args: list[str]) -> Optional[tuple[str, list[str], list[str]]]:
    """Return (subcommand, its arguments, the global options and subcommand before them).

    Only `--no-pager`, `--no-optional-locks` and `-C <dir>` may precede the subcommand; any other
    global option (such as `-c`) can run code, so the subcommand is then not known.
    """
    i = 0
    n = len(args)
    while i < n:
        tok = args[i]
        if tok in _GIT_GLOBAL_FLAGS:
            i += 1
        elif tok == "-C" and i + 1 < n:
            i += 2
        elif tok.startswith("-"):
            return None
        else:
            return tok, args[i + 1:], args[:i + 1]
    return None


# What `git log`, `git status`, ... may be given while still only listing names and metadata.
_GIT_METADATA_FLAGS = {
    "log": (
        "--oneline", "--format=*", "--pretty=*", "-n", "--max-count=*", "--stat", "--name-only",
        "--name-status", "--follow", "--all", "--since=*", "--until=*", "--after=*", "--before=*",
        "--author=*", "--grep=*", "--date=*", "--reverse", "--no-merges", "--merges", "--decorate*",
        "--graph", "--abbrev-commit", "--first-parent",
    ),
    "check-ignore": ("-v", "--verbose", "-q", "--quiet", "-n", "--non-matching", "--no-index"),
    "ls-files": (
        "-c", "--cached", "-d", "--deleted", "-m", "--modified", "-o", "--others", "-i", "--ignored",
        "-s", "--stage", "-t", "-v", "--full-name", "--error-unmatch", "--exclude=*", "-x",
        "--exclude-standard", "-z", "--directory", "--no-empty-directory",
    ),
    "status": (
        "-s", "--short", "-b", "--branch", "--porcelain*", "--long", "-u*", "--untracked-files*",
        "--ignored*", "-z", "--show-stash", "--ahead-behind", "--no-ahead-behind",
    ),
}
_GIT_FLAGS_WITH_VALUE = {"log": frozenset({"-n"}), "ls-files": frozenset({"-x"})}
_DIGIT_FLAG = re.compile(r"^-\d+$")


def _is_git_metadata(name: str, args: list[str]) -> bool:
    if name != "git":
        return False
    parsed = _git_subcommand(args)
    if parsed is None or parsed[0] not in _GIT_METADATA_FLAGS:
        return False
    sub, rest, _ = parsed
    allowed = _GIT_METADATA_FLAGS[sub]
    with_value = _GIT_FLAGS_WITH_VALUE.get(sub, frozenset())
    skip = False
    for tok in rest:
        if skip:
            skip = False
        elif tok == "--":
            return True
        elif not tok.startswith("-") or tok == "-":
            continue
        elif tok in with_value:
            skip = True
        elif not (any(fnmatchcase(tok, pat) for pat in allowed) or (sub == "log" and _DIGIT_FLAG.match(tok))):
            return False
    return True


_GIT_TEXT_SUBCOMMANDS = frozenset({"commit", "tag", "merge", "revert", "stash"})
_GIT_MESSAGE_CLUSTER = re.compile(r"^-[A-Za-z]*m$")
_GH_TEXT_OPTIONS = frozenset({"--title", "-t", "--body", "-b", "--notes"})


def _drop_message_values(args: list[str], options: frozenset, cluster: bool = False) -> list[str]:
    """Drop the free text given to git commit -m, gh --title and the like: text is not a file."""
    kept: list[str] = []
    i = 0
    n = len(args)
    while i < n:
        tok = args[i]
        i += 1
        opt, eq, _ = tok.partition("=")
        if eq and opt in options:
            continue
        if tok in options or (cluster and _GIT_MESSAGE_CLUSTER.match(tok)):
            i += 1
            continue
        kept.append(tok)
    return kept


_REDIRECT = re.compile(r"[<>]")


def _echo_checks(args: list[str]) -> list[tuple[str, str]]:
    """The text echo prints is data. From the first redirect on, the targets are checked."""
    for i, tok in enumerate(args):
        if _REDIRECT.search(tok):
            return _arg_checks(args[i:])
    return []


_METADATA_COMMANDS = frozenset({"test", "[", "[[", "ls", "stat"})
_FIND_ACTIONS = frozenset({
    "-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls",
    "-files0-from",
})
# `file` reads file names or magic rules from files with -f and -m: both echo lines in errors.
_FILE_SHORT_FLAGS = frozenset("biILhnNprszZkE")
_FILE_LONG_FLAGS = frozenset({
    "--brief", "--mime", "--mime-type", "--mime-encoding", "--dereference", "--no-dereference",
    "--keep-going", "--special-files", "--uncompress", "--preserve-date",
})


def _is_file_metadata(args: list[str]) -> bool:
    for tok in args:
        if tok == "--":
            return True
        if tok.startswith("--"):
            if tok not in _FILE_LONG_FLAGS:
                return False
        elif tok.startswith("-") and len(tok) > 1 and not set(tok[1:]) <= _FILE_SHORT_FLAGS:
            return False
    return True


def _is_metadata(name: str, args: list[str]) -> bool:
    """Commands that report existence or names but never file contents."""
    if name == "find":
        return not _FIND_ACTIONS.intersection(args)
    if name == "file":
        return _is_file_metadata(args)
    return name in _METADATA_COMMANDS or _is_git_metadata(name, args)


_CREDENTIAL_DIR_NAMES = frozenset({".ssh", ".aws", ".gnupg", ".kube", ".docker"})


def _credential_dir_in(args: list[str]) -> str:
    """Return the credential folder named in a cd target, or ''."""
    for arg in args:
        parts = [p.lower() for p in re.split(r"[\\/]", arg)]
        for i, part in enumerate(parts):
            if part in _CREDENTIAL_DIR_NAMES:
                return part
            if part == ".config" and parts[i + 1:i + 2] == ["gh"]:
                return ".config/gh"
    return ""


def _segment_checks(name: str, args: list[str], data_ok: bool, piped_out: bool) -> list[tuple[str, str]]:
    """What to check in one segment: ("arg", token) is scanned as a file operand and
    ("code", text) by the code rule. Whatever is left out is exempt."""
    if name in ("echo", "printf") and data_ok and not piped_out and not _stores_into_variable(name, args):
        return _echo_checks(args)
    if name in ("echo", "printf"):
        # printf and `echo -e` turn `\\0` and `\\n` into separators: `.env\\0` is the name `.env`.
        args = args + [piece for a in args for piece in re.split(r"\\[0-9a-z]*", a) if piece and piece != a]
    if name in _GREP_SPECS:
        return _grep_checks(_GREP_SPECS[name], args)
    if name == "git":
        return _git_checks(args, data_ok)
    if name == "gh" and data_ok:
        args = _drop_message_values(args, _GH_TEXT_OPTIONS)
    codes: list[str] = []
    if _INTERPRETER.match(name):
        codes, args = _inline_code(name, args)
    elif name in _SCRIPT_TOOLS:
        codes, args = _split_program(_SCRIPT_TOOLS[name], args)
    operands = [o for c in codes for o in _sed_file_operands(c)] if name == "sed" else []
    globs = [("glob", args[i + 1]) for i, a in enumerate(args[:-1]) if name == "find" and a in _FIND_GLOB_TESTS]
    return [("code", c) for c in codes] + globs + _arg_checks(operands + _drop_excludes(args))


# sed commands that read or write a named file: r, R, w, W and e (which runs a command).
_SED_FILE_COMMAND = re.compile(r"(?:^|[\s;{}!/$\d])[rRwWe]\s+([^\s;}]+)")


def _sed_file_operands(script: str) -> list[str]:
    return _SED_FILE_COMMAND.findall(script)


def _stores_into_variable(name: str, args: list[str]) -> bool:
    """`printf -v var text` keeps its text for a later command to use as a file name."""
    return name == "printf" and bool(args) and args[0].startswith("-v")


def _git_checks(args: list[str], data_ok: bool) -> list[tuple[str, str]]:
    parsed = _git_subcommand(args)
    if parsed is None:
        return _arg_checks(_drop_excludes(args))
    sub, rest, head = parsed
    # Git expands pathspecs itself, quoted or not.
    pathspecs = [("glob", t) for t in rest[rest.index("--") + 1:] if not _is_exclude_pathspec(t)] if "--" in rest else []
    if sub == "grep":
        return _arg_checks(head) + _grep_checks(_GIT_GREP, rest) + pathspecs
    if data_ok and sub in _GIT_TEXT_SUBCOMMANDS:
        rest = _drop_message_values(rest, frozenset({"-m", "--message"}), cluster=True)
    return _arg_checks(head) + _arg_checks(_drop_excludes(rest)) + pathspecs


# ---------------------------------------------------------------------------
# Line assessment
# ---------------------------------------------------------------------------

# Commands that run text as commands. Data handed to them is code.
_EVALUATORS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish", "eval", "source", ".", "xargs"})
# Sourcing a script runs that script, not the other words on the line: it is an evaluator for its
# own here-string or heredoc, but does not make the rest of the line code.
_LINE_EVALUATORS = _EVALUATORS - {"source", "."}
# Commands that only store or print the text of a heredoc.
_HEREDOC_SINKS = frozenset({
    "cat", "tee", "git", "gh", "glab", "wc", "sort", "uniq", "head", "tail", "tr", "base64",
    "echo", "printf", "cd", "mkdir", "touch", "mail", "mailx",
})
_SUBSTITUTION_MARKERS = ("$(", "`", "<(", ">(")


@dataclass(frozen=True)
class _ParsedSegment:
    segment: Segment
    tokens: list[str]          # without redirects
    raw: list[str]             # as the shell split them
    name: str
    args: list[str]
    word: str                  # the command word as written (may hold a path)
    targets: list[str]         # redirect targets
    herestrings: list[str]
    writes: bool               # stdout goes to a real file
    written: list[str]         # every file a redirect writes
    glob_words: frozenset      # tokens that held an unquoted glob character


_REDIRECT_TOKEN = re.compile(r"^(?P<fd>\d*|&)(?P<op><<<|<<-?|<>|>>|>\||>&|<&|>|<)(?P<rest>.*)$", re.DOTALL)
_REDIRECT_OPERATOR = re.compile(r"(?:(?<![\w.-])\d+|&)?(?:<<<|<<-?|<>|>>|>\||>&|<&|>|<)")
_WRITE_OPERATORS = frozenset({">", ">>", ">|", ">&"})
_GLOB_CHARACTER = re.compile(r"[*?\[{]")
_ASSIGNMENT_WORD = re.compile(r"^[A-Za-z_]\w*\+?=")


def _split_redirects(tokens: list[str]) -> tuple[list[str], list[str], list[str], bool, list[str]]:
    """Pull redirects out of a token list: (other tokens, targets, here-string words, whether
    stdout goes to a real file, files written). Only unquoted redirects are in `tokens`."""
    kept: list[str] = []
    targets: list[str] = []
    herestrings: list[str] = []
    written: list[str] = []
    writes = False
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        i += 1
        match = _REDIRECT_TOKEN.match(tok)
        if match is None:
            kept.append(tok)
            continue
        fd, op, target = match.group("fd"), match.group("op"), match.group("rest")
        if not target and i < n:
            target = tokens[i]
            i += 1
        if op in ("<&", ">&") and (target.isdigit() or target == "-"):
            continue  # fd duplication, not a file
        if op == "<<<":
            herestrings.append(target)
        elif not op.startswith("<<"):
            targets.append(target)
            if op in _WRITE_OPERATORS and target != "/dev/null":
                written.append(target)
                writes = writes or fd in ("", "1", "&")
    return kept, targets, herestrings, writes, written


def _parse_segments(segments: list[Segment]) -> Optional[list[_ParsedSegment]]:
    parsed = []
    for seg in segments:
        text = mask_quoted(seg.text)
        if not seg.uncertain:
            # Every unquoted redirect operator becomes a word of its own, so `grep .<.env` has a target.
            text = _REDIRECT_OPERATOR.sub(lambda m: f" {m.group()} ", text)
        try:
            masked = shlex.split(text)
        except ValueError:
            return None
        glob_words = frozenset(unmask(t) for t in masked if _GLOB_CHARACTER.search(t))
        raw = [unmask(t) for t in masked]
        kept, targets, herestrings, writes, written = _split_redirects(masked)
        tokens = [unmask(t) for t in kept]
        name, args = command_words(tokens)
        word = tokens[len(tokens) - len(args) - 1] if name else ""
        parsed.append(_ParsedSegment(
            seg, tokens, raw, name, args, word, [unmask(t) for t in targets],
            [unmask(t) for t in herestrings], writes, [unmask(t) for t in written], glob_words,
        ))
    return parsed


def _run_checks(checks: list[tuple[str, str]], glob_words: frozenset = frozenset()) -> list[Finding]:
    """Scan the checks. Globs are judged only for tokens that held an unquoted glob character."""
    found: list[Finding] = []
    for kind, text in checks:
        if kind == "code":
            found.extend(_code_findings(text))
            continue
        if kind == "glob":
            glob = glob_credential_match(text)
            if glob is not None:
                found.append(Finding(glob))
            continue
        found.extend(_scan_token(text))
        if text in glob_words and not _ASSIGNMENT_WORD.match(text):
            glob = glob_credential_match(text)
            if glob is not None:
                found.append(Finding(glob))
    return found


def _substitution_texts(body: str) -> list[str]:
    """The commands inside `$(…)` and backticks: all an unquoted heredoc can run."""
    texts = re.findall(r"`([^`]*)`", body)
    depth = 0
    start = 0
    # One pass; only the outermost substitutions are kept, since scanning one covers those inside.
    for m in re.finditer(r"\$\(|\)", body):
        if m.group() == "$(":
            if depth == 0:
                start = m.end()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                texts.append(body[start:m.start()])
    if depth:
        texts.append(body[start:])
    return texts


@lru_cache(maxsize=256)
def _owner_commands(line: Optional[str]) -> Optional[tuple[str, ...]]:
    """Names of the commands on the line that holds a heredoc operator, or None if unsure.

    A line that goes on (ends in a pipe, `&&`, `||` or a backslash) hands the body to a command
    on a later line, so it is not understood.
    """
    if line is None or line.rstrip().endswith(("|", "&&", "\\")):
        return None
    segments = split_segments(line)
    parsed = _parse_segments(segments) if segments else None
    if parsed is None:
        return None
    # A sourced script takes the heredoc only when the operator is on its own command.
    return tuple(p.name for p in parsed if p.name not in (".", "source") or "<<" in p.segment.text)


def _heredoc_findings(text: str, heredocs: list, evaluator: bool, data_ok: bool) -> list[Finding]:
    found: list[Finding] = []
    lines = text.split("\n")
    for heredoc in heredocs:
        owners = _owner_commands(lines[heredoc.owner_line] if heredoc.owner_line < len(lines) else None)
        if owners is None or evaluator or _EVALUATORS.intersection(owners):
            found.extend(_conservative_findings(heredoc.body))
        elif any(_INTERPRETER.match(o) for o in owners):
            found.extend(_code_findings(heredoc.body))
        elif data_ok and _HEREDOC_SINKS.issuperset(owners) and heredoc.quoted:
            continue
        elif data_ok and _HEREDOC_SINKS.issuperset(owners):
            for sub in _substitution_texts(heredoc.body):
                found.extend(_conservative_findings(sub))
        else:
            found.extend(_conservative_findings(heredoc.body))
            # Text that may be run as code: its string literals count too (`readFile('.env','utf8')`).
            found.extend(_code_findings(heredoc.body))
    return found


@dataclass(frozen=True)
class _Line:
    """What is true of the whole line, and so limits what a segment may be exempt from."""

    data_ok: bool      # text is data: no evaluator, no substitution, nothing written then run
    skip_ok: bool      # metadata commands may be skipped
    group_piped: bool  # a `( … ) |` or `{ … } |` makes every segment piped


# Commands that only filter or count what they are fed. Not sed or awk (they can run commands),
# not xargs or a shell (they would run the names they are given).
_INERT_SINKS = frozenset({
    "head", "tail", "wc", "sort", "uniq", "cut", "tr", "column", "nl", "less", "more", "cat", "tac",
    "rev", "grep", "egrep", "fgrep",
})


def _feeds_only_inert(parsed: list[_ParsedSegment], index: int) -> bool:
    """True when the pipeline that segment `index` feeds ends in inert commands only."""
    j = index
    while j < len(parsed) and parsed[j].segment.piped_out:
        j += 1
        if j >= len(parsed) or not _is_inert(parsed[j]):
            return False
    return True


# Options with which a sort or wc reads the named files, or runs a program.
_FILE_READING_OPTIONS = ("--files0-from", "--compress-program")


def _is_inert(p: _ParsedSegment) -> bool:
    return (
        p.name in _INERT_SINKS
        and not p.written
        and not any(arg.startswith(_FILE_READING_OPTIONS) for arg in p.args)
    )


def _assess_segments(parsed: list[_ParsedSegment], line: _Line) -> list[Finding]:
    found: list[Finding] = []
    cd_folder = ""
    cd_count = 0
    metadata_count = 0
    for index, p in enumerate(parsed):
        seg = p.segment
        if seg.uncertain:
            found.extend(_scan_tokens(p.raw))
            continue
        piped = seg.piped_out or line.group_piped
        feeds_inert = seg.piped_out and not line.group_piped and _feeds_only_inert(parsed, index)
        if line.skip_ok and (not piped or feeds_inert) and not p.writes and _is_metadata(p.name, p.args):
            metadata_count += 1
            continue
        found.extend(_run_checks(_arg_checks(p.targets), p.glob_words))
        if p.name in ("cd", "pushd") and _credential_dir_in(p.args):
            cd_folder = cd_folder or _credential_dir_in(p.args)
            cd_count += 1
            continue
        found.extend(_scan_tokens(p.tokens[:len(p.tokens) - len(p.args)]))
        found.extend(_run_checks(_segment_checks(p.name, p.args, line.data_ok, piped), p.glob_words))
    if cd_folder and len(parsed) > cd_count + metadata_count:
        found.append(Finding(CredentialMatch("cd into credential folder", "named", cd_folder)))
    return found


_MAX_COMMAND_LENGTH = 65536
_TOO_LONG = Finding(CredentialMatch("command too long to check", "named", ""), conservative=True)
# `name()` and `function name` redefine a command; `alias` too. Nothing on such a line can be trusted.
_FUNCTION_OR_ALIAS = re.compile(r"(?:^|[\s;&|(){}])(?:[\w.:-]+\s*\(\s*\)|(?:function|alias)\s)")
# A pipe after the end of a compound command (`done`, `fi`, `esac`, `)`, `}`), redirects allowed
# in between: the whole compound command feeds the pipe.
_GROUP_PIPE = re.compile(r"(?:\bdone|\bfi|\besac|[)}])(?:\s*(?:\d*|&)[<>]+&?[^\s|;&()<>]*)*\s*\|(?!\|)")
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_SUBSTITUTED_WORD = re.compile(r"^[<>$]?\(+(.*)")
# Programs that run a file or a script: a file written on the same line may be what they run.
_RUNNER = re.compile(r"^(?:python[\d.]*|node|ruby|perl|php|deno|bun|tsx|ts-node|sh|bash|zsh|dash|ksh|awk|gawk|mawk|make)$")
_NAME_READERS = frozenset({"read", "mapfile", "readarray"})
# Commands that show, create or move a file without taking names out of it: naming a written
# file in one of them does not make the file a list of names to use.
_FILE_HANDLERS = frozenset({
    "touch", "mkdir", "ls", "stat", "test", "[", "[[", "file", "chmod", "chown", "rm", "cd", "wc",
    "head", "tail", "diff", "cmp", "cat", "less", "more", "git", "echo", "printf", "grep", "rg", "sed",
})
_MAX_EVALUATION_DEPTH = 2
_ENV_SPLIT_OPTION = re.compile(r"^(?:--split-string|-[A-Za-z]*S)")


def _env_splits_string(tokens: list[str]) -> bool:
    """`env -S 'text'` runs text as a command line."""
    seen_env = False
    for tok in tokens:
        if tok.rsplit("/", 1)[-1] == "env":
            seen_env = True
        elif seen_env and _ENV_SPLIT_OPTION.match(tok):
            return True
    return False


def _conservative_line(command: str, found: list[Finding]) -> list[Finding]:
    return [replace(f, conservative=True) for f in found] + _conservative_findings(command)


def _assess_command(command: str, depth: int = 0) -> list[Finding]:
    """Every credential a Bash line may expose, judged command by command.

    The string given to `sh -c` or `eval` is assessed as a line of its own, to a depth of two.
    """
    if not command:
        return []
    if len(command) > _MAX_COMMAND_LENGTH:
        return [_TOO_LONG]
    found = _windows_findings(command)
    split = split_heredocs(command)
    if split is None:
        return _conservative_line(command, found)
    text, heredocs = split
    # `$'…'` quoting and redefined commands are not understood: the whole line is scanned.
    # Heredoc bodies are not looked at here: code in them may define functions all it likes.
    if has_ansi_c_quote(text) or _FUNCTION_OR_ALIAS.search(unquoted(text)):
        return _conservative_line(command, found)
    segments = split_segments(text)
    parsed = _parse_segments(segments) if segments is not None else None
    if parsed is None or any(_env_splits_string(p.raw) for p in parsed):
        return _conservative_line(command, found)

    evaluator = any(_LINE_EVALUATORS.intersection(_segment_names(p)) for p in parsed)
    last_argument = "$_" in text or "${_}" in text
    data_ok = not (
        evaluator or last_argument or _writes_then_uses(parsed)
        or any(m in text for m in _SUBSTITUTION_MARKERS)
    )
    skip_ok = not (evaluator or last_argument or any(_execs_with_redirect(p) for p in parsed))
    line = _Line(data_ok, skip_ok, bool(_GROUP_PIPE.search(unquoted(text))))
    found.extend(_assess_segments(parsed, line))
    for p in parsed:
        if evaluator or p.name in _EVALUATORS or p.name in _NAME_READERS:
            for word in p.herestrings:
                found.extend(_conservative_findings(word))
        for string in _evaluated_strings(p):
            found.extend(_assess_command(string, depth + 1) if depth < _MAX_EVALUATION_DEPTH
                         else _conservative_findings(string))
    found.extend(_heredoc_findings(text, heredocs, evaluator, data_ok))
    return found


def _segment_names(p: _ParsedSegment) -> set[str]:
    """The command of a segment, and the commands inside its `>( … )` and `<( … )` words."""
    names = {p.name}
    if p.segment.uncertain:
        for token in p.raw:
            match = _SUBSTITUTED_WORD.match(token)
            if match:
                names.add(match.group(1).rsplit("/", 1)[-1])
    return names


def _execs_with_redirect(p: _ParsedSegment) -> bool:
    """`exec > >(cmd)` redirects every later command: nothing after it can be trusted."""
    return bool(p.raw) and p.raw[0] == "exec" and any("<" in t or ">" in t for t in p.raw[1:])


def _evaluated_strings(p: _ParsedSegment) -> list[str]:
    """The command line given to `eval` or to `sh -c`."""
    if p.name == "eval":
        return [" ".join(p.args)] if p.args else []
    if p.name in _SHELLS:
        for i, arg in enumerate(p.args):
            if arg == "-c" or (arg.startswith("-") and not arg.startswith("--") and arg.endswith("c")):
                return p.args[i + 1:i + 2]
    return []


def _basenames(words: list[str]) -> set[str]:
    return {w.rsplit("/", 1)[-1] for w in words if w and not w.startswith("-")}


def _writes_then_uses(parsed: list[_ParsedSegment]) -> bool:
    """True when the line writes a file and also runs a program that could run it, or uses the
    file's name in another command (`echo .env > l; … < l`): text written there is then not data."""
    written = [_basenames(p.written + (p.args if p.name == "tee" else [])) for p in parsed]
    if not any(written):
        return False
    names_written = set().union(*written)
    if any(_runs_programs(p, names_written) for p in parsed):
        return True
    for i, names in enumerate(written):
        for j, p in enumerate(parsed):
            if j != i and not _is_harmless_handler(p) and any(_mentions(p, name) for name in names):
                return True
    return False


def _is_harmless_handler(p: _ParsedSegment) -> bool:
    """A command that shows, creates or edits a file in place, without taking names or code out of it."""
    if p.name not in _FILE_HANDLERS:
        return False
    if p.name == "sed":
        return not any(a in ("-f", "--file") or a.startswith("--file=") or (a[:1] == "-" and a[1:2] != "-" and "f" in a)
                       for a in p.args if a != "-i")
    return not any(a.startswith("--files0-from") for a in p.args)


def _mentions(p: _ParsedSegment, name: str) -> bool:
    """True when any word of the command names the file: plain, `--opt=name` or attached as in `-Tname`."""
    words = [a for a in p.args + p.targets if a not in p.written]
    for word in words:
        value = word.split("=", 1)[-1]
        if value.rsplit("/", 1)[-1] == name:
            return True
        if word[:1] == "-" and word[1:2] != "-" and word.endswith(name):
            return True
    return False


def _runs_programs(p: _ParsedSegment, written: set[str]) -> bool:
    if any(t.startswith("PATH=") for t in p.raw):
        return True
    if "/" in p.word and p.word.rsplit("/", 1)[-1] in written:
        return True
    if not (_RUNNER.match(p.name) or "/" in p.word or p.name in (".", "source")):
        return False
    # A runner is only a risk when it is given a file this line wrote (`python3 x.py`, `make -f x.mk`).
    stems = {w.split(".")[0] for w in written}
    return any(b in written or b.split(".")[0] in stems for b in _basenames(p.args))


def _bash_reads_credential(command: str) -> bool:
    """Return True if the Bash command may expose credential file contents.

    The line is split into commands; each is judged by what it does. A metadata command
    (test, ls, stat, file, find without actions, git log and the like) is skipped only when it
    is not piped onward and has no substitution. grep patterns, exclude globs, commit messages,
    echo text and heredoc prose are not files and are exempt; inline code is checked by the code
    rule. Anything that cannot be parsed is scanned whole.

    This function ONLY inspects the command string — it never reads file contents.
    """
    return bool(_assess_command(command))


def _payload(decision: str, reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _deny_payload(reason: str) -> dict:
    """Return the Claude Code PreToolUse deny payload."""
    return _payload("deny", reason)


def _ask_payload(reason: str) -> dict:
    """Return the Claude Code PreToolUse payload that asks the user to confirm."""
    return _payload("ask", reason)


# Modes where a person can answer a prompt. Elsewhere (dontAsk, bypassPermissions, unknown) an
# "ask" would be turned into an allow or never be seen, so the match is a deny.
_ASK_MODES = frozenset({"default", "acceptEdits", "plan", "auto"})


def _is_weak(finding: Finding) -> bool:
    """A keyword only in a folder name: a guess, so a person may overrule it. A match from a line
    that could not be parsed is never weak."""
    return finding.match.kind == "keyword-folder" and not finding.conservative


def _decide(findings: list[Finding], advice: str, permission_mode: Optional[str]) -> Optional[dict]:
    """Deny on any strong finding. When all are weak, ask in modes where someone can answer."""
    if not findings:
        return None
    strong = [f for f in findings if not _is_weak(f)]
    shown = (strong or findings)[0]
    if shown.match.name:
        what = "an assignment value" if shown.from_assignment else f'"{shown.match.name}"'
        reason = f"Credential guard: matched {what} ({shown.match.rule}). {advice}"
    else:
        reason = f"Credential guard: {shown.match.rule}. Split it into smaller commands."
    if strong or permission_mode not in _ASK_MODES:
        return _deny_payload(reason)
    return _ask_payload(reason)


def _split_glob_list(glob: str) -> list[str]:
    """A Grep `glob` may hold several globs, split by spaces or by commas outside braces."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in glob:
        depth += (ch == "{") - (ch == "}" and depth > 0)
        if ch.isspace() or (ch == "," and depth == 0):
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return [p for p in parts if p]


def _grep_tool_findings(path: str, glob: str) -> list[Finding]:
    """The Grep tool names a folder and a glob apart: check each, and the two joined
    (`.docker` + `config.json` is `.docker/config.json`)."""
    globs = _split_glob_list(glob)
    candidates = [path, *globs]
    if path:
        candidates.extend(f"{path.rstrip('/')}/{g}" for g in globs)
    matches = [credential_match(c) or glob_credential_match(c) for c in candidates]
    return [Finding(m) for m in matches if m]


def evaluate_credential_access(
    tool_name: str, tool_input: dict, permission_mode: Optional[str] = None
) -> Optional[dict]:
    """Evaluate whether the tool call attempts to read a credential file.

    Returns a payload whose permissionDecision is "deny" or "ask", or None to allow.
    "ask" is only for a keyword matched in a folder name, and only when permission_mode is one
    where a person can answer (default, acceptEdits, plan, auto).

    This is a pure function with no side effects — it only inspects the
    tool_name and tool_input strings and never reads file contents or logs values.
    The reason names the matched file name and rule, never a full path, a command or a code body.

    Deny cases:
      - Read tool: file_path matches a credential pattern
      - Bash tool: a command on the line may expose a credential path
      - Grep tool: path or glob (alone or joined) targets a credential path, or the glob could
        match a credential file

    Allow cases:
      - Read of non-credential paths (and .env.example/.env.sample templates)
      - Bash with no credential path in a position that reads it
      - Grep on non-credential paths
      - Edit/Write/WebFetch — out of scope; not in matcher
      - Any other unrecognized tool

    Note: Edit and Write are intentionally excluded from the guard scope —
    writing to a credential path is not the same threat as reading it into
    model context. WebFetch is not path-based. Both are left to the prompt rule.
    """
    if tool_name == "Read":
        match = credential_match(tool_input.get("file_path", ""))
        return _decide(
            [Finding(match)] if match else [],
            "Use 'test -f' or 'ls' to verify file existence instead.",
            permission_mode,
        )

    if tool_name == "Bash":
        return _decide(
            _assess_command(tool_input.get("command", "")),
            "Use 'test -f <path>' to check existence without exposing contents.",
            permission_mode,
        )

    if tool_name == "Grep":
        # Grep can surface file contents; deny when path/glob targets a credential.
        # tool_input fields used by Claude Code's Grep: "path" and/or "glob".
        return _decide(
            _grep_tool_findings(tool_input.get("path") or "", tool_input.get("glob") or ""),
            "Credential file contents must not be surfaced.",
            permission_mode,
        )

    # All other tools: allow (hook matcher scopes to Read|Bash|Grep)
    return None
