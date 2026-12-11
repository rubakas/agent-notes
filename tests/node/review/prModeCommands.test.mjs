// pr-mode.md gives the exact command line of every step. Each `node ...` command in it is pulled out of the Markdown and
// checked against the real scripts: the subcommand exists, the positional arguments are as many as the script takes, every
// flag is one the script's own usage lists, and the repository root is named.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const SCRIPTS = join(SKILL, "scripts");
const read = (file) => readFileSync(join(SKILL, file), "utf8");

/** The shell words of a command line: single and double quotes group, `[...]` optional groups and `...` are dropped. */
function words(line) {
  const out = [];
  const re = /'([^']*)'|"([^"]*)"|(\S+)/g;
  for (const m of line.matchAll(re)) out.push(m[1] ?? m[2] ?? m[3]);
  return out.filter((word) => word !== "..." && word !== "[...]");
}

/** Every `node ...` command of a document: inline code spans and fenced blocks. */
function commands(doc) {
  const found = [];
  for (const m of doc.matchAll(/```[^\n]*\n([\s\S]*?)```/g)) for (const line of m[1].split("\n")) if (/^\s*node /.test(line)) found.push(line.trim());
  for (const m of doc.matchAll(/`(node [^`\n]+)`/g)) found.push(m[1]);
  return found;
}

const usageOf = (script, args = ["--help"]) => {
  const r = spawnSync(process.execPath, [join(SCRIPTS, script), ...args], { encoding: "utf8" });
  return `${r.stdout}${r.stderr}`;
};

// The subcommands of state.mjs and how many arguments each takes, from its own usage block.
const STATE_USAGE = usageOf("pr/state.mjs");
const STATE_ARITY = Object.fromEntries(
  [...STATE_USAGE.matchAll(/^ {2}([a-z][a-z-]*)((?: <[a-z]+>)*) {2,}/gm)].map((m) => [m[1], [...m[2].matchAll(/<[a-z]+>/g)].length])
);

const doc = read("references/pr-mode.md");
const found = commands(doc);

test("the document has commands to check, and state.mjs's usage was read", () => {
  assert.ok(found.length >= 10, `${found.length} commands`);
  assert.deepEqual(Object.keys(STATE_ARITY).sort(), ["begin", "done", "fail", "index", "init-config", "scan", "select", "suite-pending"]);
});

for (const line of found) {
  test(`parses against the real CLI: ${line.slice(0, 90)}`, () => {
    const [node, script, ...all] = words(line);
    assert.equal(node, "node");
    // Optional groups ([--flag 'value']) come last in the document and are checked as flags, not as arguments.
    const optionalAt = all.findIndex((word) => word.startsWith("["));
    const rest = optionalAt === -1 ? all : all.slice(0, optionalAt);
    const optionalFlags = (optionalAt === -1 ? [] : all.slice(optionalAt)).map((word) => word.replace(/^\[/, "")).filter((word) => word.startsWith("--"));
    const placeholder = /^<[^>]+>$|^\[/;
    const flags = [...rest.filter((word) => word.startsWith("--")), ...optionalFlags];
    // The positional words: those that are not a flag or the value right after one.
    const positional = rest.filter((word, i) => !word.startsWith("--") && !(i > 0 && rest[i - 1].startsWith("--")));
    const name = script.replace(/^<state>$/, "<state>").split("/").at(-1);

    if (script === "<state>" || name === "state.mjs") {
      const [sub, ...args] = positional;
      assert.ok(sub in STATE_ARITY, `${sub} is not a state.mjs subcommand`);
      assert.equal(args.length, STATE_ARITY[sub], `${sub} takes ${STATE_ARITY[sub]} arguments, the document gives ${args.length}: ${line}`);
      for (const flag of flags) assert.ok(["--repo-root", "--config", "--run-dir"].includes(flag), `${flag} is not a state.mjs option`);
      assert.ok(flags.includes("--repo-root"), `names no --repo-root: ${line}`);
      return;
    }
    const usage = {
      "prepare.mjs": usageOf("pr/prepare.mjs"),
      "batch.mjs": usageOf("pr/batch.mjs"),
      "finish.mjs": usageOf("finish.mjs", []),
      "report.mjs": usageOf("report.mjs", []),
      "capture.mjs": read("references/capture.md"),
    }[name];
    assert.ok(usage !== undefined, `no usage known for ${name}`);
    for (const flag of flags) assert.ok(usage.includes(flag), `${flag} is not an option of ${name}: ${line}`);
    if (name === "prepare.mjs") {
      assert.ok(flags.includes("--repo-root") && positional.length === 1, `prepare takes <n> and --repo-root: ${line}`);
      assert.ok(placeholder.test(positional[0]) || /^\d+$/.test(positional[0]));
    }
    if (name === "batch.mjs") {
      assert.ok(["plan", "summary"].includes(positional[0]), line);
      assert.ok(flags.includes("--repo-root"), `names no --repo-root: ${line}`);
      if (positional[0] === "summary") assert.ok(flags.includes("--since"), line);
    }
    if (name === "finish.mjs") {
      assert.equal(positional.length, 1, `finish takes the run directory: ${line}`);
      assert.ok(flags.includes("--result") || flags.includes("--stage"), line);
    }
  });
}

// Text from a PR or from the user (a title, a verdict, a reason, a description) never goes on a command line: a quote in
// it would end the argument. Every such input is a file the lead writes, or something a script wrote.
test("no documented command takes free text in quotes: every free-text input is a file", () => {
  const FREE = /<[^>]*\b(title|verdict|reason|why|description|body|text|subject|comment|message)\b[^>]*>/i;
  const docs = ["SKILL.md", "references/pr-mode.md", "references/engine.md", "references/capture.md", "references/output.md", "references/loop-mode.md"];
  const offenders = [];
  for (const name of docs) {
    for (const line of commands(read(name))) {
      for (const m of line.matchAll(/'([^']*)'|"([^"]*)"/g)) {
        if (FREE.test(m[1] ?? m[2])) offenders.push(`${name}: ${line.slice(0, 120)}`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("the commands that took a title or a verdict now take a run directory or a code", () => {
  assert.doesNotMatch(read("references/pr-mode.md"), /--subject/);
  assert.doesNotMatch(read("references/engine.md"), /--subject/);
  assert.match(read("references/pr-mode.md"), /done <n> <head> --run-dir '<runDir>' --repo-root '<root>'/);
  assert.match(read("references/pr-mode.md"), /fail <n> <code> --repo-root/);
});

test("the PR-mode steps name the script each one runs, so no step is left to prose", () => {
  for (const script of ["prepare.mjs", "finish.mjs", "batch.mjs", "run-checks.sh"]) {
    assert.ok(doc.includes(script) || script === "run-checks.sh", `${script} is not in pr-mode.md`);
  }
  assert.match(doc, /<runChecks\.\.\.> \[suite\|lint\]/, "step 7 gives the run-checks argv");
});
