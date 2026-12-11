// The merge of findings reported twice, before the verifier reads them: the pure script, and the
// engine that uses it (one entry per defect, verified in chunks by file).

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { withStep } from "./stepLabel.mjs";

import {
  DEDUPE_LINE_GAP,
  VERIFY_CHUNK_ENTRIES,
  chunkGroups,
  dedupeEntries,
  parseIndex,
  renderGroups,
} from "../../../agent_notes/data/skills/review/scripts/dedupe.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const ENGINE_SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");

let nextId = 0;
const entry = (file, start, end, claim, over = {}) => ({ id: nextId++, file, start, end, kind: "code", severity: "major", claim, origin: "correctness 1/2", dim: "correctness", ...over });

describe("parseIndex", () => {
  const text = [
    "Findings, in prose.",
    "",
    "FINDINGS INDEX:",
    "FINDING 1 | agent_notes/brain/fs.py:40-52 | code | major | The project name is joined into the path unchecked",
    "- FINDING 2 | `/work/repo/agent_notes/cli.py`:7 | test | minor | A test that cannot fail | with a pipe",
    "FINDING 3 | agent_notes/config.py | code | blocking | No line number given",
  ].join("\n");

  it("reads each line: file, range, kind, severity and claim, the body without the index", () => {
    const out = parseIndex(text, "/work/repo");
    assert.equal(out.ok, true);
    assert.equal(out.body, "Findings, in prose.");
    assert.deepEqual(
      out.entries.map(({ n, file, start, end, kind, severity }) => ({ n, file, start, end, kind, severity })),
      [
        { n: 1, file: "agent_notes/brain/fs.py", start: 40, end: 52, kind: "code", severity: "major" },
        { n: 2, file: "agent_notes/cli.py", start: 7, end: 7, kind: "test", severity: "minor" },
        { n: 3, file: "agent_notes/config.py", start: undefined, end: undefined, kind: "code", severity: "blocking" },
      ]
    );
    assert.equal(out.entries[1].claim, "A test that cannot fail | with a pipe");
  });

  it("accepts `none` after the heading, and a bold heading", () => {
    assert.deepEqual(parseIndex("Nothing found.\n\nFINDINGS INDEX:\nnone", "/r"), { ok: true, entries: [], body: "Nothing found." });
    assert.equal(parseIndex("x\n**FINDINGS INDEX:** none", "/r").ok, true);
  });

  it("is not ok without a heading, or with a heading and nothing readable under it", () => {
    assert.equal(parseIndex("just prose", "/r").ok, false);
    assert.equal(parseIndex("x\nFINDINGS INDEX:\nsome free text", "/r").ok, false);
    assert.equal(parseIndex("x\nFINDINGS INDEX:\nFINDING 1 | a.py:1 | maybe | major | bad kind", "/r").ok, false);
  });
});

describe("dedupeEntries", () => {
  it("merges two parts reporting the same lines in different words into one, keeping every source", () => {
    const a = entry("agent_notes/brain/fs.py", 40, 52, "The project name reaches the write path unchecked, so a traversal escapes the brain folder", { origin: "correctness 1/2" });
    const b = entry("agent_notes/brain/fs.py", 41, 50, "--project ../../x writes outside", { origin: "security 2/2", dim: "security", severity: "blocking" });
    const groups = dedupeEntries([b, a]);
    assert.equal(groups.length, 1);
    assert.deepEqual(groups[0].sources, [a.id, b.id].sort((x, y) => x - y));
    assert.equal(groups[0].claim, a.claim, "the longest claim is the primary");
    assert.deepEqual(groups[0].alsoReported, ["--project ../../x writes outside"]);
    assert.equal(groups[0].severity, "blocking", "the highest proposed severity");
    assert.deepEqual([groups[0].start, groups[0].end], [40, 52]);
  });

  it("keeps adjacent but distinct defects 10 lines apart as two", () => {
    const groups = dedupeEntries([entry("a.py", 10, 12, "first defect in the function"), entry("a.py", 22, 24, "second defect further down")]);
    assert.equal(groups.length, 2);
  });

  it("merges ranges that come within the gap, and not one line further", () => {
    assert.equal(DEDUPE_LINE_GAP, 3);
    assert.equal(dedupeEntries([entry("a.py", 10, 12, "x one"), entry("a.py", 15, 16, "x two")]).length, 1);
    assert.equal(dedupeEntries([entry("a.py", 10, 12, "x one"), entry("a.py", 16, 17, "x two")]).length, 2);
  });

  it("never merges entries of different files, or a finding about a test with a code defect", () => {
    assert.equal(dedupeEntries([entry("a.py", 10, 12, "x"), entry("b.py", 10, 12, "x")]).length, 2);
    const groups = dedupeEntries([entry("t.py", 10, 12, "defect in code"), entry("t.py", 10, 12, "this test cannot fail", { kind: "test" })]);
    assert.equal(groups.length, 2);
    assert.deepEqual(groups.map((g) => g.kind).sort(), ["code", "test"]);
  });

  it("leaves an entry with no line number as a group of its own", () => {
    assert.equal(dedupeEntries([entry("a.py", undefined, undefined, "x"), entry("a.py", undefined, undefined, "y"), entry("a.py", 3, 3, "z")]).length, 3);
  });

  it("is the same whatever order the entries arrive in, and every id lands in exactly one group", () => {
    const all = [
      entry("a.py", 1, 5, "one"), entry("a.py", 6, 9, "two overlapping one"), entry("a.py", 40, 41, "far away"),
      entry("b.py", 3, 3, "b one"), entry("b.py", 3, 3, "b one again in other words"), entry("c.py", undefined, undefined, "no line"),
    ];
    const expected = JSON.stringify(dedupeEntries(all));
    assert.equal(JSON.stringify(dedupeEntries([...all].reverse())), expected);
    assert.deepEqual(dedupeEntries(all).flatMap((g) => g.sources).sort((x, y) => x - y), all.map((e) => e.id).sort((x, y) => x - y));
  });

  it("numbers the groups from 1 in file and line order, and renders them with the other wordings under each", () => {
    const groups = dedupeEntries([entry("b.py", 3, 3, "late"), entry("a.py", 9, 9, "early primary claim"), entry("a.py", 9, 9, "short")]);
    assert.deepEqual(groups.map((g) => [g.id, g.file]), [[1, "a.py"], [2, "b.py"]]);
    const text = renderGroups(groups);
    assert.match(text, /^\[g1\] a\.py:9 \| about code \| highest proposed major \| \[c\d+ major\] early primary claim\n    other claim: \[c\d+ major\] short\n\[g2\] b\.py:3 /);
  });
});

describe("chunkGroups", () => {
  const groups = (files) => files.flatMap(([file, count]) => Array.from({ length: count }, (_, i) => ({ id: 0, file, start: i })));

  it("is about 25 entries per chunk and keeps a file's entries together", () => {
    assert.equal(VERIFY_CHUNK_ENTRIES, 25);
    const chunks = chunkGroups(groups([["a.py", 10], ["b.py", 10], ["c.py", 10], ["d.py", 3]]));
    assert.deepEqual(chunks.map((chunk) => chunk.length), [20, 13]);
    for (const chunk of chunks) assert.equal(new Set(chunk.map((g) => g.file)).size, chunk.length === 20 ? 2 : 2);
  });

  it("splits a file with more than 25 entries at 25, and returns one empty chunk for no entries", () => {
    assert.deepEqual(chunkGroups(groups([["big.py", 60]])).map((chunk) => chunk.length), [25, 25, 10]);
    assert.deepEqual(chunkGroups([]), [[]]);
  });
});

// The engine, run with scripted finders that answer with an index.
const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log, pipeline) {\n${ENGINE_SRC.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);
const index = (lines) => `prose\n\nFINDINGS INDEX:\n${lines.length ? lines.join("\n") : "none"}`;

async function runEngine(args, answer) {
  const calls = [];
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    calls.push({ prompt, opts });
    const custom = answer(opts.label, prompt);
    if (custom !== undefined) return custom;
    if (opts.label.startsWith("verify")) return { codeReviewFindings: [{ claim: `from ${opts.label}`, file: "a.py", line: 1, verdict: "CONFIRMED", severity: "minor" }] };
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    return `${opts.label} output`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const pipeline = async (items, fn) => Promise.all(items.map((item) => fn(item).catch(() => null)));
  const value = await ENGINE({ runDir: "/run", root: "/work/repo", hasSpecs: false, ...args }, agent, parallel, () => {}, () => {}, pipeline);
  return { calls, value };
}

const PARTS = [{ n: 1, files: ["a.py"], lines: 500 }, { n: 2, files: ["b.py"], lines: 400 }];
const finder = (label) => {
  if (label === "correctness 1/2") return index(["FINDING 1 | a.py:10-14 | code | major | The handler drops the guard"]);
  if (label === "security 2/2") return index(["FINDING 1 | a.py:11-13 | code | blocking | Unchecked input reaches the handler and skips the guard entirely"]);
  if (label === "correctness 2/2") return index(["FINDING 1 | b.py:3 | code | minor | Another defect"]);
  if (label.startsWith("correctness") || label.startsWith("security") || ["falsifiability", "standards"].includes(label)) return index([]);
  return undefined;
};

describe("the engine with deduplication", () => {
  it("asks every finder, and only the finders, for the findings index", async () => {
    const { calls } = await runEngine({}, () => undefined);
    for (const call of calls) {
      const has = call.prompt.includes("<findings-index>");
      assert.equal(has, ["correctness", "security", "falsifiability", "standards"].includes(call.opts.label), call.opts.label);
    }
  });

  it("verifies a defect two parts both reported once, and says what it merged", async () => {
    const { calls, value } = await runEngine({ parts: PARTS }, finder);
    const verifies = calls.filter((call) => call.opts.label.startsWith("verify"));
    assert.equal(verifies.length, 1, "one verify call for the 2 defects, not one per part and one for the whole change");
    assert.equal(verifies[0].opts.label, "verify");
    const prompt = verifies[0].prompt;
    assert.equal((prompt.match(/\[g\d+\]/g) || []).length, 2);
    assert.match(prompt, /\[g1\] a\.py:10-14 \| about code \| highest proposed blocking \| \[c\d+ blocking\] Unchecked input reaches the handler/);
    assert.match(prompt, /other claim: \[c\d+ major\] The handler drops the guard/);
    assert.match(prompt, /ONE ENTRY PER DISTINCT DEFECT/);
    assert.match(prompt, /A place is not a defect/);
    assert.equal(value.dedupe.entries, 3);
    assert.deepEqual(value.dedupe.groups.map((g) => [g.id, g.file, g.sources]), [[1, "a.py", [0, 2]], [2, "b.py", [1]]]);
    assert.ok(value.coverage.notes.includes("3 reported finding(s) grouped into 2 places, verified in 1 call(s)"));
    assert.deepEqual(value.dedupe.groups.map((g) => g.dims), [["correctness", "security"], ["correctness"]], "the steps behind each group, for the report's checked-and-clean list");
    assert.match(prompt, /Set `group` on every entry to the number n of its place, and `claimIds`/);
    assert.deepEqual(value.dedupe.groups.map((g) => Object.keys(g.claimDims).length), [2, 1], "which step raised each claim");
  });

  it("carries a failed finder's marker to the verifier once, in the first chunk", async () => {
    const { calls } = await runEngine({ parts: PARTS }, (label) => {
      if (label === "security 1/2") throw new Error("part one security blew up");
      return finder(label);
    });
    const prompt = calls.find((call) => call.opts.label === "verify").prompt;
    assert.equal((prompt.match(/## security\[part 1\] unavailable/g) || []).length, 1);
  });

  it("splits a large change into verify calls of about 25 entries, by file, and keeps every source", async () => {
    const many = (label) => {
      if (label !== "correctness") return label === "security" || label === "falsifiability" || label === "standards" ? index([]) : undefined;
      return index(Array.from({ length: 60 }, (_, i) => `FINDING ${i + 1} | f${String(i % 12).padStart(2, "0")}.py:${(Math.floor(i / 12) + 1) * 20} | code | minor | defect number ${i}`));
    };
    const { calls, value } = await runEngine({}, many);
    const labels = calls.map((call) => call.opts.label).filter((label) => label.startsWith("verify"));
    assert.deepEqual(labels.sort(), ["verify 1/3", "verify 2/3", "verify 3/3"]);
    assert.equal(value.dedupe.groups.length, 60);
    assert.deepEqual(value.dedupe.groups.flatMap((g) => g.sources).sort((a, b) => a - b), Array.from({ length: 60 }, (_, i) => i));
    assert.equal(value.verify.codeReviewFindings.length, 3, "the verify outputs are concatenated in chunk order");
    for (const call of calls.filter((c) => c.opts.label.startsWith("verify"))) {
      const files = new Set([...call.prompt.matchAll(/\[g\d+\] (f\d\d\.py)/g)].map((m) => m[1]));
      assert.ok(files.size <= 9, "a chunk reads few files");
    }
  });

  it("falls back to the finders' texts, unmerged, when one finder gave no readable index", async () => {
    const { calls, value } = await runEngine({ parts: PARTS }, (label) => (label === "security 2/2" ? "security prose with no index" : finder(label)));
    const verifies = calls.filter((call) => call.opts.label.startsWith("verify")).map((call) => call.opts.label).sort();
    assert.deepEqual(verifies, ["verify", "verify 1/2", "verify 2/2"]);
    assert.ok(!("dedupe" in value));
    assert.ok(value.coverage.notes.includes("a finder gave no readable findings index: the findings were verified without deduplication"));
  });

  it("keeps the Standards and Spec prefix on a merged entry, and a no-spec run's message in the first chunk", async () => {
    const { calls } = await runEngine({}, (label) =>
      label === "standards" ? index(["FINDING 1 | a.py:1 | code | nit | naming rule broken"]) : label === "falsifiability" || label === "correctness" || label === "security" ? index([]) : undefined
    );
    const prompt = calls.find((call) => call.opts.label === "verify").prompt;
    assert.match(prompt, /\[g1\] a\.py:1 \| about code \| highest proposed nit \| \[c\d+ nit\] Standards: naming rule broken/);
    assert.match(prompt, /The spec step did not run: no spec sources were provided/);
  });
});
