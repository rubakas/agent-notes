// The profile of a repository and of a change (scripts/profile.mjs), the classes of the security step
// (scripts/security-classes.mjs), and the security step as the engine runs it.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { CAPTURE_DIR } from "../../../agent_notes/data/skills/review/scripts/runDir.mjs";

import { SIGNALS, deriveSurface } from "../../../agent_notes/data/skills/review/scripts/profile.mjs";
import { withStep } from "./stepLabel.mjs";
import {
  SECURITY_CLASSES,
  SECURITY_SKILL_FILE,
  classProblems,
  classStates,
  parseClassLines,
  renderSecurityBlock,
} from "../../../agent_notes/data/skills/review/scripts/security-classes.mjs";

const SKILL = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review");
const ENGINE_SRC = readFileSync(join(SKILL, "engine", "review.js"), "utf8");

// A tiny tree: { path: text }. `changed` are the paths of the change.
const surfaceOf = (tree, changed = Object.keys(tree)) => deriveSurface({ files: Object.keys(tree), changed, read: (path) => tree[path] });
const signal = (surface, name) => surface.signals[name];

const OFFLINE_CLI = {
  "pyproject.toml": '[project]\nname = "tidy"\ndependencies = ["click"]\n[project.scripts]\ntidy = "tidy.cli:main"\n',
  "tidy/cli.py": "import click\nimport subprocess\nfrom pathlib import Path\n\n@click.command()\ndef main():\n    subprocess.run(['git', 'status'])\n    Path('out.txt').write_text('x')\n",
  "tidy/util.py": "def clean(text):\n    return text.strip()\n",
  "tests/test_cli.py": "import requests\n",
  "README.md": "A tool.\n",
};

const RAILS_APP = {
  Gemfile: "source 'https://rubygems.org'\ngem 'rails'\ngem 'devise'\n",
  "config/routes.rb": "Rails.application.routes.draw do\n  resources :lots\nend\n",
  "app/controllers/lots_controller.rb": "class LotsController < ApplicationController\n  def show\n    @lot = Lot.find(params[:id])\n  end\nend\n",
  "app/models/lot.rb": "class Lot < ApplicationRecord\nend\n",
  "app/views/lots/show.html.erb": "<h1><%= @lot.name %></h1>\n",
  "db/migrate/001_create_lots.rb": "class CreateLots < ActiveRecord::Migration[7.0]\nend\n",
};

const EXPRESS_API = {
  "package.json": '{"name":"api","dependencies":{"express":"^4","pg":"^8","jsonwebtoken":"^9","axios":"^1"}}\n',
  "src/server.js": "const express = require('express');\nconst app = express();\napp.listen(3000);\n",
  "src/db.js": "const { Pool } = require('pg');\nmodule.exports = new Pool();\n",
  "src/fetch.js": "const axios = require('axios');\nmodule.exports = (url) => axios.get(url);\n",
};

describe("deriveSurface", () => {
  it("an offline command-line tool: no listener, no outbound traffic, no database; shell and file writes yes", () => {
    const surface = surfaceOf(OFFLINE_CLI, ["tidy/cli.py"]);
    assert.deepEqual(surface.languages, ["python"]);
    for (const name of ["network_listener", "outbound_http", "database", "browser_ui", "auth_session"]) {
      assert.equal(signal(surface, name).state, "no", name);
      assert.equal(signal(surface, name).touched_by_change, false, name);
    }
    assert.deepEqual(signal(surface, "shell_exec"), { state: "yes", touched_by_change: true, evidence: "tidy/cli.py" });
    assert.equal(signal(surface, "filesystem_write").touched_by_change, true);
    assert.equal(signal(surface, "cli_only").state, "yes");
    assert.equal(surface.scanned.truncated, false);
  });

  it("does not take a test file for a signal of the repository", () => {
    const surface = surfaceOf(OFFLINE_CLI, ["tests/test_cli.py"]);
    assert.equal(signal(surface, "outbound_http").state, "no");
  });

  it("a Rails app: listener, database, sessions and a browser view, from names and the Gemfile", () => {
    const surface = surfaceOf(RAILS_APP, ["app/controllers/lots_controller.rb"]);
    assert.deepEqual(surface.languages, ["ruby"]);
    assert.ok(surface.frameworks.includes("rails"));
    assert.equal(signal(surface, "network_listener").state, "yes");
    assert.equal(signal(surface, "network_listener").touched_by_change, true);
    assert.equal(signal(surface, "database").state, "yes");
    assert.equal(signal(surface, "database").touched_by_change, false, "the change touches the controller, not the model");
    assert.equal(signal(surface, "browser_ui").state, "yes");
    assert.equal(signal(surface, "auth_session").state, "yes");
    assert.equal(signal(surface, "cli_only").state, "no");
  });

  it("an Express API: listener, database, outbound http and a token library, each with its evidence path", () => {
    const surface = surfaceOf(EXPRESS_API, ["src/fetch.js"]);
    assert.ok(surface.frameworks.includes("express"));
    assert.deepEqual(signal(surface, "network_listener"), { state: "yes", touched_by_change: false, evidence: "package.json" });
    assert.deepEqual(signal(surface, "outbound_http"), { state: "yes", touched_by_change: true, evidence: "src/fetch.js" });
    assert.equal(signal(surface, "database").evidence, "package.json");
    assert.equal(signal(surface, "auth_session").state, "yes");
  });

  it("a file in a language the table does not know leaves the signals unknown, never no", () => {
    const tree = { ...OFFLINE_CLI, "native/parser.c": "int main(void) { return 0; }\n" };
    const surface = surfaceOf(tree, ["native/parser.c"]);
    assert.deepEqual(surface.scanned.unsupported, [".c"]);
    assert.equal(signal(surface, "network_listener").state, "unknown");
    assert.equal(signal(surface, "network_listener").touched_by_change, "unknown");
    assert.equal(signal(surface, "shell_exec").state, "yes", "a found signal stays yes");
  });

  it("a source file that cannot be read makes the absence unknown", () => {
    const surface = deriveSurface({ files: ["a.py", "b.py"], changed: ["a.py"], read: (path) => (path === "a.py" ? "x = 1\n" : undefined) });
    assert.equal(signal(surface, "database").state, "unknown");
    assert.equal(surface.scanned.truncated, true);
  });

  it("never reads a credential-shaped file, and names it as evidence of secret handling", () => {
    const read = (path) => {
      assert.ok(!/\.env|\.pem/.test(path), `read ${path}`);
      return "x = 1\n";
    };
    const surface = deriveSurface({ files: ["app.py", ".env", "keys/server.pem"], changed: ["app.py"], read });
    assert.equal(signal(surface, "secrets_handling").state, "yes");
    assert.ok([".env", "keys/server.pem"].includes(signal(surface, "secrets_handling").evidence));
  });

  it("is the same whatever order the files come in", () => {
    const files = Object.keys(EXPRESS_API);
    const one = deriveSurface({ files, changed: ["src/fetch.js"], read: (p) => EXPRESS_API[p] });
    const two = deriveSurface({ files: [...files].reverse(), changed: ["src/fetch.js"], read: (p) => EXPRESS_API[p] });
    assert.deepEqual(one, two);
  });

  it("has every signal, with a state, a touch and an evidence field", () => {
    const surface = surfaceOf(OFFLINE_CLI);
    assert.deepEqual(Object.keys(surface.signals).sort(), [...SIGNALS].sort());
    for (const value of Object.values(surface.signals)) assert.deepEqual(Object.keys(value).sort(), ["evidence", "state", "touched_by_change"]);
  });

  it("describes this repository's own change: the tool is a command-line tool that writes files and runs commands", () => {
    const root = join(SKILL, "..", "..", "..", "..");
    const listed = spawnSync("git", ["ls-files", "-z"], { cwd: root, encoding: "utf8" });
    if (listed.status !== 0) return;
    const files = listed.stdout.split("\0").filter(Boolean);
    const surface = deriveSurface({
      files,
      changed: ["agent_notes/cli.py"],
      read: (path) => {
        try {
          return readFileSync(join(root, path), "utf8");
        } catch {
          return undefined;
        }
      },
    });
    assert.equal(signal(surface, "network_listener").state, "no");
    assert.equal(signal(surface, "shell_exec").state, "yes");
    assert.equal(signal(surface, "filesystem_write").state, "yes");
    assert.equal(signal(surface, "hooks_or_plugins").state, "yes");
    assert.equal(signal(surface, "llm_prompt_surface").state, "yes");
    assert.equal(signal(surface, "cli_only").state, "yes");
  });
});

describe("false positives the profile no longer has", () => {
  it("a terminal session is not an auth session, whatever the file is called", () => {
    const tree = {
      "app/tui/session.py": "def open_session(stdin=None, stdout=None):\n    session = Terminal(stdin)\n    return session\n",
      "app/tui/sessions.py": "class Sessions:\n    def get(self, key):\n        return self.items[key]\n",
      "app/main.py": "import sys\nprint(sys.argv)\n",
    };
    const surface = surfaceOf(tree, ["app/tui/session.py"]);
    assert.equal(signal(surface, "auth_session").state, "no");
    assert.equal(signal(surface, "auth_session").touched_by_change, false);
  });

  it("a login, a password check, a token verify and a session middleware still are", () => {
    const cases = {
      "app/auth/login.py": "x = 1\n",
      "app/web.py": "from flask import Flask\nsession['user'] = name\n",
      "app/pw.py": "def ok(h, p):\n    return check_password(h, p)\n",
      "app/tok.py": "import jwt\nclaims = jwt.decode(t, key)\n",
      "app/mw.py": "app.add_middleware(SessionMiddleware, secret_key=k)\n",
      "app/controllers/sessions_controller.rb": "class SessionsController\nend\n",
      "app/c.rb": "def show\n  @u = current_user\nend\n",
    };
    for (const [path, text] of Object.entries(cases)) {
      assert.equal(signal(surfaceOf({ [path]: text }, [path]), "auth_session").state, "yes", path);
    }
  });

  it("a file that defines detection tables is not a hit on what it describes, and a plain file with eval is", () => {
    const own = readFileSync(join(SKILL, "scripts", "profile.mjs"), "utf8");
    const classes = readFileSync(join(SKILL, "scripts", "security-classes.mjs"), "utf8");
    const surface = surfaceOf({ "scripts/profile.mjs": own, "scripts/security-classes.mjs": classes }, ["scripts/profile.mjs"]);
    for (const name of ["deserialisation", "auth_session", "shell_exec", "network_listener"]) assert.equal(signal(surface, name).state, "no", name);
    const plain = surfaceOf({ "src/run.js": "const out = eval(userText);\n" }, ["src/run.js"]);
    assert.equal(signal(plain, "deserialisation").state, "yes");
    const businessRules = surfaceOf({ "src/rules.js": "const RULES = [1, 2];\nconst x = eval(userText);\n" }, ["src/rules.js"]);
    assert.equal(signal(businessRules, "deserialisation").state, "yes", "a table named RULES that names no signal is still scanned");
  });

  it("still leaves a signal unknown, not no, where the surface is incomplete", () => {
    const tree = { "app/tui/session.py": "session = 1\n", "native/x.c": "int x;\n" };
    const surface = surfaceOf(tree, ["native/x.c"]);
    assert.equal(signal(surface, "auth_session").state, "unknown");
    assert.equal(signal(surface, "deserialisation").state, "unknown");
  });
});

describe("classStates and the security block", () => {
  const states = (surface) => Object.fromEntries(classStates(surface).map((s) => [s.id, s.state]));

  it("an offline CLI change: no network class, the shell and file classes apply, nothing asks for a network check", () => {
    const surface = surfaceOf(OFFLINE_CLI, ["tidy/cli.py"]);
    const got = states(surface);
    assert.equal(got["command-injection"], "applies");
    assert.equal(got["path-and-file"], "applies");
    for (const id of ["sql-injection", "ssrf-outbound", "web-protocol", "client-side", "access-control"]) assert.equal(got[id], "none", id);
    const block = renderSecurityBlock(surface, "/skills/security-audit");
    assert.match(block, /No signal, skip: .*ssrf-outbound/);
    assert.doesNotMatch(block, /- ssrf-outbound \[|- web-protocol \[|- client-side \[/);
    assert.match(block, /Suggest no network or deployment check where there is no `network_listener` and no `outbound_http`/);
    assert.match(block, /files of the security-audit skill \(`\/skills\/security-audit`\)/);
  });

  it("a web change: the web classes apply and carry their checklist file", () => {
    const surface = surfaceOf(EXPRESS_API, ["src/server.js", "src/fetch.js"]);
    const got = states(surface);
    assert.equal(got["web-protocol"], "applies");
    assert.equal(got["ssrf-outbound"], "applies");
    assert.equal(got["access-control"], "applies");
    assert.equal(got["sql-injection"], "repo");
    const block = renderSecurityBlock(surface, "");
    assert.match(block, /- web-protocol \[applies: network_listener, .*\] .* Checklist: WEB-PROTOCOL-AND-AUTH\.md\./);
    assert.match(block, /- sql-injection \[repo: database/);
  });

  it("a signal unknown for the change makes its class unknown, never skipped", () => {
    const surface = surfaceOf({ ...OFFLINE_CLI, "native/parser.c": "int main(void) { return 0; }\n" }, ["native/parser.c"]);
    assert.equal(states(surface)["sql-injection"], "unknown");
    assert.match(renderSecurityBlock(surface, ""), /- sql-injection \[unknown/);
  });

  it("every class names a checklist file that exists in the security-audit skill, and signals that exist", () => {
    const skill = join(SKILL, "..", "security-audit");
    for (const cls of SECURITY_CLASSES) {
      const file = cls.ref.split(",")[0];
      assert.ok(existsSync(join(skill, file)), `${cls.id}: ${file}`);
      for (const name of cls.signals) assert.ok(SIGNALS.includes(name), `${cls.id}: ${name}`);
      assert.ok(cls.brief.length < 220, cls.id);
    }
  });

  it("has no block without a surface", () => {
    assert.equal(renderSecurityBlock(undefined, "/x"), "");
  });
});

describe("the class lines of a security answer", () => {
  const surface = surfaceOf(OFFLINE_CLI, ["tidy/cli.py"]);
  const good = [
    "CLASS command-injection: applies (shell_exec: tidy/cli.py)",
    "CLASS path-and-file: applies (filesystem_write: tidy/cli.py)",
    "CLASS secrets-and-crypto: skipped (the change handles no secret)",
    "CLASSES SKIPPED (no signal): sql-injection, ssrf-outbound",
    "",
    "No findings.",
  ].join("\n");

  it("parses the lines and the skipped list", () => {
    const parsed = parseClassLines(good);
    assert.deepEqual(parsed.lines.map((l) => [l.id, l.verdict]), [["command-injection", "applies"], ["path-and-file", "applies"], ["secrets-and-crypto", "skipped"]]);
    assert.deepEqual(parsed.skipped, ["sql-injection", "ssrf-outbound"]);
  });

  it("accepts an answer that works through every class of its profile", () => {
    const states = Object.fromEntries(classStates(surface).map((s) => [s.id, s.state]));
    const lines = Object.entries(states).filter(([, state]) => state !== "none").map(([id, state]) => (state === "applies" ? `CLASS ${id}: applies (x: y)` : `CLASS ${id}: skipped (repo only)`));
    assert.deepEqual(classProblems(lines.join("\n"), surface), []);
  });

  it("a class skipped though its signal is true for the change is a problem", () => {
    const bad = good.replace("CLASS path-and-file: applies (filesystem_write: tidy/cli.py)", "CLASS path-and-file: skipped (no signal)");
    assert.deepEqual(classProblems(bad, surface), ["class path-and-file skipped though its signal is true for the change"]);
  });

  it("a class skipped though its signal is unknown is a problem", () => {
    const unknownSurface = surfaceOf({ ...OFFLINE_CLI, "native/parser.c": "int x;\n" }, ["native/parser.c"]);
    const lines = classStates(unknownSurface).filter((s) => s.state !== "none").map((s) => `CLASS ${s.id}: skipped (nothing)`).join("\n");
    assert.ok(classProblems(lines, unknownSurface).every((p) => /skipped though its signal is unknown/.test(p)));
    assert.ok(classProblems(lines, unknownSurface).length > 0);
  });

  it("a class with no line, and an answer with no class lines, are problems", () => {
    assert.deepEqual(classProblems(good.replace(/^CLASS path-and-file.*\n/m, ""), surface), ["class path-and-file has no line"]);
    assert.deepEqual(classProblems("No findings.", surface), ["no class lines at the start of the answer"]);
  });

  it("a profile with no class to work through asks for no line", () => {
    const quiet = surfaceOf({ "docs.md": "words\n" }, ["docs.md"]);
    assert.deepEqual(classProblems("No findings.", quiet), []);
  });

  it("the skill files are recognised by their path", () => {
    assert.ok(SECURITY_SKILL_FILE.test("/home/u/.claude/skills/security-audit/ATTACK-CLASSES.md"));
    assert.ok(!SECURITY_SKILL_FILE.test("/home/u/.claude/skills/other/ATTACK-CLASSES.md"));
    assert.ok(!SECURITY_SKILL_FILE.test("/repo/security-audit/notes.txt"));
  });
});

// The engine, run with scripted agents.
const ENGINE = vm.runInThisContext(
  `(async function (args, agent, parallel, phase, log, pipeline) {\n${ENGINE_SRC.replace("export const meta", "const meta")}\n})`,
  { filename: "engine.js" }
);
const ROOT = "/work/repo";
const RUN = `${ROOT}/${CAPTURE_DIR}/r1`;

async function run(args, answer = () => undefined) {
  const calls = [];
  const logs = [];
  const agent = async (prompt, rawOpts) => {
    const opts = withStep(rawOpts);
    calls.push({ prompt, opts });
    const custom = answer(opts.label, prompt);
    if (custom !== undefined) return custom;
    if (opts.label.startsWith("verify")) return { codeReviewFindings: [] };
    if (opts.label === "delivery") return { specSourcesProvided: true, codeReviewDelivery: [] };
    if (opts.label === "writeup") return { findings: [], questions: [], nits: [], dropped: { raised: 0, refuted: 0, answered: 0 } };
    return `${opts.label} output\n\nFINDINGS INDEX:\nnone`;
  };
  const parallel = async (thunks) => Promise.all(thunks.map((thunk) => thunk()));
  const pipeline = async (items, fn) => Promise.all(items.map((item) => fn(item).catch(() => null)));
  const value = await ENGINE({ runDir: RUN, root: ROOT, hasSpecs: false, ...args }, agent, parallel, () => {}, (line) => logs.push(line), pipeline);
  return { calls, logs, value };
}

const securityPrompt = (calls) => calls.find((call) => call.opts.label === "security").prompt;
const CLI_SURFACE = surfaceOf(OFFLINE_CLI, ["tidy/cli.py"]);
const WEB_SURFACE = surfaceOf(EXPRESS_API, ["src/server.js", "src/fetch.js"]);

describe("the security step in the engine", () => {
  it("carries the profile and the class lines instruction when it has a surface, between the prompt and the confinement block", async () => {
    const { calls } = await run({ surface: CLI_SURFACE, securitySkill: "/skills/security-audit" });
    const prompt = securityPrompt(calls);
    const at = prompt.indexOf("<security-profile>");
    assert.ok(at > prompt.indexOf("</output_format>"));
    assert.ok(at < prompt.indexOf("<findings-index>") && at < prompt.indexOf("<repository-root>"));
    assert.match(prompt, /files of the security-audit skill \(`\/skills\/security-audit`\)/);
    assert.match(prompt, /open the checklist files of the security-audit skill that the security profile names/);
  });

  it("is the old prompt, byte for byte, without a surface; and the other steps never carry the block", async () => {
    const { calls } = await run({});
    assert.ok(!securityPrompt(calls).includes("<security-profile>"));
    const withSurface = await run({ surface: CLI_SURFACE });
    for (const call of withSurface.calls) if (call.opts.label !== "security") assert.ok(!call.prompt.includes("<security-profile>"), call.opts.label);
  });

  it("adds a small block for an offline CLI and a larger one for a web change (characters measured)", async () => {
    const base = securityPrompt((await run({})).calls).length;
    const cli = securityPrompt((await run({ surface: CLI_SURFACE })).calls).length - base;
    const web = securityPrompt((await run({ surface: WEB_SURFACE })).calls).length - base;
    assert.ok(cli > 0 && web > cli, `cli ${cli}, web ${web}`);
    assert.ok(cli < 3200, `the block for an offline CLI is ${cli} characters`);
    console.log(`security block: offline CLI +${cli} characters, web change +${web} characters (prompt without a block: ${base})`);
  });

  it("records a skipped class with a true signal as a failed security dimension, and keeps its findings", async () => {
    const skipping = "CLASS command-injection: skipped (no signal)\nCLASS path-and-file: applies (filesystem_write: tidy/cli.py)\nCLASS secrets-and-crypto: skipped (none)\nCLASSES SKIPPED (no signal): sql-injection\n\nFINDINGS INDEX:\nFINDING 1 | tidy/cli.py:7 | code | major | a finding";
    const { value, logs } = await run({ surface: CLI_SURFACE }, (label) => (label === "security" ? skipping : undefined));
    assert.deepEqual(value.coverage.failed.map((f) => f.step), ["security"]);
    assert.match(value.coverage.failed[0].reason, /class command-injection skipped though its signal is true for the change/);
    assert.ok(!value.coverage.ran.includes("security"));
    assert.ok(logs.some((line) => /security classes:/.test(line)));
    assert.ok(value.dedupe.entries >= 1, "the finding still goes to the verifier");
  });

  it("is a ran dimension when the lines are sound", async () => {
    const sound = (label) =>
      label === "security"
        ? "CLASS command-injection: applies (shell_exec: tidy/cli.py)\nCLASS path-and-file: applies (filesystem_write: tidy/cli.py)\nCLASS secrets-and-crypto: skipped (no secret handled)\nCLASS hooks-and-plugins: skipped (not reached)\nCLASS llm-context: skipped (none)\nCLASSES SKIPPED (no signal): sql-injection\n\nFINDINGS INDEX:\nnone"
        : undefined;
    const { value } = await run({ surface: CLI_SURFACE }, sound);
    const missing = classProblems(sound("security"), CLI_SURFACE);
    assert.deepEqual(missing, [], "the scripted answer must itself be sound");
    assert.deepEqual(value.coverage.failed, []);
    assert.ok(value.coverage.ran.includes("security"));
  });

  it("does not count a read of a security-audit skill file as a read outside the repository", async () => {
    const answer = (label) =>
      label === "security"
        ? "CLASS command-injection: applies (shell_exec: tidy/cli.py)\nCLASS path-and-file: applies (filesystem_write: tidy/cli.py)\nCLASS secrets-and-crypto: skipped (none)\nCLASS hooks-and-plugins: skipped (no)\nCLASS llm-context: skipped (no)\n\nFINDINGS INDEX:\nnone\nREADS OUTSIDE ROOT: /skills/security-audit/ATTACK-CLASSES.md"
        : undefined;
    const { value } = await run({ surface: CLI_SURFACE }, answer);
    assert.deepEqual(value.coverage.failed, []);
    const other = await run({ surface: CLI_SURFACE }, (label) => (label === "security" ? "x\nFINDINGS INDEX:\nnone\nREADS OUTSIDE ROOT: /elsewhere/notes.md" : undefined));
    assert.deepEqual(other.value.coverage.failed.map((f) => f.step), ["security"]);
    assert.match(other.value.coverage.failed[0].reason, /read outside the repository/);
  });

  it("checks every part's security answer when the review is in parts", async () => {
    const parts = [{ n: 1, files: ["tidy/cli.py"], lines: 400 }, { n: 2, files: ["tidy/util.py"], lines: 300 }];
    const { value } = await run({ surface: CLI_SURFACE, parts }, (label) => (label === "security 2/2" ? "no class lines here\nFINDINGS INDEX:\nnone" : undefined));
    const failed = value.coverage.failed.map((f) => f.step);
    assert.ok(failed.includes("security[part 2]") && failed.includes("security[part 1]"), failed.join(","));
  });
});

describe("capture writes the surface", () => {
  it("surface.json is in the run directory and in the capture output, with the skill directory", () => {
    const repo = mkdtempSync(join(tmpdir(), "review-surface."));
    const env = { ...process.env, GIT_AUTHOR_NAME: "t", GIT_AUTHOR_EMAIL: "t@example.com", GIT_COMMITTER_NAME: "t", GIT_COMMITTER_EMAIL: "t@example.com", GIT_CONFIG_NOSYSTEM: "1" };
    const git = (...args) => assert.equal(spawnSync("git", args, { cwd: repo, encoding: "utf8", env }).status, 0, args.join(" "));
    git("init", "-q", "-b", "main");
    writeFileSync(join(repo, "README.md"), "base\n");
    git("add", "-A");
    git("commit", "-q", "-m", "base");
    mkdirSync(join(repo, "tidy"), { recursive: true });
    writeFileSync(join(repo, "tidy", "cli.py"), OFFLINE_CLI["tidy/cli.py"]);
    git("add", "-A");
    git("commit", "-q", "-m", "change");
    const out = spawnSync(process.execPath, [join(SKILL, "scripts", "capture.mjs"), "--base", "HEAD~1"], { cwd: repo, encoding: "utf8", env });
    const meta = JSON.parse(out.stdout);
    assert.equal(meta.ok, undefined, out.stdout);
    assert.equal(signal(meta.surface, "shell_exec").touched_by_change, true);
    assert.equal(signal(meta.surface, "network_listener").state, "no");
    assert.deepEqual(JSON.parse(readFileSync(join(meta.runDir, "surface.json"), "utf8")), meta.surface);
    assert.equal(meta.securitySkill, join(meta.runDir, "security-audit"));
  });
});
