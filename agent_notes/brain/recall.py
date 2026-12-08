"""Formatting of search and recall hits for the CLI."""

from __future__ import annotations
import json
import sqlite3

from .index import Hit

OUTPUT_CAP = 8000
DEFAULT_LIMIT = 10
MAX_LIMIT = 20
SNIPPET_CHARS = 200


def clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    return max(1, min(limit, MAX_LIMIT))


def hit_line(hit: Hit) -> str:
    return f"{hit.id}  {hit.type}  {hit.project}  {hit.created[:10]}  {hit.title}"


def hit_block(hit: Hit) -> str:
    snippet = " ".join(hit.snippet.split())[:SNIPPET_CHARS]
    return hit_line(hit) + (f"\n  {snippet}" if snippet else "")


def with_snippets(conn: sqlite3.Connection, hits: list[Hit]) -> list[Hit]:
    """Fill the snippet of hits that came without one (recall has no match text)."""
    for hit in hits:
        if not hit.snippet:
            row = conn.execute(
                "SELECT substr(body, 1, ?) FROM notes_fts WHERE id=?", (SNIPPET_CHARS * 2, hit.id)
            ).fetchone()
            hit.snippet = " ".join((row[0] if row else "").split())[:SNIPPET_CHARS]
    return hits


def format_hits(hits: list[Hit], cap: int = OUTPUT_CAP) -> str:
    """One block per hit, cut at the cap with a trailing count of the hits left out."""
    out: list[str] = []
    used = 0
    for shown, hit in enumerate(hits):
        block = hit_block(hit)
        remaining = len(hits) - shown
        reserve = len(f"\n… {remaining} more hits not shown")
        if shown and used + len(block) + 1 + reserve > cap:
            out.append(f"… {remaining} more hits not shown")
            break
        out.append(block)
        used += len(block) + 1
    return "\n".join(out)


def hits_json(hits: list[Hit]) -> str:
    return json.dumps([h.__dict__ for h in hits], ensure_ascii=False, indent=2)
