"""Centralized path and folder name constants for agent-notes."""


# Global defaults (shared across backends)
DEFAULT_VAULT_DIR = "Obsidian"
DEFAULT_VAULT_NAME = "agent-notes"
DEFAULT_BRAIN_NAME = "agent-notes-brain"


class Obsidian:
    """Obsidian backend folder structure constants."""
    INDEX = "Index.md"
    SUBFOLDER = "projects"
    CATEGORIES = ["Patterns", "Decisions", "Mistakes", "Context", "Feedback", "Sessions"]
    INDEX_SECTIONS = ["Decisions", "Patterns", "Context", "Mistakes", "Feedback"]
    SESSION_CAP = 5


class SubagentCaps:
    """Claude Code env settings that bound subagent fan-out (settings.json "env")."""
    ENV = {
        "CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "1",
        "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "5",
    }


class Hooks:
    """Hook command strings used in Claude Code settings.json."""
    MEMORY_BRIDGE = "agent-notes hook memory-bridge"
    PRECOMPACT_MEMORY_BRIDGE = "agent-notes hook precompact-memory-bridge"
    COST_REPORT = "agent-notes cost-report"
    GUARD_CREDENTIALS = "agent-notes hook guard-credentials"
    BRAIN_SESSION_START = "agent-notes hook brain-session-start"
    BRAIN_PROMPT = "agent-notes hook brain-prompt"
    BRAIN_SESSION_END = "agent-notes hook brain-session-end"
    BRAIN_ALLOW = "Bash(agent-notes brain *)"
    # Seconds. The prompt hook sits in the path of every prompt; a digest needs room on a large transcript.
    BRAIN_FAST_TIMEOUT = 5
    BRAIN_SESSION_END_TIMEOUT = 30
    # Matcher scopes the credential guard to Read, Bash, and Grep tool calls only.
    # Edit/Write/WebFetch are intentionally excluded — writing is not a read threat;
    # WebFetch is not path-based. Both are left to the prompt-level prose rule.
    GUARD_CREDENTIALS_MATCHER = "Read|Bash|Grep"
