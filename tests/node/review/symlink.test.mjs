// The skill can be linked into ~/.claude/skills, so the scripts run through a symlinked path.
// import.meta.url is symlink-resolved and process.argv[1] is not: the main-module guard must
// resolve argv[1] too, or the script exits 0 having done nothing.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, before, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const realSkill = realpathSync(join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review"));
let root;
let linkSkill;
let missingDir;

before(() => {
  root = realpathSync(mkdtempSync(join(tmpdir(), "review-symlink-")));
  mkdirSync(join(root, "skills"));
  linkSkill = join(root, "skills", "review");
  symlinkSync(realSkill, linkSkill);
  missingDir = join(root, "nonexistent");
});

after(() => rmSync(root, { recursive: true, force: true }));

function run(skillDir, script, args) {
  const r = spawnSync(process.execPath, [join(skillDir, "scripts", script), ...args], {
    cwd: root,
    encoding: "utf8",
  });
  const norm = (text) => text.split(skillDir).join("<SKILL>");
  return { code: r.status, stdout: norm(r.stdout), stderr: norm(r.stderr) };
}

describe("scripts run through a symlinked skill dir", () => {
  it("check.mjs verdict behaves the same through the symlink", () => {
    const real = run(realSkill, "check.mjs", ["verdict", missingDir]);
    const linked = run(linkSkill, "check.mjs", ["verdict", missingDir]);
    assert.equal(real.code, 1);
    assert.match(real.stdout + real.stderr, /READINESS NOT ESTABLISHED/u);
    assert.deepEqual(linked, real);
  });

  it("capture.mjs refuses an unknown flag the same way through the symlink", () => {
    const real = run(realSkill, "capture.mjs", ["--bogus", "x"]);
    const linked = run(linkSkill, "capture.mjs", ["--bogus", "x"]);
    assert.equal(real.code, 2);
    assert.match(real.stdout, /^\{"ok":false,/u);
    assert.deepEqual(linked, real);
  });
});
