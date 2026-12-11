"""Pure parsers for the vendor documentation pages the model catalog is built from.

Each parser takes the page text and returns ``(data, warnings)``. Nothing here
does I/O or prints. A page that lost its heading or table header, that yields no
rows, or whose price columns no longer parse in any row, raises ``SourceShapeError``
naming the URL and the anchor or column.
"""

from __future__ import annotations

import math
import re
from typing import Optional

CLAUDE_MODELS_URL = "https://platform.claude.com/docs/en/about-claude/models/overview.md"
CLAUDE_STATUS_URL = "https://platform.claude.com/docs/en/about-claude/model-deprecations.md"
CODEX_MODELS_URL = "https://developers.openai.com/codex/models.md"
OPENAI_PRICING_URL = "https://developers.openai.com/api/docs/pricing.md"

_CLAUDE_MODELS_HEADING = "## All models"
_CLAUDE_MODELS_HEADER = [
    "Model",
    "Capabilities: Context window",
    "Capabilities: Max output",
    "Base tokens: Input",
    "Base tokens: Output",
]
_CLAUDE_STATUS_HEADING = "## Model status"
_CLAUDE_STATUS_HEADER = ["API model name", "Current state", "Deprecated", "Tentative retirement date"]
_CODEX_HEADING = "## Recommended models"
_OPENAI_PRICING_HEADING = "### Standard pricing data"
_OPENAI_PRICING_HEADER = [
    "Model",
    "Short context input",
    "Short context output",
    "Short context cached input",
]

_ID_RE = re.compile(r"[a-z0-9][a-z0-9.\-]*")
_DATED_ID_RE = re.compile(r"-(\d{8}|\d{4}-\d{2}-\d{2})$")
_MAX_NAME_LEN = 80
# A published price outside (0, cap] USD per 1M tokens is a tampered or broken page,
# never a real rate: it becomes null so the model is never auto-selected.
MAX_PRICE_USD_PER_M = 1000.0
_MODEL_LINK_RE = re.compile(
    r"^\[([^\]]+)\]\(https://platform\.claude\.com/docs/en/models/([A-Za-z0-9.\-]+)/overview\)"
)
_PRICE_RE = re.compile(r"^(?:From\s+)?\$(\d+(?:\.\d+)?)\s*/\s*MTok$")
_CONTEXT_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([KM])\s+tokens$")
_USD_RE = re.compile(r"^\$(\d+(?:\.\d+)?)$")
_DATE_SUFFIX_RE = re.compile(r"-\d{8}$")
_SLUG_RE = re.compile(r'slug="([^"]*)"')
_STATES = ("Active", "Deprecated", "Retired")


class SourceShapeError(Exception):
    """A vendor page no longer has the heading, table header or rows we parse."""

    def __init__(self, url: str, anchor: str):
        self.url = url
        self.anchor = anchor
        super().__init__(f"{url}: missing {anchor}")


def _section(text: str, heading: str, url: str) -> list[str]:
    """Lines under *heading*, up to the next heading of the same or higher level."""
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == heading)
    except StopIteration:
        raise SourceShapeError(url, f"heading '{heading}'") from None
    level = len(heading) - len(heading.lstrip("#"))
    body: list[str] = []
    for line in lines[start + 1:]:
        match = re.match(r"^(#+)\s", line)
        if match and len(match.group(1)) <= level:
            break
        body.append(line)
    return body


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table_rows(lines: list[str], header: list[str], url: str) -> list[list[str]]:
    """Cell lists of the first table in *lines*, which must start with *header*."""
    anchor = "table header '| " + " | ".join(header) + " |'"
    table = [i for i, line in enumerate(lines) if line.lstrip().startswith("|")]
    if not table or _cells(lines[table[0]])[:len(header)] != header:
        raise SourceShapeError(url, anchor)
    rows: list[list[str]] = []
    for line in lines[table[0] + 2:]:
        if not line.lstrip().startswith("|"):
            break
        rows.append(_cells(line))
    return rows


def _no_rows(url: str, what: str) -> SourceShapeError:
    return SourceShapeError(url, f"{what} (zero rows)")


def _clean_name(name: str) -> str:
    return "".join(ch for ch in name if ch.isprintable())[:_MAX_NAME_LEN]


def _id_problem(model_id: str) -> Optional[str]:
    """Why *model_id* may not enter the catalog, or None when it may."""
    if not _ID_RE.fullmatch(model_id) or ".." in model_id:
        return "not a lowercase id of letters, digits, dots and dashes"
    if _DATED_ID_RE.search(model_id):
        return "ends in a date, which would corrupt version ordering"
    return None


def _is_separator(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-+:?", c) for c in cells if c)


def _sane_price(value: Optional[float], label: str, warnings: list[str]) -> Optional[float]:
    """*value* when it is a plausible price, else None with a warning."""
    if value is None:
        return None
    if not math.isfinite(value) or value <= 0 or value > MAX_PRICE_USD_PER_M:
        warnings.append(f"{label}: price {value} is outside (0, {MAX_PRICE_USD_PER_M:g}]; treated as missing")
        return None
    return value


def _price(cell: str) -> Optional[float]:
    match = _PRICE_RE.match(cell)
    return float(match.group(1)) if match else None


def _usd(cell: str) -> Optional[float]:
    match = _USD_RE.match(cell)
    return float(match.group(1)) if match else None


def _require_priced(rows: list, field: str, url: str, column: str) -> None:
    """Raise when rows exist but none carries a usable *field*: the price format changed."""
    if rows and all(row[field] is None for row in rows):
        raise SourceShapeError(url, f"a parsable price in column '{column}' (no row has one)")


def _context(cell: str) -> Optional[int]:
    match = _CONTEXT_RE.match(cell)
    if not match:
        return None
    return int(float(match.group(1)) * (1_000_000 if match.group(2) == "M" else 1_000))


def parse_claude_models(text: str, url: str = CLAUDE_MODELS_URL) -> tuple[list[dict], list[str]]:
    """S1: available, non-limited rows of the "All models" table.

    Retired rows carry no link to a model page and limited-availability rows say so;
    both are left out. The link pattern limits the slug to the id charset. A cell that does not parse gives a null field and a warning.
    """
    warnings: list[str] = []
    section = _section(text, _CLAUDE_MODELS_HEADING, url)
    rows: list[dict] = []
    for cells in _table_rows(section, _CLAUDE_MODELS_HEADER, url):
        if len(cells) < len(_CLAUDE_MODELS_HEADER) or _is_separator(cells):
            continue
        text = cells[0].lower()
        link = _MODEL_LINK_RE.match(cells[0])
        if "limited availability" in text or (not link and "retired" in text):
            continue
        if not link:
            warnings.append(f"skipped a row with no model page link: {cells[0][:80]!r}")
            continue
        model_id = "claude-" + link.group(2)
        problem = _id_problem(model_id)
        if problem:
            warnings.append(f"dropped {model_id[:80]!r}: {problem}")
            continue
        entry = {
            "id": model_id,
            "display_name": _clean_name(link.group(1)),
            "price_in": _sane_price(_price(cells[3]), f"{model_id} price_in", warnings),
            "price_out": _sane_price(_price(cells[4]), f"{model_id} price_out", warnings),
            "context_length": _context(cells[1]),
        }
        for field in ("price_in", "price_out", "context_length"):
            if entry[field] is None:
                warnings.append(f"{model_id}: {field} not parsable from the vendor page")
        rows.append(entry)
    if not rows:
        raise _no_rows(url, f"model rows under '{_CLAUDE_MODELS_HEADING}'")
    _require_priced(rows, "price_in", url, "Base tokens: Input")
    _require_priced(rows, "price_out", url, "Base tokens: Output")
    return rows, warnings


def parse_claude_status(text: str, url: str = CLAUDE_STATUS_URL) -> tuple[dict[str, str], list[str]]:
    """S2: model id (date suffix stripped) to its state: Active, Deprecated or Retired."""
    warnings: list[str] = []
    section = _section(text, _CLAUDE_STATUS_HEADING, url)
    states: dict[str, str] = {}
    for cells in _table_rows(section, _CLAUDE_STATUS_HEADER, url):
        if len(cells) < 2 or _is_separator(cells):
            continue
        model_id = _DATE_SUFFIX_RE.sub("", cells[0])
        if not model_id:
            warnings.append(f"skipped a row with no model name: {cells[1:3]!r}")
            continue
        if cells[1] not in _STATES:
            warnings.append(f"{model_id}: unknown state {cells[1]!r} on the deprecations page")
            continue
        states[model_id] = cells[1]
    if not states:
        raise _no_rows(url, f"model rows under '{_CLAUDE_STATUS_HEADING}'")
    return states, warnings


def parse_codex_slugs(text: str, url: str = CODEX_MODELS_URL) -> tuple[list[str], list[str]]:
    """S3: the ``slug="..."`` attributes under "Recommended models", in page order."""
    warnings: list[str] = []
    section = "\n".join(_section(text, _CODEX_HEADING, url))
    slugs: list[str] = []
    for slug in _SLUG_RE.findall(section):
        problem = _id_problem(slug) or (None if slug.startswith("gpt-") else "does not start with 'gpt-'")
        if problem:
            warnings.append(f"dropped slug {slug[:80]!r}: {problem}")
            continue
        if slug not in slugs:
            slugs.append(slug)
    if not slugs:
        raise _no_rows(url, f"slug attributes under '{_CODEX_HEADING}'")
    return slugs, warnings


def parse_openai_prices(
    text: str, url: str = OPENAI_PRICING_URL
) -> tuple[dict[str, dict[str, Optional[float]]], list[str]]:
    """S4: Standard table only. Model name to ``{"price_in", "price_out"}`` (short context).

    A price cell that does not parse, or is not a plausible price, is None; the
    caller warns when it joins by model.
    """
    warnings: list[str] = []
    section = _section(text, _OPENAI_PRICING_HEADING, url)
    prices: dict[str, dict[str, Optional[float]]] = {}
    for cells in _table_rows(section, _OPENAI_PRICING_HEADER, url):
        if len(cells) < 3 or _is_separator(cells):
            continue
        if not cells[0]:
            warnings.append(f"skipped a price row with no model name: {cells[1:3]!r}")
            continue
        label = cells[0][:80]
        prices[cells[0]] = {
            "price_in": _sane_price(_usd(cells[1]), f"{label} price_in", warnings),
            "price_out": _sane_price(_usd(cells[2]), f"{label} price_out", warnings),
        }
    if not prices:
        raise _no_rows(url, f"model rows under '{_OPENAI_PRICING_HEADING}'")
    _require_priced(list(prices.values()), "price_in", url, "Short context input")
    _require_priced(list(prices.values()), "price_out", url, "Short context output")
    return prices, warnings


def claude_entries(models: list[dict], states: dict[str, str]) -> tuple[list[dict], list[str]]:
    """Seed entries for the anthropic provider: S1 rows with ``deprecated`` taken from S2.

    A Retired model is left out. A model absent from S2 is kept as not deprecated, with a warning.
    """
    warnings: list[str] = []
    entries: list[dict] = []
    for model in models:
        state = states.get(model["id"])
        if state == "Retired":
            continue
        if state is None:
            warnings.append(f"{model['id']}: not listed on {CLAUDE_STATUS_URL}; assuming not deprecated")
        entries.append({**model, "deprecated": state == "Deprecated"})
    if not entries:
        raise _no_rows(CLAUDE_MODELS_URL, "non-retired model rows")
    return entries, warnings


def codex_entries(slugs: list[str], prices: dict[str, dict[str, Optional[float]]]) -> tuple[list[dict], list[str]]:
    """Seed entries for the openai provider: S3 slugs with prices from the S4 Standard table.

    The Codex page gives no context window for a model, so ``context_length`` is null.
    """
    warnings: list[str] = []
    entries: list[dict] = []
    for slug in slugs:
        row = prices.get(slug) or {}
        for field in ("price_in", "price_out"):
            if row.get(field) is None:
                warnings.append(f"{slug}: {field} missing from the Standard table on {OPENAI_PRICING_URL}")
        entries.append({
            "id": slug,
            "display_name": slug,
            "price_in": row.get("price_in"),
            "price_out": row.get("price_out"),
            "context_length": None,
            "deprecated": False,
        })
    return entries, warnings
