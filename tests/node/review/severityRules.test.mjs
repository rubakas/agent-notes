// The severity rules the verifier settles by, and the proposals the review steps make, use one scale.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const PROMPTS = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "references", "prompts");
const prompt = (name) => readFileSync(join(PROMPTS, `${name}.md`), "utf8");

describe("the verifier's severity floor", () => {
  const verify = prompt("verify");

  it("makes a reachable defect with a concrete wrong outcome at least major", () => {
    assert.match(verify, /reachable through a path that exists in the change or the repository today/);
    assert.match(verify, /concrete wrong outcome \(wrong data written or returned, data lost, a check bypassed, a crash\) is at least `major`/);
  });

  it("allows a lower severity only by quoting the guard, and names what is not a guard", () => {
    assert.match(verify, /only by quoting the guard that prevents the outcome: the `file:line` and the quoted line/);
    for (const phrase of ["Unlikely", "an edge case", "the user controls it", "another finding already carries the weight"]) {
      assert.ok(verify.includes(`"${phrase}"`) || verify.includes(phrase), phrase);
    }
    assert.match(verify, /are not guards/);
  });

  it("keeps the severity of both entries of one defect, and leaves de-duplication to the writeup", () => {
    assert.match(verify, /both keep that defect's severity/);
    assert.match(verify, /the writeup step's job and never a reason to lower one of them/);
  });

  it("gives a missing or hollow test the severity of the defect it would have caught", () => {
    assert.match(verify, /missing or hollow test takes the severity of the defect it would have caught when that defect is present in the change, and is `minor` otherwise/);
  });

  it("makes the rationale name the rule whenever the severity moves", () => {
    assert.match(verify, /Whenever the settled severity differs from the proposed one, `severityRationale` names which rule applied/);
    for (const rule of ["floor", "guard", "test", "evidence"]) assert.ok(verify.includes(`\`${rule}\``), rule);
  });
});

describe("the same rule in the proposing steps", () => {
  for (const name of ["correctness", "security"]) {
    it(`${name} proposes on the same scale`, () => {
      const text = prompt(name);
      assert.match(text, /\*\*Severity rule\*\*/);
      assert.match(text, /at least major/);
      assert.match(text, /quote the guard that prevents the outcome, with `file:line`/);
      assert.match(text, /missing or hollow test takes the severity of the/);
    });
  }
});
