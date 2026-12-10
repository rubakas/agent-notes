// The PR scripts say how to use them: a lead never has to read their source to learn a subcommand.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const PR = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "scripts", "pr");
const run = (command, args) => spawnSync(command, args, { encoding: "utf8" });
const STATE = join(PR, "state.mjs");

const SUBCOMMANDS = ["scan", "select", "begin", "done", "fail", "suite-pending", "index"];

describe("state.mjs usage", () => {
  it("--help prints one usage block listing every subcommand with its arguments, and exits 0", () => {
    const result = run(process.execPath, [STATE, "--help"]);
    assert.equal(result.status, 0);
    for (const name of SUBCOMMANDS) assert.match(result.stdout, new RegExp(`^  ${name}\\b`, "m"), name);
    assert.match(result.stdout, /^  begin <n> <head>\s/m);
    assert.match(result.stdout, /^  done <n> <head> <report> <verdict>\s/m);
    assert.match(result.stdout, /--repo-root <dir>/);
    assert.match(result.stdout, /exit codes: 0 ok, 1 bad input, 2 environment/);
  });

  it("no arguments prints the same block on stderr and exits 2", () => {
    const help = run(process.execPath, [STATE, "--help"]);
    const bare = run(process.execPath, [STATE]);
    assert.equal(bare.status, 2);
    assert.equal(bare.stdout, "");
    assert.equal(bare.stderr, help.stdout);
  });

  it("an unknown subcommand names it, prints the block and exits 2", () => {
    for (const word of ["bogus", "constructor", "toString"]) {
      const result = run(process.execPath, [STATE, word]);
      assert.equal(result.status, 2, word);
      assert.ok(result.stderr.startsWith(`unknown subcommand: "${word}"\nusage: state.mjs`), result.stderr);
    }
  });

  it("a subcommand with --help prints the block too, and runs nothing", () => {
    const result = run(process.execPath, [STATE, "begin", "--help"]);
    assert.equal(result.status, 0);
    assert.match(result.stdout, /^usage: state\.mjs/);
  });
});

describe("the other PR scripts", () => {
  it("run-checks.sh and in-worktree.sh print one usage line on --help and exit 0", () => {
    const checks = run("zsh", [join(PR, "run-checks.sh"), "--help"]);
    assert.equal(checks.status, 0);
    assert.match(checks.stdout, /^usage: run-checks\.sh \(--fork\|--same-repo\) <worktree> <logdir> <config\.json> \[setup\|suite\|lint\]/);
    assert.equal(checks.stdout.trimEnd().split("\n").length, 1);
    const inTree = run("zsh", [join(PR, "in-worktree.sh"), "--help"]);
    assert.equal(inTree.status, 0);
    assert.match(inTree.stdout, /^usage: in-worktree\.sh <worktree> <command> \[args\.\.\.\]/);
    assert.equal(inTree.stdout.trimEnd().split("\n").length, 1);
  });

  it("comments-digest.mjs prints its usage on --help, and exits 2 on bad input", () => {
    const help = run(process.execPath, [join(PR, "comments-digest.mjs"), "--help"]);
    assert.equal(help.status, 0);
    assert.match(help.stdout, /^usage: comments-digest\.mjs <issue-comments\.json>/);
    assert.equal(run(process.execPath, [join(PR, "comments-digest.mjs")]).status, 2);
  });
});
