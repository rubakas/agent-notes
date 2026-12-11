// Every schema under references/schemas/ must be strict-clean for Ajv in strict mode, which the Workflow runs the engine's
// schemas through: a keyword that applies to one JSON type (pattern, required, properties, ...) needs that type stated, and
// a type is a single word, not a list. The repository has no Ajv (and no package.json to add it to), so the rules are
// checked here on the structure: the warnings the engine printed (missing type for pattern, required, union types) cannot return.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const DIR = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "agent_notes", "data", "skills", "review", "references", "schemas");
const NEEDS_TYPE = ["pattern", "minLength", "maxLength", "required", "properties", "additionalProperties", "items", "minItems", "maxItems", "minimum", "maximum"];
// if/then/else/not/allOf/anyOf/oneOf apply to the same instance as their parent, so they inherit its type; a property or an
// item is a new instance and states its own.
const SAME_INSTANCE = ["if", "then", "else", "not"];
const LISTS = ["allOf", "anyOf", "oneOf"];

/** The strict-mode problems of a schema, one string each, with the path they are at. */
export function strictProblems(node, path = "", inherited = undefined) {
  if (node === null || typeof node !== "object" || Array.isArray(node)) return [];
  const problems = [];
  if (Array.isArray(node.type)) problems.push(`${path || "(root)"}: type is a list ${JSON.stringify(node.type)}; use one type, or anyOf of single-typed schemas`);
  const own = node.type ?? inherited;
  for (const keyword of NEEDS_TYPE) {
    if (keyword in node && own === undefined) problems.push(`${path || "(root)"}: ${keyword} has no type`);
  }
  for (const [name, sub] of Object.entries(node.properties ?? {})) problems.push(...strictProblems(sub, `${path}/properties/${name}`, undefined));
  if (node.items !== undefined) problems.push(...strictProblems(node.items, `${path}/items`, undefined));
  for (const keyword of SAME_INSTANCE) if (node[keyword] !== undefined) problems.push(...strictProblems(node[keyword], `${path}/${keyword}`, own));
  for (const keyword of LISTS) (node[keyword] ?? []).forEach((sub, i) => problems.push(...strictProblems(sub, `${path}/${keyword}/${String(i)}`, own)));
  return problems;
}

const files = readdirSync(DIR).filter((name) => name.endsWith(".json")).sort();

describe("the schemas the engine hands the Workflow are strict-clean", () => {
  it("there are schemas to check", () => {
    assert.ok(files.length >= 5, files.join());
  });

  for (const file of files) {
    it(`${file}: every typed keyword has a type, and no type is a list`, () => {
      assert.deepEqual(strictProblems(JSON.parse(readFileSync(join(DIR, file), "utf8"))), []);
    });
  }

  it("the check itself sees the three kinds of problem it exists for", () => {
    const bad = {
      type: "object",
      properties: {
        line: { type: ["string", "number"] },
        probes: { required: ["guard"], properties: { guard: { pattern: "\\S" } } },
      },
      allOf: [{ if: { required: ["x"] }, then: { properties: { y: { pattern: "\\S" } } } }],
    };
    assert.deepEqual(strictProblems(bad), [
      '/properties/line: type is a list ["string","number"]; use one type, or anyOf of single-typed schemas',
      "/properties/probes: required has no type",
      "/properties/probes: properties has no type",
      "/properties/probes/properties/guard: pattern has no type",
      "/allOf/0/then/properties/y: pattern has no type",
    ]);
  });

  it("a line is still a number or a string, and nothing else", async () => {
    const { validate } = await import("../../../agent_notes/data/skills/review/scripts/check.mjs");
    const schema = JSON.parse(readFileSync(join(DIR, "findings.json"), "utf8"));
    const line = schema.properties.codeReviewFindings.items.properties.line;
    assert.deepEqual(validate(line, 18), []);
    assert.deepEqual(validate(line, "19-22"), []);
    assert.match(validate(line, true)[0], /must be string or number/);
    assert.match(validate(line, null)[0], /must be string or number/);
  });
});
