"""Shell text helpers for the credential guard: heredocs, command segments, effective command.

Pure string functions with no imports from the guard. They are deliberately small, not a shell
parser: where the text is not certainly understood they return None or flag it `uncertain`, and
the guard then gives no exemption.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Heredoc:
    quoted: bool
    body: str
    owner_line: int  # line of the text without bodies that holds the `<<` operator


@dataclass(frozen=True)
class Segment:
    text: str
    piped_out: bool
    uncertain: bool


# `<<`, optional `-`, then a plain, quoted or backslash-escaped delimiter word. `<<<` is excluded
# by the caller. Delimiters with spaces or mixed quoting do not match: the body then stays in the
# text, where it is scanned like any other command text.
_HEREDOC_OP = re.compile(
    r"<<(-?)[ \t]*(?:(['\"])([A-Za-z_][\w.-]*)\2|\\([A-Za-z_][\w.-]*)|([A-Za-z_][\w.-]*))"
)

# What may directly follow a delimiter word. Anything else (`<<E"F"`, `<<'E'!`) makes the real
# delimiter something other than what was matched.
_DELIMITER_END = frozenset(" \t\n;&|()<>")


def _comment_starts(text: str, i: int) -> bool:
    return text[i] == "#" and (i == 0 or text[i - 1] in " \t\n;&|(")


def _consume_body(text: str, pos: int, delim: str, strip_tabs: bool) -> tuple[str, int] | None:
    """Read lines from pos until one equals delim. Return (body, position after the terminator)."""
    lines: list[str] = []
    while pos <= len(text):
        end = text.find("\n", pos)
        line_end = len(text) if end == -1 else end
        line = text[pos:line_end]
        if (line.lstrip("\t") if strip_tabs else line) == delim:
            return "\n".join(lines), (len(text) if end == -1 else end + 1)
        if end == -1:
            return None
        lines.append(line)
        pos = end + 1
    return None


def split_heredocs(command: str) -> tuple[str, list[Heredoc]] | None:
    """Cut heredoc bodies out of the command.

    Returns (text without the bodies, bodies in order), or None when a terminator is missing.
    The operator lines stay in the text. Operators inside quotes or comments are not heredocs.
    """
    out: list[str] = []
    heredocs: list[Heredoc] = []
    pending: list[tuple[str, bool, bool, int]] = []  # delimiter, strip_tabs, quoted, owner_line
    line_no = 0
    brace = 0
    quote = ""
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                out.append(command[i:i + 2])
                line_no += command[i + 1] == "\n"
                i += 2
                continue
            if ch == quote:
                quote = ""
            if ch == "\n":
                line_no += 1
            out.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            if command[i + 1] == "\n":
                line_no += 1
            out.append(command[i:i + 2])
            i += 2
            continue
        if ch in "'\"":
            quote = ch
        elif _comment_starts(command, i):
            end = command.find("\n", i)
            end = n if end == -1 else end
            out.append(command[i:end])
            i = end
            continue
        elif command.startswith("<<<", i):
            out.append("<<<")
            i += 3
            continue
        elif command.startswith(("${", "$["), i):
            brace += 1
            out.append(command[i:i + 2])
            i += 2
            continue
        elif ch in "}]" and brace:
            brace -= 1
        elif command.startswith("<<", i):
            if brace:
                return None  # a heredoc operator inside a parameter expansion: not understood
            match = _HEREDOC_OP.match(command, i)
            if match:
                if match.end() < n and command[match.end()] not in _DELIMITER_END:
                    return None
                delim = match.group(3) or match.group(4) or match.group(5)
                quoted = bool(match.group(2) or match.group(4))
                pending.append((delim, match.group(1) == "-", quoted, line_no))
                out.append(match.group(0))
                i = match.end()
                continue
        elif ch == "\n":
            out.append(ch)
            line_no += 1
            i += 1
            for delim, strip_tabs, quoted, owner in pending:
                consumed = _consume_body(command, i, delim, strip_tabs)
                if consumed is None:
                    return None
                body, i = consumed
                heredocs.append(Heredoc(quoted, body, owner))
            pending = []
            continue
        out.append(ch)
        i += 1
    if pending:
        return None
    return "".join(out), heredocs


_SUBSTITUTION_OPENERS = ("$(", "<(", ">(")

# Stand-ins for characters that are plain text where they are quoted, escaped or part of `${…}`:
# redirects and globs are only the UNQUOTED ones, and shlex forgets which is which.
_MASK = {"<": "\x01", ">": "\x02", "*": "\x03", "?": "\x04", "[": "\x05", "{": "\x06"}
_UNMASK = str.maketrans({v: k for k, v in _MASK.items()})


def mask_quoted(text: str) -> str:
    """Replace `< > * ? [ {` that are quoted or escaped by stand-ins, so that after shlex only
    unquoted ones are left as they were. `unmask` puts them back."""
    out: list[str] = []
    quote = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                out.append(ch + _MASK.get(text[i + 1], text[i + 1]))
                i += 2
                continue
            if ch == quote:
                quote = ""
            out.append(_MASK.get(ch, ch))
        elif ch == "\\" and i + 1 < n:
            out.append(ch + _MASK.get(text[i + 1], text[i + 1]))
            i += 2
            continue
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        elif ch == "{" and out and out[-1] == "$":
            out.append(_MASK[ch])
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def has_ansi_c_quote(text: str) -> bool:
    """True when `$'…'` starts outside quotes (a regex ending in `$'` inside quotes is not one)."""
    quote = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if ch == quote:
                quote = ""
        elif ch == "$" and text.startswith("'", i + 1):
            return True
        elif ch in "'\"":
            quote = ch
        i += 1
    return False


def unmask(text: str) -> str:
    return text.translate(_UNMASK)


def unquoted(text: str) -> str:
    """The text with comments and the insides of quotes removed."""
    text = strip_comments(text)
    out: list[str] = []
    quote = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and quote != "'":
            if not quote:
                out.append(text[i:i + 2])
            i += 2
            continue
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def strip_comments(text: str) -> str:
    """Remove `# …` comments (a `#` at the start of a word, outside quotes), keeping the newline.

    Done before quotes are paired, so an apostrophe in a comment cannot pair with one in the next.
    """
    out: list[str] = []
    quote = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                out.append(text[i:i + 2])
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue
        elif ch in "'\"":
            quote = ch
        elif _comment_starts(text, i):
            end = text.find("\n", i)
            i = n if end == -1 else end
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def split_segments(text: str) -> list[Segment] | None:
    """Split a command line into segments at `;`, `&&`, `||`, `|`, `&` and newline.

    Splits only outside quotes and outside `$(…)`, `<(…)` and `>(…)`. Returns None when a quote is
    left open: the line cannot be parsed. A segment holding a substitution or a backtick is marked
    uncertain.
    """
    text = strip_comments(text).replace("\\\n", "")
    segments: list[Segment] = []
    start = 0
    quote = ""
    depth = 0
    i = 0
    n = len(text)

    def cut(end: int, piped: bool) -> None:
        piece = text[start:end].strip()
        if piece:
            uncertain = "`" in piece or any(op in piece for op in _SUBSTITUTION_OPENERS)
            segments.append(Segment(piece, piped, uncertain))

    while i < n:
        ch = text[i]
        if ch == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in "'\"":
            quote = ch
        elif text.startswith(_SUBSTITUTION_OPENERS, i):
            depth += 1
            i += 2
            continue
        elif depth:
            if ch == ")":
                depth -= 1
        elif ch in ";\n()":
            cut(i, False)
            start = i + 1
        elif ch == "|" or ch == "&":
            prev = text[i - 1] if i else ""
            nxt = text[i + 1] if i + 1 < n else ""
            if prev in "<>" or (ch == "&" and nxt == ">"):
                i += 1  # redirect: >|  >&  <&  &>
                continue
            width = 2 if nxt == ch else 1
            cut(i, ch == "|" and width == 1)
            start = i + width
            i += width
            continue
        i += 1
    if quote:
        return None
    cut(n, False)
    return segments


_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*\+?=")
_KEYWORD_WORDS = frozenset({"{", "}", "(", ")", "!", "if", "then", "do", "else", "elif", "while", "until", "time"})

# Prefix commands and the options of theirs that take a separate argument.
_PREFIX_OPTIONS_WITH_ARG = {
    "sudo": frozenset({"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U", "-r", "-t"}),
    "doas": frozenset({"-u", "-C"}),
    "nohup": frozenset(),
    "nice": frozenset({"-n"}),
    "timeout": frozenset({"-s", "-k", "--signal", "--kill-after"}),
    "env": frozenset({"-u", "-C", "-S", "--unset", "--chdir", "--split-string"}),
    "command": frozenset(),
    "builtin": frozenset(),
    "exec": frozenset({"-a"}),
}


def _skip_prefix(name: str, tokens: list[str], i: int) -> int:
    """Return the index after a prefix command's own options (and, for timeout, its duration)."""
    with_arg = _PREFIX_OPTIONS_WITH_ARG[name]
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok == "--":
            i += 1
            break
        if name == "env" and _ASSIGNMENT.match(tok):
            i += 1
        elif tok.startswith("-") and len(tok) > 1:
            i += 2 if tok in with_arg else 1
        else:
            break
    if name == "timeout" and i < n:
        i += 1
    return i


def command_words(tokens: list[str]) -> tuple[str, list[str]]:
    """Return (effective command name, its arguments).

    Skips assignments, grouping and keyword words, and prefix commands such as sudo or env with
    their own options. The name has its directory removed (/usr/bin/cat becomes cat).
    """
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if _ASSIGNMENT.match(tok) or tok in _KEYWORD_WORDS:
            i += 1
            continue
        name = tok.rsplit("/", 1)[-1]
        if name not in _PREFIX_OPTIONS_WITH_ARG:
            return name, tokens[i + 1:]
        if name == "command" and i + 1 < n and tokens[i + 1] in ("-v", "-V"):
            return name, tokens[i + 1:]
        i = _skip_prefix(name, tokens, i + 1)
    return "", []
