// A large change is reviewed in parts: the partition rule, the capture that writes the parts,
// the engine that runs correctness and security once per part, and the coverage it records.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { withStep } from "./stepLabel.mjs";

import {
  MAX_PARTS,
  PARTS_MIN_FILES,
  PARTS_MIN_LINES,
  PART_TARGET_LINES,
  classifyFiles,
  diffFileStats,
  needsParts,
  partitionFiles,
  renderPartMaterial,
} from "../../../agent_notes/data/skills/review/scripts/parts.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const CAPTURE = join(SKILL, "scripts", "capture.mjs");
const CHECK = join(SKILL, "scripts", "check.mjs");
const ENGINE_SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");

const file = (path, lines) => ({ path, lines });
const shuffled = (list, seed) => {
  const out = [...list];
  let state = seed;
  for (let i = out.length - 1; i > 0; i--) {
    state = (state * 1103515245 + 12345) % 2147483648;
    const j = state % (i + 1);
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
};

describe("the threshold", () => {
  const files = (count, lines) => Array.from({ length: count }, (_, i) => file(`src/f${String(i)}.py`, lines));
  it("needs parts above 3,000 changed source lines or above 60 source files, not at them", () => {
    assert.equal(PARTS_MIN_LINES, 3000);
    assert.equal(PARTS_MIN_FILES, 60);
    assert.equal(PART_TARGET_LINES, 1500);
    assert.equal(needsParts(files(2, 1500)), false);
    assert.equal(needsParts([file("a.py", 1500), file("b.py", 1501)]), true);
    assert.equal(needsParts(files(60, 1)), false);
    assert.equal(needsParts(files(61, 1)), true);
    assert.equal(needsParts([]), false);
  });
});

describe("partitionFiles", () => {
  it("groups by the top two path segments", () => {
    const { parts } = partitionFiles([
      file("app/models/a.rb", 1300),
      file("app/models/b.rb", 200),
      file("app/views/c.erb", 1300),
      file("lib/x/d.rb", 1500),
    ]);
    assert.deepEqual(parts.map((p) => p.files), [["app/models/a.rb", "app/models/b.rb"], ["app/views/c.erb"], ["lib/x/d.rb"]]);
    assert.deepEqual(parts.map((p) => p.lines), [1500, 1300, 1500]);
    assert.deepEqual(parts.map((p) => p.n), [1, 2, 3]);
  });

  it("keeps a test file with the source file it names, in either naming scheme", () => {
    const { parts } = partitionFiles([
      file("pkg/core/brain.py", 500),
      file("tests/unit/test_brain.py", 500),
      file("web/ui/menu.mjs", 500),
      file("tests/web/menu.test.mjs", 500),
      file("tests/unit/test_orphan.py", 10),
    ]);
    const where = (path) => parts.find((p) => p.files.includes(path)).n;
    assert.equal(where("tests/unit/test_brain.py"), where("pkg/core/brain.py"));
    assert.equal(where("tests/web/menu.test.mjs"), where("web/ui/menu.mjs"));
    assert.ok(parts.every((p) => p.lines <= PART_TARGET_LINES * 2));
  });

  it("makes a single file over the target a part of its own and says so", () => {
    const { parts, notes } = partitionFiles([file("a/b/small.py", 50), file("a/b/huge.py", 4500), file("a/b/tiny.py", 20)]);
    const huge = parts.find((p) => p.files.includes("a/b/huge.py"));
    assert.deepEqual(huge.files, ["a/b/huge.py"]);
    assert.equal(huge.lines, 4500);
    assert.ok(notes.some((note) => /part \d+ has 4500 changed lines, above the target of 1500 \(one file\)/.test(note)), notes.join("|"));
  });

  it("never makes more than eight parts, merging the smallest and recording it", () => {
    const many = Array.from({ length: 12 }, (_, i) => file(`d${String(i).padStart(2, "0")}/x/f.py`, 1000));
    const { parts, notes } = partitionFiles(many);
    assert.equal(MAX_PARTS, 8);
    assert.equal(parts.length, 8);
    assert.deepEqual(parts.map((p) => p.n), [1, 2, 3, 4, 5, 6, 7, 8]);
    assert.equal(parts.flatMap((p) => p.files).length, 12);
    assert.ok(notes.some((note) => /merged two parts to stay within 8 parts/.test(note)));
    assert.ok(notes.some((note) => /above the target/.test(note)), "a merged part above the target is recorded");
  });

  it("spreads the parts evenly: 2,980 lines are two parts of about 1,500, not a full part and a short tail", () => {
    const { parts } = partitionFiles([file("a/x/one.py", 1400), file("b/x/two.py", 750), file("c/x/three.py", 750), file("d/x/four.py", 80)]);
    assert.deepEqual(parts.map((p) => p.lines), [1480, 1500]);
  });

  it("is deterministic on shuffled input", () => {
    const input = [
      ...Array.from({ length: 30 }, (_, i) => file(`m${String(i % 7)}/s${String(i % 3)}/f${String(i)}.py`, 40 + ((i * 37) % 300))),
      file("tests/test_f3.py", 80),
      file("web/f4.test.mjs", 80),
      file("web/f4.mjs", 120),
    ];
    const expected = JSON.stringify(partitionFiles(input));
    for (const seed of [1, 2, 3, 4, 5]) assert.equal(JSON.stringify(partitionFiles(shuffled(input, seed))), expected);
  });

  it("places every file exactly once", () => {
    const input = Array.from({ length: 45 }, (_, i) => file(`m${String(i % 11)}/s/f${String(i)}.py`, 30 + i * 13));
    const { parts } = partitionFiles(input);
    assert.deepEqual(parts.flatMap((p) => p.files).sort(), input.map((f) => f.path).sort());
    assert.ok(parts.length <= MAX_PARTS);
  });
});

// The file list of the brain feature as first written (develop..ff625c1, the brain-pre-fix case),
// with each file's changed lines: 3,451 lines, 1,585 of them source.
const BRAIN = [
  ["CHANGELOG.md", 2],
  ["README.md", 14],
  ["agent_notes/brain/__init__.py", 1],
  ["agent_notes/brain/digest.py", 193],
  ["agent_notes/brain/fs.py", 100],
  ["agent_notes/brain/hooks.py", 98],
  ["agent_notes/brain/index.py", 242],
  ["agent_notes/brain/note.py", 149],
  ["agent_notes/brain/project.py", 56],
  ["agent_notes/brain/recall.py", 92],
  ["agent_notes/brain/redact.py", 26],
  ["agent_notes/brain/settings.py", 29],
  ["agent_notes/cli.py", 42],
  ["agent_notes/commands/brain.py", 185],
  ["agent_notes/commands/config.py", 11],
  ["agent_notes/commands/config_review.py", 2],
  ["agent_notes/commands/doctor.py", 51],
  ["agent_notes/commands/hook/__init__.py", 16],
  ["agent_notes/commands/wizard/execute.py", 3],
  ["agent_notes/commands/wizard/review.py", 37],
  ["agent_notes/config.py", 4],
  ["agent_notes/constants.py", 8],
  ["agent_notes/data/cli/claude.yaml", 1],
  ["agent_notes/domain/state.py", 1],
  ["agent_notes/memory/commands/notes.py", 14],
  ["agent_notes/memory/install.py", 41],
  ["agent_notes/memory/instructions.py", 27],
  ["agent_notes/memory/memory_backend.py", 13],
  ["agent_notes/memory/memory_router.py", 11],
  ["agent_notes/services/installer.py", 2],
  ["agent_notes/services/settings_writer.py", 15],
  ["agent_notes/services/state_store.py", 3],
  ["docs/BRAIN-DEMO.md", 92],
  ["scripts/dev/brain-eval", 113],
  ["tests/conftest.py", 62],
  ["tests/eval/brain/questions.yaml", 16],
  ["tests/functional/brain/__init__.py", 0],
  ["tests/functional/brain/test_brain_cli.py", 40],
  ["tests/functional/brain/test_concurrency.py", 40],
  ["tests/functional/brain/test_hook_exit.py", 76],
  ["tests/functional/brain/test_hooks.py", 136],
  ["tests/functional/brain/test_leak.py", 68],
  ["tests/functional/brain/test_poisoning.py", 68],
  ["tests/unit/brain/__init__.py", 0],
  ["tests/unit/brain/test_digest.py", 154],
  ["tests/unit/brain/test_fs.py", 90],
  ["tests/unit/brain/test_index.py", 189],
  ["tests/unit/brain/test_note.py", 78],
  ["tests/unit/brain/test_project.py", 68],
  ["tests/unit/brain/test_recall_frame.py", 40],
  ["tests/unit/brain/test_redact.py", 38],
  ["tests/unit/commands/test_brain_cli.py", 186],
  ["tests/unit/commands/test_doctor_brain.py", 94],
  ["tests/unit/commands/test_review_install_rows.py", 13],
  ["tests/unit/memory/test_brain_install.py", 191],
  ["tests/unit/scripts/test_brain_eval.py", 88],
  ["tests/unit/services/test_installer_brain.py", 45],
].map(([path, lines]) => file(path, lines));

describe("partitioning by source files, with tests following their source", () => {
  const kinds = classifyFiles(BRAIN);
  const { parts, notes } = partitionFiles(BRAIN);
  const partOf = (path) => parts.find((part) => part.files.includes(path))?.n;

  it("classifies the brain change into 30 source, 23 test and 4 other files", () => {
    assert.equal(kinds.source.length, 30);
    assert.equal(kinds.test.length, 23);
    assert.deepEqual(kinds.other.map((f) => f.path), ["CHANGELOG.md", "README.md", "agent_notes/data/cli/claude.yaml", "docs/BRAIN-DEMO.md"]);
    assert.equal(kinds.source.reduce((sum, f) => sum + f.lines, 0), 1585);
    assert.equal(needsParts(BRAIN), false, "1,585 source lines is below the threshold: the brain change is reviewed whole");
  });

  it("has two parts, none without source, each within the target of source lines", () => {
    assert.equal(parts.length, 2, JSON.stringify(parts.map((p) => p.lines)));
    for (const part of parts) {
      assert.ok(classifyFiles(part.files.map((path) => file(path, 1))).source.length > 0, `part ${String(part.n)} has no source`);
      assert.ok(part.lines <= PART_TARGET_LINES, `part ${String(part.n)}: ${String(part.lines)}`);
    }
    assert.deepEqual(notes, []);
  });

  it("puts a test in the part of the source it names", () => {
    const pairs = [
      ["tests/unit/commands/test_brain_cli.py", "agent_notes/commands/brain.py"],
      ["tests/functional/brain/test_brain_cli.py", "agent_notes/commands/brain.py"],
      ["tests/unit/brain/test_index.py", "agent_notes/brain/index.py"],
      ["tests/unit/brain/test_digest.py", "agent_notes/brain/digest.py"],
      ["tests/unit/commands/test_doctor_brain.py", "agent_notes/commands/doctor.py"],
      ["tests/unit/memory/test_brain_install.py", "agent_notes/memory/install.py"],
      ["tests/unit/services/test_installer_brain.py", "agent_notes/services/installer.py"],
      ["tests/unit/commands/test_review_install_rows.py", "agent_notes/commands/wizard/review.py"],
      ["tests/unit/scripts/test_brain_eval.py", "scripts/dev/brain-eval"],
    ];
    for (const [test, source] of pairs) assert.equal(partOf(test), partOf(source), `${test} with ${source}`);
  });

  it("sends a test that names no source to the part holding the most files of its mirrored package", () => {
    const brainFiles = (n) => parts[n - 1].files.filter((path) => path.startsWith("agent_notes/brain/")).length;
    const most = Math.max(...parts.map((part) => brainFiles(part.n)));
    assert.equal(brainFiles(partOf("tests/functional/brain/test_concurrency.py")), most);
    assert.equal(brainFiles(partOf("tests/functional/brain/test_leak.py")), most);
  });

  it("lists the other files in every part and puts their hunks in part 1 only", () => {
    const others = kinds.other.map((f) => f.path);
    for (const part of parts) assert.deepEqual(part.context, others);
    for (const path of others) assert.equal(partOf(path), 1, path);
    assert.ok(parts.slice(1).every((part) => others.every((path) => !part.files.includes(path))));
  });

  it("places every file exactly once, and is the same on shuffled input", () => {
    assert.deepEqual(parts.flatMap((p) => p.files).sort(), BRAIN.map((f) => f.path).sort());
    const expected = JSON.stringify(partitionFiles(BRAIN));
    for (const seed of [1, 2, 3, 4, 5]) assert.equal(JSON.stringify(partitionFiles(shuffled(BRAIN, seed))), expected);
  });

  it("does not count tests or other files toward the thresholds or the part size", () => {
    assert.equal(needsParts([file("pkg/a.py", 2000), file("tests/test_a.py", 2000)]), false);
    assert.equal(needsParts([file("pkg/a.py", 3000)]), false);
    assert.equal(needsParts([file("pkg/a.py", 2000), file("CHANGELOG.md", 2000)]), false);
    assert.equal(needsParts([file("pkg/a.py", 3001)]), true);
    assert.equal(needsParts(Array.from({ length: 61 }, (_, i) => file(`pkg/f${String(i)}.py`, 1))), true);
    assert.equal(needsParts(Array.from({ length: 70 }, (_, i) => file(`tests/test_f${String(i)}.py`, 100))), false);
    const { parts: sized } = partitionFiles([file("pkg/a.py", 500), file("pkg/b.py", 90), file("tests/test_b.py", 800)]);
    assert.equal(sized.length, 1);
    assert.equal(sized[0].lines, 590);
  });

  it("reviews every current eval case whole: none comes out above the thresholds", () => {
    const cases = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "eval", "review", "cases");
    const repo = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
    for (const id of readdirSync(cases)) {
      const text = readFileSync(join(cases, id, "case.yaml"), "utf8");
      if (!/^materialise: this-repo$/m.test(text)) continue;
      const base = /^base: "?([^"\n]+)"?$/m.exec(text)[1];
      const head = /^head: "?([^"\n]+)"?$/m.exec(text)[1];
      const out = spawnSync("git", ["diff", "--numstat", `${base}..${head}`], { cwd: repo, encoding: "utf8" });
      if (out.status !== 0) continue; // the commit is not in this clone
      const files = out.stdout.split("\n").filter(Boolean).map((line) => {
        const [added, removed, path] = line.split("\t");
        return file(path, (Number(added) || 0) + (Number(removed) || 0));
      });
      assert.ok(files.length > 0, id);
      assert.equal(needsParts(files), false, `${id} would be split`);
    }
  });

  it("has no parts for a change with no source file", () => {
    assert.deepEqual(partitionFiles([file("tests/test_a.py", 900), file("README.md", 400)]), { parts: [], notes: [] });
  });

  it("classifies by path and name: test directories and names, docs, lockfiles, data outside a source package", () => {
    const kind = (path, ...rest) => {
      const k = classifyFiles([file(path, 1), ...rest.map((p) => file(p, 1))]);
      return ["source", "test", "other"].find((name) => k[name].some((f) => f.path === path));
    };
    for (const path of ["tests/x.py", "pkg/__tests__/x.mjs", "spec/x_spec.rb", "pkg/test_x.py", "pkg/x_test.go", "pkg/x.test.mjs", "pkg/x.spec.ts"]) {
      assert.equal(kind(path), "test", path);
    }
    for (const path of ["README.md", "notes.txt", "Gemfile.lock", "package-lock.json", "docs/a.md"]) assert.equal(kind(path), "other", path);
    assert.equal(kind("data/models/a.yaml"), "other");
    assert.equal(kind("pkg/settings.toml", "pkg/main.py"), "source");
    assert.equal(kind("pkg/main.py"), "source");
    assert.equal(kind("scripts/dev/brain-eval"), "source");
  });
});

describe("diffFileStats and the part material", () => {
  const DIFF = [
    "diff --git a/a.py b/a.py",
    "index 1..2 100644",
    "--- a/a.py",
    "+++ b/a.py",
    "@@ -1,2 +1,3 @@",
    " keep",
    "-old",
    "+new",
    "+more",
    "diff --git a/b/c.py b/b/c.py",
    "--- a/b/c.py",
    "+++ b/b/c.py",
    "@@ -1 +1 @@",
    "-x",
    "+y",
    "",
  ].join("\n");

  it("counts the added and removed lines of each file, not the file markers", () => {
    assert.deepEqual(diffFileStats(DIFF).map(({ path, lines }) => ({ path, lines })), [
      { path: "a.py", lines: 3 },
      { path: "b/c.py", lines: 2 },
    ]);
  });

  it("writes a part's own hunks and no other file's", () => {
    const stats = diffFileStats(DIFF);
    const text = renderPartMaterial({ n: 2, files: ["b/c.py"], lines: 2 }, 3, stats, "/run");
    assert.match(text, /part 2 of 3/);
    assert.match(text, /diff --git a\/b\/c\.py b\/b\/c\.py/);
    assert.doesNotMatch(text, /diff --git a\/a\.py/);
    assert.match(text, /\/run\/material\.md/);
  });
});

function git(cwd, ...args) {
  const out = spawnSync("git", args, {
    cwd,
    encoding: "utf8",
    env: { ...process.env, GIT_AUTHOR_NAME: "t", GIT_AUTHOR_EMAIL: "t@example.com", GIT_COMMITTER_NAME: "t", GIT_COMMITTER_EMAIL: "t@example.com", GIT_CONFIG_NOSYSTEM: "1" },
  });
  assert.equal(out.status, 0, out.stderr);
  return out.stdout.trim();
}

function repoWith(fileCount, linesEach) {
  const repo = mkdtempSync(join(tmpdir(), "review-parts."));
  git(repo, "init", "-q", "-b", "main");
  writeFileSync(join(repo, "README.md"), "base\n");
  git(repo, "add", "-A");
  git(repo, "commit", "-q", "-m", "base");
  for (let i = 0; i < fileCount; i++) {
    const dir = join(repo, `pkg${String(i % 3)}`, "mod");
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, `f${String(i)}.py`), Array.from({ length: linesEach }, (_, n) => `line_${String(i)}_${String(n)} = ${String(n)}`).join("\n") + "\n");
  }
  git(repo, "add", "-A");
  git(repo, "commit", "-q", "-m", "the change");
  return repo;
}

const capture = (repo) => {
  const out = spawnSync(process.execPath, [CAPTURE, "--base", "HEAD~1"], {
    cwd: repo,
    encoding: "utf8",
    env: { ...process.env, GIT_CONFIG_NOSYSTEM: "1" },
  });
  return JSON.parse(out.stdout);
};

describe("capture", () => {
  it("writes no part files and reports no parts below the threshold", () => {
    const meta = capture(repoWith(3, 20));
    assert.equal(meta.ok, undefined);
    assert.deepEqual(meta.parts, []);
    assert.equal(existsSync(join(meta.runDir, "material.part-1.md")), false);
    assert.deepEqual(JSON.parse(readFileSync(join(meta.runDir, "meta.json"), "utf8")).parts, []);
  });

  it("writes material.part-<n>.md beside material.md and records the parts in the output and meta.json", () => {
    const meta = capture(repoWith(62, 30));
    assert.ok(meta.parts.length >= 2, JSON.stringify(meta.parts));
    assert.ok(existsSync(join(meta.runDir, "material.md")));
    const all = [];
    for (const part of meta.parts) {
      const text = readFileSync(join(meta.runDir, `material.part-${String(part.n)}.md`), "utf8");
      assert.match(text, new RegExp(`part ${String(part.n)} of ${String(meta.parts.length)}`));
      for (const path of part.files) {
        assert.ok(text.includes(`diff --git a/${path} b/${path}`), `${path} missing from part ${String(part.n)}`);
        all.push(path);
      }
      const others = meta.parts.filter((other) => other.n !== part.n).flatMap((other) => other.files);
      for (const path of others) assert.ok(!text.includes(`diff --git a/${path} b/${path}`), `${path} leaked into part ${String(part.n)}`);
    }
    assert.equal(all.length, 62);
    assert.deepEqual(JSON.parse(readFileSync(join(meta.runDir, "meta.json"), "utf8")).parts, meta.parts);
    assert.ok(meta.parts.every((part) => Number.isInteger(part.lines) && part.lines > 0));
  });
});

// The engine, run with scripted agents.
const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log, pipeline) {\n${ENGINE_SRC.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);

const PARTS = [
  { n: 1, files: ["a/x.py", "tests/test_x.py"], lines: 500 },
  { n: 2, files: ["b/y.py"], lines: 400 },
  { n: 3, files: ["c/z.py"], lines: 300 },
];

async function runEngine(args, answer = () => undefined) {
  const calls = [];
  const logs = [];
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    calls.push({ prompt, opts });
    const custom = answer(opts.label, prompt);
    if (custom !== undefined) return custom;
    if (opts.label.startsWith("verify")) {
      return { codeReviewFindings: [{ claim: `claim from ${opts.label}`, file: "a.py", line: 1, verdict: "CONFIRMED", severity: "minor" }] };
    }
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const pipeline = async (items, fn) => Promise.all(items.map((item) => fn(item).catch(() => null)));
  const value = await ENGINE({ runDir: "/run", root: "/work/repo", hasSpecs: false, ...args }, agent, parallel, () => {}, (line) => logs.push(line), pipeline);
  return { calls, logs, value };
}

describe("the engine with parts", () => {
  it("runs correctness and security once per part, labelled n/N, with that part's material", async () => {
    const { calls } = await runEngine({ parts: PARTS });
    const labels = calls.map((call) => call.opts.label);
    for (const n of [1, 2, 3]) {
      assert.ok(labels.includes(`correctness ${String(n)}/3`));
      assert.ok(labels.includes(`security ${String(n)}/3`));
      assert.ok(labels.includes(`verify ${String(n)}/3`));
    }
    assert.equal(labels.filter((label) => label === "correctness" || label === "security").length, 0);
    const second = calls.find((call) => call.opts.label === "correctness 2/3").prompt;
    assert.ok(second.includes("/run/material.part-2.md"));
    assert.ok(!second.includes("material.part-1.md"));
    assert.ok(second.includes("a/x.py, tests/test_x.py, b/y.py, c/z.py"), "the full changed-file list is given");
    assert.match(second, /name that part, never drop it/);
    assert.match(second, /part 2 of 3/);
  });

  it("keeps radius, falsifiability and standards whole-change, and verifies them in one call", async () => {
    const { calls } = await runEngine({ parts: PARTS });
    for (const label of ["radius", "falsifiability", "standards"]) {
      assert.equal(calls.filter((call) => call.opts.label === label).length, 1, label);
    }
    const whole = calls.filter((call) => call.opts.label === "verify");
    assert.equal(whole.length, 1);
    assert.ok(whole[0].prompt.includes("falsifiability output"));
    assert.ok(whole[0].prompt.includes("standards output"));
    assert.ok(!whole[0].prompt.includes("correctness 1/3 output"));
  });

  it("starts no verify before every part's review is done: the findings are deduplicated across parts first", async () => {
    const order = [];
    const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
      order.push(`start ${opts.label}`);
      if (opts.label.startsWith("verify")) return { codeReviewFindings: [] };
      if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
      return `${opts.label} output`;
    };
    const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
    const pipeline = async (items, fn) => Promise.all(items.map((item) => fn(item)));
    await ENGINE({ runDir: "/run", root: "/work/repo", hasSpecs: false, parts: PARTS }, agent, parallel, () => {}, () => {}, pipeline);
    const firstVerify = order.findIndex((entry) => entry.startsWith("start verify"));
    for (const label of ["correctness 1/3", "correctness 3/3", "security 3/3", "falsifiability", "standards"]) {
      assert.ok(order.indexOf(`start ${label}`) < firstVerify, `${label} must start before the first verify: ${order.join(", ")}`);
    }
  });

  it("concatenates the verify outputs part by part, then the whole change", async () => {
    const { value } = await runEngine({ parts: PARTS });
    assert.deepEqual(
      value.verify.codeReviewFindings.map((entry) => entry.claim),
      ["claim from verify 1/3", "claim from verify 2/3", "claim from verify 3/3", "claim from verify"]
    );
  });

  it("records every dimension as ran when every part ran, and the parts in the coverage notes", async () => {
    const { value } = await runEngine({ parts: PARTS, partNotes: ["part 2 has 900 changed lines, above the target of 800 (one file)"] });
    assert.ok(value.coverage.ran.includes("correctness") && value.coverage.ran.includes("security"));
    assert.deepEqual(value.coverage.failed, []);
    assert.deepEqual(value.coverage.notes, [
      "reviewed in 3 parts",
      "part 2 has 900 changed lines, above the target of 800 (one file)",
      "a finder gave no readable findings index: the findings were verified without deduplication",
    ]);
  });

  it("names a failed part in failed and does not count its dimension as ran", async () => {
    const { value, logs } = await runEngine({ parts: PARTS }, (label) => {
      if (label === "correctness 3/3") throw new Error("part three blew up");
      return undefined;
    });
    assert.deepEqual(value.coverage.failed, [{ step: "correctness[part 3]", reason: "part three blew up" }]);
    assert.ok(!value.coverage.ran.includes("correctness"));
    assert.ok(value.coverage.ran.includes("security"));
    assert.ok(logs.some((line) => /correctness\[part 3\] failed/.test(line)));
  });

  it("ends the run when a part's verify returns nothing", async () => {
    await assert.rejects(runEngine({ parts: PARTS }, (label) => (label === "verify 2/3" ? null : undefined)), /verify returned no output/);
  });

  it("is the whole-change engine, with no part labels, when there are no parts or the parts are malformed", async () => {
    for (const parts of [undefined, [], "x", [{ n: "1" }], [{ n: 0, files: [] }]]) {
      const { calls, value } = await runEngine({ parts });
      const labels = calls.map((call) => call.opts.label);
      assert.ok(labels.includes("correctness") && labels.includes("security") && labels.includes("verify"));
      assert.ok(!labels.some((label) => /\d\/\d/.test(label)));
      assert.ok(!("notes" in value.coverage));
    }
  });
});

describe("check.mjs on the coverage of a review in parts", () => {
  function run(coverage) {
    const dir = mkdtempSync(join(tmpdir(), "review-cov."));
    mkdirSync(join(dir, "out"));
    writeFileSync(join(dir, "out", "verify.json"), JSON.stringify({ codeReviewFindings: [] }));
    writeFileSync(join(dir, "out", "coverage.json"), JSON.stringify(coverage));
    return spawnSync(process.execPath, [CHECK, "verdict", dir], { encoding: "utf8" });
  }
  const ran = ["falsifiability", "radius", "standards"];

  it("refuses the verdict and names the failed part", () => {
    const result = run({
      ran: [...ran, "security"],
      failed: [{ step: "correctness[part 3]", reason: "part three blew up" }],
      skipped: [{ step: "delivery", reason: "no spec sources" }, { step: "spec", reason: "no spec sources" }],
    });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /READINESS NOT ESTABLISHED · correctness\[part 3\] did not run \(part three blew up\)/);
  });

  it("accepts several failed parts of one dimension, and notes", () => {
    const result = run({
      ran: [...ran, "security"],
      failed: [{ step: "correctness[part 1]", reason: "a" }, { step: "correctness[part 3]", reason: "b" }],
      skipped: [{ step: "delivery", reason: "no spec sources" }, { step: "spec", reason: "no spec sources" }],
      notes: ["reviewed in 3 parts"],
    });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /correctness\[part 1\].*correctness\[part 3\]/);
  });

  it("still refuses a dimension that is missing, doubled, or a part step under ran", () => {
    const skipped = [{ step: "delivery", reason: "no spec sources" }, { step: "spec", reason: "no spec sources" }];
    assert.notEqual(run({ ran, failed: [], skipped }).status, 0, "correctness and security missing");
    assert.notEqual(run({ ran: [...ran, "security", "correctness[part 1]"], failed: [], skipped }).status, 0);
    assert.notEqual(run({ ran: [...ran, "security", "correctness"], failed: [{ step: "correctness[part 1]", reason: "x" }], skipped }).status, 0);
  });
});
