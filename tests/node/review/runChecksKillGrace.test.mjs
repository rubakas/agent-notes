// The grace between TERM and KILL for a command that outlived its limit is RUN_CHECKS_KILL_GRACE_SECONDS.
// Its default is five seconds, in both places that wait: the shell loop and the perl wrapper. The value is read by one
// rule: one to four digits (leading zeros are decimal), 1 to 3600, else the default.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(
  path.join(HERE, "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr", "run-checks.sh"),
  "utf8"
);
const FUNCTION = /^normalise_kill_grace\(\) \{\n[\s\S]*?\n\}\n/m.exec(SOURCE)?.[0];

function graceFor(value) {
  const r = spawnSync("zsh", ["-c", `${FUNCTION}\nnormalise_kill_grace "$1"`, "zsh", value], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
}

test("the kill grace defaults to five seconds in the shell and in the perl wrapper", () => {
  assert.ok(FUNCTION, "normalise_kill_grace is defined");
  assert.match(SOURCE, /^kill_grace=\$\(normalise_kill_grace "\$\{RUN_CHECKS_KILL_GRACE_SECONDS:-5\}"\)$/m);
  assert.match(SOURCE, /\(\( i < kill_grace \* 10 \)\)/);
  assert.match(SOURCE, /\? \$kill_env \+ 0 : 5;/);
  assert.match(SOURCE, /alarm\(\$kill_grace\);/);
  assert.equal(graceFor(""), "5");
});

test("the kill grace takes one to four digits between 1 and 3600, in decimal, and anything else is 5", () => {
  const cases = { "1": "1", "7": "7", "007": "7", "0010": "10", "3600": "3600", "0": "5", "00": "5", "3601": "5", "9999": "5", "12345": "5", "000000000000000000007": "5", "99999999999999999999999": "5", "-3": "5", "1.5": "5", "abc": "5", "1 ": "5", " 1": "5" };
  for (const [input, want] of Object.entries(cases)) assert.equal(graceFor(input), want, JSON.stringify(input));
});

test("the perl wrapper reads the value by the same rule", () => {
  const PERL = /my \$kill_env = [^\n]*\nmy \$kill_grace = [^\n]*\n/.exec(SOURCE)?.[0];
  assert.ok(PERL, "the perl rule is in the wrapper");
  for (const [input, want] of [["007", 7], ["0", 5], ["3601", 5], ["12345", 5], ["000000000000000000007", 5], ["abc", 5], ["3600", 3600]]) {
    const r = spawnSync("perl", ["-e", `${PERL}\nprint $kill_grace;`], { encoding: "utf8", env: { ...process.env, RUN_CHECKS_KILL_GRACE_SECONDS: input } });
    assert.equal(r.stdout, String(want), JSON.stringify(input));
  }
});
