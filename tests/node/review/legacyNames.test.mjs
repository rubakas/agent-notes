// Nothing a user or a reader of the code meets carries the name of the tool the review was ported from.
// The history lives in specs/, CHANGELOG.md, docs/research/ and THIRD_PARTY_SKILLS.yaml, and only there.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { LEGACY_CAPTURE_DIR } from "../../../agent_notes/data/skills/review/scripts/runDir.mjs";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");

const OLD_NAMES = /agent-flows|agent_flows|(?<![A-Za-z0-9])af[:-]|\baf review|\baf plugin/i;

// Where the old name is history, not a name in use.
const HISTORY = [/^specs\//, /^CHANGELOG\.md$/, /^docs\/research\//, /^THIRD_PARTY_SKILLS\.yaml$/];
// This file spells the pattern it forbids.
const ITSELF = "tests/node/review/legacyNames.test.mjs";
// The header of the credential-pattern leaf still names the generator it was ported with. Its content is
// deliberately not opened in this review work (credential policy), so it is left for the owner to reword.
const NOT_OPENED = /(^|\/)scripts\/lib\/credentialPatterns\.mjs$/;

function trackedFiles() {
  const out = spawnSync("git", ["ls-files", "-z"], { cwd: REPO, encoding: "utf8" });
  assert.equal(out.status, 0, out.stderr);
  return out.stdout.split("\0").filter(Boolean);
}

describe("legacy names", () => {
  it("are absent outside the history files", () => {
    const hits = [];
    for (const file of trackedFiles()) {
      if (file === ITSELF || HISTORY.some((pattern) => pattern.test(file)) || NOT_OPENED.test(file)) continue;
      let text;
      try {
        text = readFileSync(join(REPO, file), "utf8");
      } catch {
        continue; // deleted in the working tree, or not a file
      }
      if (text.includes("\0")) continue;
      // The old run directory is a folder on the user's disk that the skill must recognise and tell them about.
      const lines = text.split("\n").map((line) => line.split(LEGACY_CAPTURE_DIR).join(""));
      lines.forEach((line, index) => {
        if (OLD_NAMES.test(line)) hits.push(`${file}:${String(index + 1)}: ${line.trim().slice(0, 100)}`);
      });
    }
    assert.deepEqual(hits, []);
  });
});
