// The Workflow tool starts a script it can read: a path in the session's working tree, not an installed skill
// directory. Capture therefore copies the engine into the run directory (inside the reviewed repository, self-ignored)
// and returns its path as `engineScript`; the docs tell the lead to use only that path.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, sep } from "node:path";
import { after, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const SKILL = join(here, "..", "..", "..", "agent_notes", "data", "skills", "review");
const CAPTURE = join(SKILL, "scripts", "capture.mjs");
const ENGINE = join(SKILL, "engine", "review.js");
const SECURITY = join(SKILL, "..", "security-audit");

const roots = [];
after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});
const ENV = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", GIT_TERMINAL_PROMPT: "0" };
const git = (cwd, ...args) => {
  const r = spawnSync("git", args, { cwd, encoding: "utf8", env: ENV });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout.trim();
};
const sha = (file) => createHash("sha256").update(readFileSync(file)).digest("hex");

function repo() {
  const dir = realpathSync(mkdtempSync(join(tmpdir(), "review-engine-copy-")));
  roots.push(dir);
  git(dir, "init", "-q", "-b", "main");
  for (const [k, v] of [["user.name", "T"], ["user.email", "t@example.invalid"], ["commit.gpgsign", "false"]]) git(dir, "config", k, v);
  writeFileSync(join(dir, "a.txt"), "one\n");
  git(dir, "add", "-A");
  git(dir, "commit", "-q", "-m", "base");
  git(dir, "checkout", "-q", "-b", "feature");
  writeFileSync(join(dir, "a.txt"), "one\ntwo\n");
  git(dir, "commit", "-qam", "change");
  return dir;
}
const capture = (cwd) => {
  const r = spawnSync(process.execPath, [CAPTURE, "--base", "main"], { cwd, encoding: "utf8", env: ENV });
  assert.equal(r.status, 0, r.stdout + r.stderr);
  return JSON.parse(r.stdout);
};

describe("the engine copy in the run directory", () => {
  it("is byte for byte the engine the skill ships, at the path capture returns", () => {
    const root = repo();
    const meta = capture(root);
    assert.equal(meta.engineScript, join(meta.runDir, "engine", "review.js"));
    assert.equal(sha(meta.engineScript), sha(ENGINE));
    assert.ok(meta.engineScript.startsWith(`${root}${sep}`), "inside the reviewed repository, so inside the session's tree");
    assert.equal(statSync(meta.engineScript).mode & 0o077, 0, "private to the user");
    assert.equal(JSON.parse(readFileSync(join(meta.runDir, "meta.json"), "utf8")).engineScript, meta.engineScript);
  });

  it("is ignored by git, left out of the captured material, and invisible to check-tree", () => {
    const root = repo();
    const meta = capture(root);
    assert.equal(git(root, "status", "--porcelain"), "");
    for (const file of readdirSync(meta.runDir).filter((f) => /\.(md|patch|txt)$/.test(f))) {
      assert.doesNotMatch(readFileSync(join(meta.runDir, file), "utf8"), /engine\/review\.js/, file);
    }
    const tree = spawnSync(process.execPath, [CAPTURE, "check-tree", meta.runDir], { cwd: root, encoding: "utf8", env: ENV });
    assert.deepEqual(JSON.parse(tree.stdout), { changed: [] });
  });

  it("does not depend on where it sits: it imports nothing and reads nothing beside itself", () => {
    const text = readFileSync(ENGINE, "utf8");
    assert.doesNotMatch(text, /^\s*import\s/m);
    assert.doesNotMatch(text, /\brequire\s*\(|import\.meta|__dirname|__filename|readFileSync|process\.argv/);
  });

  it("each capture has its own copy", () => {
    const root = repo();
    const first = capture(root);
    const second = capture(root);
    assert.notEqual(first.engineScript, second.engineScript);
    assert.ok(existsSync(first.engineScript) && existsSync(second.engineScript));
  });
});

describe("the security checklists in the run directory", () => {
  it("are copied byte for byte, and securitySkill names the copy, which is under the run directory", () => {
    const meta = capture(repo());
    assert.equal(meta.securitySkill, join(meta.runDir, "security-audit"));
    const copied = readdirSync(meta.securitySkill).sort();
    assert.ok(copied.includes("ATTACK-CLASSES.md"));
    for (const name of copied) {
      assert.match(name, /^[A-Z][A-Z-]*\.md$/);
      assert.equal(sha(join(meta.securitySkill, name)), sha(join(SECURITY, name)), name);
    }
  });
});

describe("the procedure starts the engine from the copy", () => {
  const read = (file) => readFileSync(join(SKILL, file), "utf8");
  const docs = { "SKILL.md": read("SKILL.md"), "references/engine.md": read("references/engine.md"), "references/pr-mode.md": read("references/pr-mode.md") };

  it("never tells the lead to pass a path under the skill directory as scriptPath", () => {
    for (const [name, text] of Object.entries(docs)) {
      for (const line of text.split("\n")) {
        if (!/scriptPath/.test(line)) continue;
        assert.doesNotMatch(line, /<skill dir>\/engine|skill dir>\/engine\/review\.js|~\/\.claude\/skills|\.claude\/plugins/, `${name}: ${line.slice(0, 160)}`);
      }
      assert.doesNotMatch(text, /start `<skill dir>\/engine\/review\.js`/, name);
    }
  });

  it("says scriptPath is capture's engineScript, in engine.md, SKILL.md and pr-mode.md", () => {
    for (const [name, text] of Object.entries(docs)) assert.match(text, /engineScript/, name);
    assert.match(docs["references/engine.md"], /`scriptPath` set to the `engineScript` of the capture output/);
  });
});
