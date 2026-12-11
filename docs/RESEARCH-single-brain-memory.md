# Research: a single "one brain" memory (Obsidian vault vs knowledge graph vs hybrid)

**Date**: 2026-12-08
**Question**: Single cross-project, cross-session "one brain" memory for agent-notes: Obsidian vault vs knowledge-graph memory vs hybrid; best current solution as of December 2026.
**Decision it informs**: the storage and retrieval architecture for a second attempt at agent memory, and which existing component to adopt instead of building.
**Status**: research only. No spec, no code.

All web sources were checked on 2026-12-08. No candidate tool was run hands-on: every product claim is from docs, READMEs, release pages or the GitHub API. Licences, latest release tags and push dates for Basic Memory, qmd, Graphify, MCPVault, the Local REST API plugin, Graphiti and obsidian-skills were re-read from the GitHub API the same day and match.

## 1. Bottom line

- **Recommended:** plain Markdown files in one folder as the source of truth, a derived local index (full-text + local embeddings + link graph) exposed over MCP and a CLI, and Obsidian as an optional human viewer that is never in the write path.
- **Adopt first:** Basic Memory v1.1.0 is the closest existing component to that design. Evaluate it in a short spike before committing; its licence (AGPL-3.0), auto-update default and fast-changing tool surface are real costs.
- **Fallback:** a plain folder plus `qmd` (MIT, local hybrid search over Markdown, MCP server) for recall, with a thin writer the project owns.
- **Not recommended as the primary store:** an Obsidian-app-centric design (the official CLI and the Local REST API both need the app running) or a temporal knowledge graph (LLM call per write, a database server, not browsable as files).
- **Biggest caveat:** the evidence suggests the retrieval mechanism matters less than whether sessions reliably write and read memory. The second attempt should spend its effort on hook-driven capture and recall across the four CLIs, not on the storage engine.

## 2. What the first attempt did (repo mapping, develop @ 76d41f5)

Read from the code, not run. References are repo paths.

| # | Weakness | Reference |
|---|---|---|
| W1 | "Single-brain" still stores one folder per working-directory name (`<vault>/projects/<cwd>/`), each with its own `Index.md`. No command reads across projects. | `agent_notes/config.py:55-56`, `agent_notes/commands/wizard/review.py:230`, `agent_notes/memory/obsidian_backend.py:122-153` |
| W2 | The per-project strategy appears to nest the project folder twice. | `agent_notes/memory/commands/_common.py:28`, `agent_notes/memory/obsidian_backend.py:232-233` |
| W3 | Every write depends on the model's discipline (Done Gate, cadence rule, Discoveries relay are prose). No hook writes anything. | `agent_notes/data/agents/shared/guardrails.md:14-19`, `agent_notes/data/skills/obsidian-memory/SKILL.md:169-201` |
| W4 | No search. Recall is the whole `Index.md` injected at SessionStart and PreCompact, plus manual file browsing. | `agent_notes/commands/hook/__init__.py:112-147`, `agent_notes/cli.py:300` |
| W5 | The injected index grows by one line per note; only Sessions is capped (5). Each write re-parses every note to regenerate it. | `agent_notes/constants.py:15`, `agent_notes/memory/obsidian_backend.py:283,328,362-380` |
| W6 | The session a note belongs to is guessed from the newest transcript file, so concurrent sessions can cross-write. | `agent_notes/memory/obsidian_backend.py:26-35` |
| W7 | `memory show` and wikilink resolution read only the flat layout. | `agent_notes/memory/commands/notes.py:96-117`, `agent_notes/memory/obsidian_backend.py:185-204` |
| W8 | `reset` deletes everything under the resolved path after one "yes". | `agent_notes/memory/commands/reset.py:32-49` |
| W9 | The OpenCode index hook was always disabled (import of two modules that do not exist). Codex and Copilot get no memory. | `scripts/build-opencode-plugin.sh` (block removed on `chore/remove-dead-code`) |
| W10 | Skills, `instructions.py` and `migrate-memory` disagree with the code on layout, filenames and index format. | `specs/011-agents-skills-refresh/review/group-D.md`, `SCORECARDS.md:46` |

Size of what a redesign replaces or deletes: about 1,750 lines of memory code, about 570 lines in three skills (`obsidian-memory`, `ingest`, `migrate-memory`), and about 2,500 lines of tests. Coupling points: install and config wizard, hooks (`memory-bridge`, PreCompact), allow-list entries, `state.json` `memory` key, doctor, skill filter (`requires_memory`), prompt rendering (`{{MEMORY_*}}`, Discoveries, Done Gate item 3), the OpenCode plugin template, export/import.

## 3. Findings

### A. Obsidian as the store

| Topic | Finding | Source |
|---|---|---|
| Current version | Desktop v1.16.0, 2 Dec 2026 | https://obsidian.md/changelog/ |
| Official CLI | Exists; needs the 1.12 installer (1.12.7+ recommended). "Obsidian CLI requires the Obsidian app to be running"; the first command launches the app if closed. Commands include `search`, `create`, `read`, `append`, `properties`, `bases`, `tasks`, `sync`, `eval`, `property:set`, `base:views`. Vault chosen by cwd or `vault=<name>`. | https://obsidian.md/help/cli |
| Headless | "Obsidian Headless" (`npm install -g obsidian-headless`, Node 22+, open beta) covers Sync and Publish only, with no search or note editing documented. Sync needs a paid subscription. | https://obsidian.md/help/headless |
| Bases | Core plugin; database-like views (table, list, cards, kanban, map) over note properties; saved as `.base` files or embedded. Introducing version not stated on the page (unverified). | https://obsidian.md/help/bases |
| URI scheme | `open`, `new`, `daily`, `unique`, `search`; `append`/`prepend`/`heading`/`overwrite` parameters. Requires the app. | https://obsidian.md/help/uri |
| Local REST API plugin | v5.6.0 (27 Nov 2026), MIT. Ships a built-in MCP server "that runs inside Obsidian" at `https://127.0.0.1:27124/mcp/`. App must be running. | https://github.com/coddingtonbear/obsidian-local-rest-api |
| MCP servers | No official Obsidian MCP server found. `mcp-obsidian` (MIT, last push 31 Aug 2026) needs the REST plugin and the app. `MCPVault` (MIT, v0.18.9, 1 Dec 2026) reads the folder directly: "Obsidian does not need to be running"; 18 tools, BM25 search, path filtering, read-only mode. Its README says nothing on atomic writes or concurrency. | GitHub API; https://github.com/bitbonsai/mcpvault |
| Official agent skills | `obsidianmd/obsidian-skills` (MIT): obsidian-markdown, obsidian-bases, json-canvas, obsidian-cli, obsidian-headless. | https://github.com/obsidianmd/obsidian-skills |
| External writes | "Obsidian automatically refreshes your vault to keep up with any external changes." The metadata cache can "get out of sync with the underlying files" and may need rebuilding. No locking and nothing on concurrent writers is documented. | https://obsidian.md/help/data-storage |
| Search | Built-in search (also via CLI). Omnisearch v1.32.0 (GPL-3.0): BM25, typo tolerance, opt-in local HTTP server. Smart Connections v4.7.2: local embeddings by default, index in `.smart-env/`, source-available licence with a competing-product restriction, no documented external API. Both run inside the app. | https://github.com/scambier/obsidian-omnisearch ; https://github.com/brianpetro/obsidian-smart-connections |

- **Concurrency:** Obsidian adds no locking. Safety depends entirely on the writers. Unverified beyond the absence in the docs.
- **Failure modes (sprawl, duplicates, broken links, graph noise):** no primary measurement found. Indirect evidence: Basic Memory added overwrite guards, `bm doctor` and `bm prune`, and Karpathy's pattern needs a recurring "lint" pass for "contradictions, stale claims, orphan pages, missing cross-references". Unverified, but consistent with what tool authors defend against.

### B. Markdown-first memory layers

| Product | Index | MCP surface | Multi-project | Licence / activity | Source |
|---|---|---|---|---|---|
| Basic Memory | "Just files plus a local SQLite index. No servers required." Hybrid FTS + vector with FastEmbed; optional reranker; Postgres optional | `bm_write/read/edit/move/delete`, `bm_search/list/find`, `bm_context` (graph), `bm_project_*`, `bm_schema_*`; read-only mode | Yes; projects in one install, notes movable between projects (v1.1) | AGPL-3.0; v1.1.0 on 6 Dec 2026; v1.0.0 on 29 Oct 2026 retired the legacy tool surface | https://github.com/basicmachines-co/basic-memory |
| qmd | SQLite FTS5 + sqlite-vec, RRF fusion, local GGUF reranker; index at `~/.cache/qmd/index.sqlite` | `query`, `get`, `multi_get`, `status`, `metadata` (read-only) | Named collections over many folders | MIT; v2.9.0 on 18 Nov 2026; about 2 GB of local models; Node 22+ | https://github.com/tobi/qmd |
| memsearch | "Markdown is the source of truth"; Milvus Lite shadow index | Plugins/hooks for Claude Code, Codex, OpenCode and others; Copilot not listed | Shared by pointing at one Milvus | MIT; Stop-hook capture calls an LLM to summarise each turn | https://github.com/zilliztech/memsearch |
| claude-mem | SQLite at `~/.claude-mem/claude-mem.db` + Chroma; local worker service | Hook capture for Claude Code, Codex, OpenCode; search-only for Copilot CLI | Cross-project search not confirmed | Apache-2.0; v17.2.6 on 7 Dec 2026; a second agent compresses activity (LLM cost); not Markdown-first | https://github.com/thedotmack/claude-mem |

More on Basic Memory, the adoption candidate:

- **Format:** each file is an entity with `## Observations` (`- [category] fact #tag`) and `## Relations` (`- relates_to [[Target]]`). Forward links to missing notes are kept and resolve later. Permalinks survive moves. (https://docs.basicmemory.com/concepts/knowledge-format)
- **Obsidian:** "Point Obsidian at `~/basic-memory` ... Edit either side — sync handles the rest."
- **Integrations:** Claude Code plugin with "session-start briefings, pre-compaction checkpoints"; Codex plugin; MCP config for both.
- **Concurrency caveat, in its own README:** each MCP server starts a file watcher and indexer, and the indexer stamps `permalink:` into files. For several clients on one vault it recommends one indexing writer and `BASIC_MEMORY_INDEX_CHANGES=false` on the rest. This matters with many concurrent sessions.
- **Other defaults to know:** silent auto-update every 24 hours (can be disabled), anonymous promo telemetry (opt-out), and a paid cloud product from the same vendor.

### C. Knowledge-graph and temporal-graph memory

| Product | Stores | LLM / DB needed to ingest | Local on a laptop | Benchmark evidence (who ran it) | Human browsable | Licence / latest |
|---|---|---|---|---|---|---|
| Graphiti (Zep) | Episodes, entities, facts with validity windows | LLM extraction per write (OpenAI default; Ollama possible, small models break JSON). Neo4j 5.26 or FalkorDB; MCP default is FalkorDB in Docker | Possible but heavy | Zep's own paper: DMR 94.8% vs 93.4% MemGPT; LongMemEval "up to 18.5%" gains. Vendor-run | Graph DB browser only | Apache-2.0; mcp-v1.1.5, 24 Nov 2026 |
| Cognee | Graph + vectors + relational | README: "Runs locally for free — no API key required" via bundled GLiNER; LLM stages skipped without a key | Yes | BEAM 0.79 at 100K, 0.67 at 10M ("Exploratory"), vendor-run | Web UI (`cognee-cli -ui`, needs Node; Docker for MCP) | Apache-2.0; v1.6.12, 4 Dec 2026 |
| Mem0 | Extracted memories, entity linking | "Mem0 requires an LLM to function" (OpenAI defaults) | With local models | LoCoMo 92.5, LongMemEval 94.4, self-reported, for the managed platform "not available in the open-source SDK" | No | Apache-2.0; ts-v3.3.1, 25 Sep 2026 |
| Letta / Letta Code | Memory blocks; MemFS, "All context ... is tracked via git" | Letta Cloud by default, local possible | Partly | Letta's own post: filesystem agent 74.0% on LoCoMo vs Mem0 graph 68.5% | Git repo of context | Apache-2.0; letta 0.16.8; letta-code v0.34.97 (8 Dec 2026) |
| LightRAG | Entity/relation graph + vectors for documents | LLM on every chunk; "Qwen3-30B-A3B-Instruct is a reasonable minimum" locally | Heavy | Authors' own win-rate tables | Web UI | MIT; v1.5.9rc1 |
| Microsoft GraphRAG | Entity graph + community summaries for corpora | LLM extraction and summarisation | Heavy | None checked | No | MIT; v3.3.0, 8 Oct 2026 |
| Neo4j agent-memory | Short-term, long-term (entities), reasoning traces | Neo4j 5.26+; spaCy/GLiNER/LLM extraction | Needs Neo4j | None found | Neo4j browser | Apache-2.0; "experimental Neo4j Labs project" |
| MCP reference `server-memory` | Entities, relations, observations in one JSONL file | No LLM, no DB | Yes | None | Raw JSONL only | Part of modelcontextprotocol/servers |
| Hindsight | Facts, experiences, observations, mental models | LLM for retain; Postgres + pgvector | Possible | Claims LongMemEval SOTA, "independently reproduced" (vendor's statement) | No | MIT |
| MemPalace | Verbatim text in Chroma + SQLite temporal graph | No LLM for the core path | Yes | LongMemEval R@5 96.6% raw, self-reported; retrieval recall, not answer accuracy | No | MIT |

Notes:

- **Reference MCP memory server:** writes are atomic (temp file + rename) and an exclusive `.lock` file makes separate processes take turns, but every operation loads or rewrites the whole file ("about 0.4 seconds to add one entity to a 100,000-entity graph"). (https://github.com/modelcontextprotocol/servers/tree/main/src/memory)
- **Benchmarks are contested.** Zep's own blog (6 May 2025) corrected its LoCoMo score to 75.14% and notes a full-context baseline (~73%) beat Mem0's best (~68%); it calls LoCoMo too short and flawed. Every headline number above is vendor-run. (https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)
- **Mem0 graph mode** status in the open-source SDK is unverified. (https://docs.mem0.ai/open-source/features/graph-memory)

### D. What the four CLIs offer natively

| CLI | Native memory | Cross-project? | Capture / recall hooks | MCP |
|---|---|---|---|---|
| Claude Code | CLAUDE.md hierarchy plus auto memory at `~/.claude/projects/<project>/memory/`; first 200 lines or 25KB of `MEMORY.md` loaded at start | Auto memory is "Per repository" and "machine-local". `autoMemoryDirectory` is settable in user settings; subagent `memory: user` lives at `~/.claude/agent-memory/<agent>/` | SessionStart, UserPromptSubmit, PreCompact, PostCompact, Stop, SubagentStop, SessionEnd and more; all receive `transcript_path`; `additionalContext` injects on SessionStart/UserPromptSubmit (10,000-character cap per string) | Yes |
| Codex CLI | "Memories", off by default (`[features] memories = true`), generated in the background under `~/.codex/memories_v2/`; `memories.disable_on_external_context` excludes chats that used MCP or web | Scope not stated in the docs (unverified) | SessionStart, UserPromptSubmit, PreCompact, PostCompact, Stop, SessionEnd; user-level `~/.codex/hooks.json`; stdout on SessionStart/UserPromptSubmit "is added as extra developer context" (about 2,500 tokens); hooks must be trusted first | Yes (config in `~/.codex/config.toml`; the Codex MCP docs page returned 404, so this is inferred from a third-party README) |
| OpenCode | None found in the plugin docs | n/a | Server plugins in `~/.config/opencode/plugins/`; session `context` hook can push system-prompt text; `compaction` hook; tool `execute.before/after` | Yes, local and remote |
| Copilot CLI | Copilot Memory: repository facts plus user preferences, managed on GitHub.com; default 90-day expiry | Only user preferences follow you; facts are per repository; not a local store | `sessionStart` (consumes `additionalContext`), `userPromptSubmitted`, `preCompact`, `agentStop`, `sessionEnd`; personal hooks in `~/.copilot/hooks/*.json`; also reads `.claude/settings.json` hooks | Yes, `~/.copilot/mcp-config.json` |

Sources: https://code.claude.com/docs/en/memory ; https://code.claude.com/docs/en/hooks ; https://code.claude.com/docs/en/sub-agents ; https://learn.chatgpt.com/docs/customization/memories.md ; https://learn.chatgpt.com/docs/hooks ; https://opencode.ai/docs/build/plugins/server ; https://opencode.ai/docs/mcp-servers/ ; https://docs.github.com/en/copilot/concepts/agents/copilot-memory ; https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-hooks-reference ; https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers

- **Common denominator:** all four support MCP and all four can inject text at session start. Three have a session-end or stop hook with a transcript path; OpenCode needs a plugin instead.
- **Anthropic API memory tool** (`memory_20250818`, stable): client-side file operations under `/memories`; the caller implements storage. (https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)
- **Claude Managed Agents memory stores** (beta): 100 kB per memory, 10,000 memories per store, immutable versions, `content_sha256` precondition for concurrent edits, `read_only` attach mode. A design reference, not the store. (https://platform.claude.com/docs/en/managed-agents/memory)

### E. Graphify

- **What it is:** `Graphify-Labs/graphify`, Apache-2.0, v0.9.128 (7 Dec 2026), PyPI package `graphifyy`. "Turn any codebase, with its docs, SQL schemas, configs, and PDFs, into a queryable knowledge graph."
- **How it works:** code is parsed with tree-sitter, "deterministic, no LLM, nothing leaves your machine"; docs and media use an LLM pass; Leiden clustering; "No embeddings, no vector store". Outputs `graph.json`, `GRAPH_REPORT.md`, `graph.html`, optional `--wiki`. Has an MCP server (`graphify-mcp`).
- **Fit:** it maps one codebase's structure. It is not session memory, and cross-repo support is in the paid hosted product (the open CLI only has `merge-graphs`). It complements a memory store; it does not replace one.
- **Local branch:** `feat/graphify-integration` points at the 2.22.0 release merge (`27345d4`) and has no diff against `develop`'s history, so it carries no graphify work.

Source: https://github.com/Graphify-Labs/graphify

### F. What works for long-lived memory

- **Anthropic, context engineering (29 Sep 2025):** favours "just in time" retrieval via lightweight references over pre-computed retrieval, plus some context loaded up front; "do the simplest thing that works". (https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- **Anthropic, long-running harnesses (26 Nov 2025):** a progress file, a JSON feature list and git commits carry state across sessions. (https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- **Letta (12 Aug 2025):** "memory is more about how agents manage context than the exact retrieval mechanism used"; plain file tools matched or beat a graph memory product on LoCoMo. Vendor-run. (https://www.letta.com/blog/benchmarking-ai-agent-memory)
- **LongMemEval-V2 (arXiv 2605.12493, May 2026, work in progress):** storing trajectories as files and letting a coding agent search them scored 72.5% vs 48.5% for the strongest RAG baseline, at high latency cost. Abstract only.
- **"Memory Tax" (arXiv 2610.34073, Oct 2026):** "many dedicated memory systems underperform naive RAG in many cases, indicating a negative net value". Abstract only.
- **File vs vector vs graph head-to-head:** no independent study covering all three was found.
- **Karpathy's LLM-wiki pattern (gist, 4 Apr 2026):** raw sources, an LLM-maintained Markdown wiki, an `index.md` read first, an append-only `log.md`, a lint pass, Obsidian as the viewer, and qmd only once the index stops being enough; works at "~100 sources, ~hundreds of pages". (https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)

Pitfalls:

- **Memory poisoning:** OWASP ASI06 "Memory & Context Poisoning" recommends validating writes before commit, segmenting memory by domain, source attribution, no automatic re-ingestion of the agent's own output into trusted memory, snapshots with rollback, and expiry of unverified entries. (https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/)
- **Coding agents specifically:** "Bad Memory" (arXiv 2607.14611, Jul 2026): payloads already in memory files "successfully attack current and future sessions". Abstract only.
- **Anthropic's own warning:** with read-write memory and untrusted input, "a successful prompt injection could write malicious content into the store. Later sessions then read that content as trusted memory."
- **Cross-project leakage:** the vendors scope by default (Claude auto memory and Copilot facts are per repository; Codex can exclude chats that used external context). A single brain removes that boundary, so a spec has to rebuild it deliberately.
- **Staleness:** Copilot expires memories (90 days by default) and re-checks citations against the current branch; Claude Code caps the loaded index.

### G. Hybrids

- Basic Memory, qmd and memsearch all implement "Markdown is the source of truth, the index is rebuildable". They differ in who writes: Basic Memory writes and indexes, qmd only reads, memsearch captures through hooks with LLM summaries.
- Obsidian can be the viewer over the same folder. Basic Memory documents this directly, and Obsidian's docs confirm external edits are picked up. Bases gives table and kanban views over frontmatter, so `project`, `type` and `status` properties on each note are enough for human browsing.

## 4. Comparison

| Candidate | Single store across projects | Human-browsable | Fully local | Needs running server/app | Write cost | Retrieval evidence | Concurrency safety | Lock-in | Maturity | Fit for four CLIs |
|---|---|---|---|---|---|---|---|---|---|---|
| Markdown + derived index via Basic Memory, Obsidian as viewer | Yes | Yes | Yes | MCP process per client; no app | File write + local embedding; no LLM | None published | Vendor advises one indexing writer | Plain Markdown; AGPL engine | v1.1.0, tool surface changed twice in 6 weeks | MCP in all four; plugins for Claude Code and Codex |
| Markdown + qmd + own writer | Yes | Yes | Yes | Optional HTTP daemon; about 2 GB models | File write; re-index | None published | Project owns write safety | Plain Markdown; MIT | v2.9.0, active | MCP in all four (read); writer is the project's |
| Plain files + index file + grep (no engine) | Yes | Yes | Yes | No | Near zero | Letta 74% LoCoMo (vendor); LongMemEval-V2 72.5% | Project owns it | None | Pattern, not product | Works everywhere via file tools and hooks |
| Obsidian app-centric (official CLI or REST API MCP) | Yes | Yes | Yes | Obsidian must be running | Near zero | None | Undocumented | Plain Markdown | CLI since 1.12; REST plugin v5.6.0 | Only while the app is open |
| Native per-CLI memory only | No (four stores) | Partly | Claude/Codex local; Copilot on GitHub | No | Free | None | Vendor-managed | Per vendor | Stable to preview | Each covers only itself |
| Graphiti temporal graph | Yes | Poor | Possible, heavy | Graph DB + MCP server | Several LLM calls per write | Vendor paper | DB-managed | Graph DB export | Active | MCP in all four |
| Cognee | Yes | Web UI | Yes (README claim) | UI/MCP services | Local models or LLM | Vendor figures | DB-managed | Medium | Active | MCP |
| Mem0 open source | Yes | No | With local models | Vector store | LLM call per add | Self-reported | DB-managed | Medium | Active | MCP/SDK |
| MCP reference memory server | Yes (one file) | Raw JSONL | Yes | No | Whole-file rewrite | None | Lock file + atomic rename | JSONL | Reference quality | MCP in all four |
| claude-mem / memsearch (hook capture) | Partly | Viewer UI / Markdown | Mostly | Worker or Milvus Lite | LLM summary per turn or session | None independent | Service-managed | Medium | Active | Three of four with capture |

## 5. Ranked recommendation

1. **Markdown source of truth + derived local index over MCP and CLI; Obsidian as viewer only.** The only option that is one store, browsable, fully local, has no per-write LLM cost, and reaches all four CLIs through MCP plus session-start hooks. The index is disposable, so a wrong engine choice costs a rebuild, not a migration.
2. **Plain files + a curated index file + grep, no index engine.** The cheapest thing that might work, and the right first milestone inside option 1. It stops scaling at roughly hundreds of notes by Karpathy's own estimate.
3. **Add a temporal graph (Graphiti or Cognee) as a second derived layer later**, only if measured recall on "what changed and when" questions is poor. Never the source of truth.
4. **Obsidian app-centric.** Rejected as the write path: every route needs the desktop app running.
5. **Native per-CLI memory.** Keep it as a complement; it cannot be the single brain.

**Strongest argument against option 1:** the best independent-leaning evidence ("Memory Tax", Letta) says dedicated memory layers often add negative value over reading raw history, and that agent behaviour dominates retrieval design. An index engine adds moving parts (watchers, embeddings, a fast-moving AGPL dependency with silent auto-update) while the first attempt failed for reasons no engine fixes: nothing wrote automatically and nothing searched (W3, W4). Option 2 plus hooks may do as well with far less to maintain.

## 6. Adopt vs build

Adopt:

- **Basic Memory** as writer + index + link graph + multi-project, after a spike that tests many concurrent sessions on one vault. Fallback: **qmd** for search.
- **Obsidian + Bases + the official `obsidian-skills`** for human browsing and correct Obsidian Markdown.
- **Graphify** separately, per repository, for code structure; link its report from memory notes instead of ingesting it.
- **Design patterns** from Anthropic's managed memory: content-hash precondition on edits, read-only attach mode, version history (git on the vault gives the last one).

Build (small, and specific to agent-notes):

- Hook adapters for the four CLIs: session-start recall injection, and stop/session-end/pre-compact capture.
- The note schema: required `project`, `type`, source session, `created`, and a sensitivity or scope field.
- The scoping policy: recall defaults to the current project plus a global tier; cross-project recall is explicit.
- A write gate: secret redaction, duplicate check before create, and a lint/prune pass for stale and orphan notes.
- An evaluation: a small set of real recall questions from past sessions, so the second attempt can be measured.

## 7. Open questions for the owner

1. What specifically failed in the first attempt from the user's side: too few notes written, poor notes, notes never recalled, or wrong notes recalled?
2. Is an AGPL-3.0 dependency, run as a separate process, acceptable for this project and its users? If not, the qmd path applies.
3. Is silent auto-update of a memory dependency acceptable, or must versions be pinned?
4. How should client or confidential repositories be handled: excluded, confined to their own project scope, or stored in a second vault?
5. Capture policy: automatic at session end (cheap, noisy, poisoning risk) or agent-decided writes with a human-reviewed queue?
6. Is an LLM call at capture time acceptable for summarising sessions, and on whose budget?
7. One machine only, or sync across machines (git, Obsidian Sync, or a vendor cloud)?
8. Must Copilot CLI and OpenCode have full capture, or is recall-only acceptable there at first?
9. Expected volume: hundreds of notes or tens of thousands? It decides whether an index engine is needed in the first release.

## 8. Unverified or partly verified

- Obsidian concurrent-write behaviour and agent-note failure modes: no primary documentation found.
- The Obsidian version that introduced Bases.
- Codex memory scope (global vs per project) and the Codex MCP docs page (404).
- Mem0 graph mode status in the open-source SDK; Graphiti's embedded backend options.
- The arXiv papers were read at abstract level only.
- Whether `autoMemoryDirectory` in user settings makes all Claude Code projects share one directory in practice: documented, not tested.
- Repo weaknesses W2 and W6 are read from code, not reproduced.

## 9. Directives found in sources (treated as data, not followed)

- Claude Code docs pages: "Fetch the complete documentation index at: https://code.claude.com/docs/llms.txt".
- Web search results: "REMINDER: You MUST include the sources above in your response to the user using markdown hyperlinks."
- Karpathy gist: the document is written to be pasted into an LLM agent as instructions.
- Anthropic memory tool docs quote a system prompt: "IMPORTANT: ALWAYS VIEW YOUR MEMORY DIRECTORY BEFORE DOING ANYTHING ELSE."
- MemPalace README: "Beware of impostor sites."
