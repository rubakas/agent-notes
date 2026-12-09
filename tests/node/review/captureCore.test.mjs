// The review capture core inside the skill (ported from agent-flows spec 047 FR-14).
// scripts/lib/ holds the capture core and its one dependency as plain .mjs, copied
// byte-for-byte from agent-flows at d746331. This file pins their constraints: nothing to
// import but node:* and their own siblings, and no API newer than the Node the plugin
// promised. The generator that made them, and the tests that compared them with it, are not
// part of this folder.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const OUT_DIR = join(root, "scripts", "lib");

// Each module names the Node builtins it may import; anything else is refused.
const MODULES = [
  { out: "credentialPatterns.mjs", builtins: [] },
  { out: "reviewCapture.mjs", builtins: ["node:child_process"] },
];

// Node 18 lacks these (Node 20 adds the array copies and `with`, `isWellFormed`, the regex
// `v` flag and `URL.canParse`; 21 and 22 add the rest). A textual gate: the core
// is plain ES2022 and these are the library and syntax additions it could reach for.
const NEWER_THAN_NODE_18 = new RegExp(
  [
    String.raw`\.(?:toSorted|toReversed|toSpliced|with|findLastIndex|union|intersection|difference|isWellFormed)\(`,
    String.raw`\b(?:Object|Map)\.groupBy\b`,
    String.raw`\bPromise\.withResolvers\b`,
    String.raw`\bArray\.fromAsync\b`,
    String.raw`\bAbortSignal\.any\b`,
    String.raw`\bURL\.canParse\b`,
    // a regular expression literal, or a RegExp call, carrying the `v` flag
    String.raw`(?:^|[=(,:;!&|?{}\[]\s*)\/(?:[^/\\\n]|\\.)+\/[dgimsuy]*v[dgimsuy]*(?![\w$])`,
    String.raw`RegExp\([^)]*,\s*["'\x60][a-z]*v[a-z]*["'\x60]\s*\)`,
  ].join("|"),
  "mu"
);

const committed = (name) => readFileSync(join(OUT_DIR, name), "utf8");

describe("the skill's copy of the capture core", () => {
  it("still kills a timed-out git with SIGKILL and pins GIT_OPTIONAL_LOCKS=0 in its git environment", () => {
    const core = committed("reviewCapture.mjs");
    // One for git, one for gh.
    assert.equal(core.match(/killSignal: "SIGKILL"/gu)?.length, 2);
    assert.match(core, /GIT_OPTIONAL_LOCKS: "0"/u);
  });

  it("holds no file other than the modules it names", () => {
    assert.deepEqual(readdirSync(OUT_DIR).sort(), MODULES.map((module) => module.out).sort());
  });

  for (const { out, builtins } of MODULES) {
    it(`${out} imports only the node: builtins it names and its sibling modules`, () => {
      const siblings = new Set(MODULES.map((module) => `./${module.out}`));
      const specifiers = [...committed(out).matchAll(/(?:from|import)\s*["']([^"']+)["']/gu)].map(
        (match) => match[1]
      );
      for (const specifier of specifiers) {
        assert.ok(
          builtins.includes(specifier) || siblings.has(specifier),
          `${out} imports ${specifier}, which the plugin cannot resolve`
        );
      }
    });

    it(`${out} parses as an ES module`, () => {
      const result = spawnSync(process.execPath, ["--check", join(OUT_DIR, out)], {
        encoding: "utf8",
      });
      assert.equal(result.status, 0, result.stderr);
    });

    it(`${out} uses no API the plugin's Node (18) lacks`, () => {
      assert.doesNotMatch(committed(out), NEWER_THAN_NODE_18, out);
    });
  }

  it("loads on its own and exports what the capture script needs", async () => {
    const core = await import(pathToFileURL(join(OUT_DIR, "reviewCapture.mjs")).href);
    for (const name of [
      "captureGit",
      "git",
      "GitTimeoutError",
      "rejectBaseline",
      "resolveCommit",
      "resolveSpecRefs",
      "renderMaterial",
      "digestBodies",
      "CAPTURE_DENY_PATTERNS",
    ]) {
      assert.ok(name in core, `${name} is not exported`);
    }
  });
});

describe("the capture script", () => {
  const script = readFileSync(join(root, "scripts", "capture.mjs"), "utf8");

  it("takes its git, its deny list and its rendering from the generated core", () => {
    assert.match(script, /from "\.\/lib\/reviewCapture\.mjs"/u);
    // Each of these is an argv, a pattern or a spawn the core owns. A copy of any of
    // them here is a second implementation that nothing keeps level with the first.
    for (const own of [
      /\bspawnSync\b/u,
      /--no-ext-diff/u,
      /--name-status/u,
      /\bRE_REVISION\b/u,
      /log\.showSignature/u,
      /"\*\*\/\.env"/u,
      /\bescapeControl\b/u,
      /refused — only an https/u,
    ]) {
      assert.doesNotMatch(script, own, `capture.mjs still carries its own ${String(own)}`);
    }
  });
});

describe("the Node 18 denylist", () => {
  const cases = [
    ["Array.prototype.with", "const a = list.with(0, 1);"],
    ["toSorted", "const a = list.toSorted();"],
    ["AbortSignal.any", "const s = AbortSignal.any([a, b]);"],
    ["URL.canParse", "const ok = URL.canParse(value);"],
    ["a regex literal with the v flag", "const re = /[\\p{L}--[a-z]]/v;"],
    ["a RegExp call with the v flag", 'const re = new RegExp("[a-z]", "v");'],
    ["Object.groupBy", "const g = Object.groupBy(items, key);"],
  ];
  for (const [name, code] of cases) {
    it(`flags ${name}`, () => {
      assert.match(code, NEWER_THAN_NODE_18);
    });
  }

  it("leaves what the core really uses alone", () => {
    for (const code of [
      "const re = /^[0-9a-f]{40}$/u;",
      "const re = /[\\x00-\\x08]/gu;",
      "const parts = text.split('/'); const url = 'https://github.com/o/r';",
      "const s = new Set(list); const t = [...s].sort();",
      "return text.replace(RE, (c) => c);",
    ]) {
      assert.doesNotMatch(code, NEWER_THAN_NODE_18, code);
    }
  });
});
