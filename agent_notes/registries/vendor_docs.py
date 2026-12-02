"""Pure parsers for the vendor documentation pages the model catalog is built from.

Each parser takes the page text and returns ``(data, warnings)`` (S4 returns data only). Nothing here
does I/O or prints. A page that lost its heading or table header, or that
yields no rows, raises ``SourceShapeError`` naming the URL and the anchor.
"""

from __future__ import annotations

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

_ID_RE = re.compile(r"[A-Za-z0-9.\-]+")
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
    return "".join(ch for ch in name if ch.isprintable())


def _price(cell: str) -> Optional[float]:
    match = _PRICE_RE.match(cell)
    return float(match.group(1)) if match else None


def _usd(cell: str) -> Optional[float]:
    match = _USD_RE.match(cell)
    return float(match.group(1)) if match else None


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
        if len(cells) < len(_CLAUDE_MODELS_HEADER):
            continue
        link = _MODEL_LINK_RE.match(cells[0])
        if not link or "limited availability" in cells[0].lower():
            continue
        model_id = "claude-" + link.group(2)
        entry = {
            "id": model_id,
            "display_name": _clean_name(link.group(1)),
            "price_in": _price(cells[3]),
            "price_out": _price(cells[4]),
            "context_length": _context(cells[1]),
        }
        for field in ("price_in", "price_out", "context_length"):
            if entry[field] is None:
                warnings.append(f"{model_id}: {field} not parsable from the vendor page")
        rows.append(entry)
    if not rows:
        raise _no_rows(url, f"model rows under '{_CLAUDE_MODELS_HEADING}'")
    return rows, warnings


def parse_claude_status(text: str, url: str = CLAUDE_STATUS_URL) -> tuple[dict[str, str], list[str]]:
    """S2: model id (date suffix stripped) to its state: Active, Deprecated or Retired."""
    warnings: list[str] = []
    section = _section(text, _CLAUDE_STATUS_HEADING, url)
    states: dict[str, str] = {}
    for cells in _table_rows(section, _CLAUDE_STATUS_HEADER, url):
        if len(cells) < 2:
            continue
        model_id = _DATE_SUFFIX_RE.sub("", cells[0])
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
        if not _ID_RE.fullmatch(slug):
            warnings.append(f"{url}: dropped slug with invalid id {slug!r}")
            continue
        if slug not in slugs:
            slugs.append(slug)
    if not slugs:
        raise _no_rows(url, f"slug attributes under '{_CODEX_HEADING}'")
    return slugs, warnings


def parse_openai_prices(
    text: str, url: str = OPENAI_PRICING_URL
) -> dict[str, dict[str, Optional[float]]]:
    """S4: Standard table only. Model name to ``{"price_in", "price_out"}`` (short context).

    A price cell that does not parse is None; the caller warns when it joins by model.
    """
    section = _section(text, _OPENAI_PRICING_HEADING, url)
    prices: dict[str, dict[str, Optional[float]]] = {}
    for cells in _table_rows(section, _OPENAI_PRICING_HEADER, url):
        if len(cells) < 3:
            continue
        prices[cells[0]] = {"price_in": _usd(cells[1]), "price_out": _usd(cells[2])}
    if not prices:
        raise _no_rows(url, f"model rows under '{_OPENAI_PRICING_HEADING}'")
    return prices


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
