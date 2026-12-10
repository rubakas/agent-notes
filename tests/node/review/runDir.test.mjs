// Where a review writes is spelled once (scripts/runDir.mjs); everything else derives from it.

import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import {
  CAPTURE_COMPONENTS,
  CAPTURE_DIR,
  CAPTURE_MARKER,
  LEGACY_CAPTURE_DIR,
  escapeForRegExp,
} from "../../../agent_notes/data/skills/review/scripts/runDir.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");

const filesUnder = (dir) =>
  readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? filesUnder(path) : [path];
  });

describe("the run directory", () => {
  it("is under .claude/tmp/review, one folder per run, and each component is listed outermost first", () => {
    assert.equal(CAPTURE_DIR, ".claude/tmp/review");
    assert.deepEqual(CAPTURE_COMPONENTS, [".claude", ".claude/tmp", ".claude/tmp/review"]);
    assert.equal(CAPTURE_COMPONENTS.at(-1), CAPTURE_DIR);
    assert.equal(CAPTURE_MARKER, `/${CAPTURE_DIR}/`);
  });

  it("is told to the reader in SKILL.md and in the capture reference", () => {
    for (const file of ["SKILL.md", join("references", "capture.md")]) {
      assert.ok(readFileSync(join(SKILL, file), "utf8").includes(CAPTURE_DIR), file);
    }
  });

  it("is spelled in no script, engine file or reference other than runDir.mjs", () => {
    const spellings = [CAPTURE_DIR, LEGACY_CAPTURE_DIR];
    const found = [];
    for (const path of filesUnder(SKILL)) {
      if (path.endsWith(join("scripts", "runDir.mjs"))) continue;
      const rel = relative(SKILL, path);
      // The prose names the folder for the reader; code and prompts must not.
      if (rel.endsWith(".md")) continue;
      const text = readFileSync(path, "utf8");
      for (const spelling of spellings) if (text.includes(spelling)) found.push(`${rel}: ${spelling}`);
    }
    assert.deepEqual(found, []);
  });

  it("escapes what a RegExp treats specially", () => {
    assert.ok(new RegExp(escapeForRegExp(CAPTURE_DIR)).test(CAPTURE_DIR));
    assert.equal(new RegExp(escapeForRegExp(".a+b")).test("xaab"), false);
  });
});
