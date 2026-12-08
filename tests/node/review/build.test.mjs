// The committed workflow must be what the build makes from the sources.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const build = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "engine", "build.mjs");

describe("engine/build.mjs", () => {
  it("--check exits 0 when engine/review.js is up to date", () => {
    const result = spawnSync(process.execPath, [build, "--check"], { encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr);
  });
});
