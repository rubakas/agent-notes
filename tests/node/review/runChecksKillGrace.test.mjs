// The grace between TERM and KILL for a command that outlived its limit is RUN_CHECKS_KILL_GRACE_SECONDS.
// Its default is five seconds, in both places that wait: the shell loop and the perl wrapper.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(
  path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "run-checks.sh"),
  "utf8"
);

test("the kill grace defaults to five seconds in the shell loop", () => {
  assert.match(SOURCE, /^kill_grace=\$\{RUN_CHECKS_KILL_GRACE_SECONDS:-5\}$/m);
  assert.match(SOURCE, /^\[\[ \$kill_grace == <1-> \]\] \|\| kill_grace=5$/m);
  assert.match(SOURCE, /\(\( i < kill_grace \* 10 \)\)/);
});

test("the kill grace defaults to five seconds in the perl wrapper, and an invalid value falls back to it", () => {
  assert.match(SOURCE, /\$ENV\{RUN_CHECKS_KILL_GRACE_SECONDS\}[^\n]*\/\^\[1-9\]\[0-9\]\*\$\/ \? \$ENV\{RUN_CHECKS_KILL_GRACE_SECONDS\} : 5;/);
  assert.match(SOURCE, /alarm\(\$kill_grace\);/);
});
