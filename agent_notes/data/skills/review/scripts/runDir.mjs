// Where a review writes. This file is the only place the path is spelled: the capture, the
// report, the profile, the tests and the eval script (scripts/dev/review-eval, which reads
// the constants below) all derive from it. The prose in SKILL.md and references/ names the
// same path and is checked against it by tests/node/review/runDir.test.mjs.

/** The directory, relative to the repository root, that holds one folder per run. */
export const CAPTURE_DIR = ".claude/tmp/review";

/** Where releases before this one wrote. The skill ignores it and never deletes it. */
export const LEGACY_CAPTURE_DIR = ".af-review";

/**
 * Every directory on the way to CAPTURE_DIR, outermost first (`.claude`, `.claude/tmp`,
 * `.claude/tmp/review`). A repository may track the first two, so each is checked, and
 * only a missing one is created.
 */
export const CAPTURE_COMPONENTS = CAPTURE_DIR.split("/").map((_, index, parts) =>
  parts.slice(0, index + 1).join("/")
);

/** The text between a repository root and a run id: `/.claude/tmp/review/`. */
export const CAPTURE_MARKER = `/${CAPTURE_DIR}/`;

/** `text` with the characters a RegExp treats specially escaped. */
export const escapeForRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");
