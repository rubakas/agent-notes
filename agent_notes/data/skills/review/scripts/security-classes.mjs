// The vulnerability classes of the security step, the signals that make each one apply, and the
// block that tells the step which ones to go deep on. Pure and deterministic, no model. The engine
// inlines this file (engine/build.mjs); it cannot import.
//
//   node:  import { SECURITY_CLASSES, classStates, renderSecurityBlock, classProblems } from "./security-classes.mjs"
//
// The checklists live in the security-audit skill (agent_notes/data/skills/security-audit/); a class
// names the file and section of its checklist, and the prompt carries only a one-line brief of it.

/** The files of the security-audit skill a step may open; a read of one is not a read outside the repository. */
export const SECURITY_SKILL_FILE = /\/security-audit\/[A-Z][A-Z-]*\.md$/;

export const SECURITY_CLASSES = [
  { id: "sql-injection", signals: ["database"], ref: "ATTACK-CLASSES.md, Injection", brief: "a value a caller controls reaching a query; a stored value used in a query later" },
  { id: "command-injection", signals: ["shell_exec"], ref: "ATTACK-CLASSES.md, Injection", brief: "a value reaching a process, a shell string or an argument list; option injection; environment interpolation" },
  { id: "template-deserialisation", signals: ["deserialisation"], ref: "ATTACK-CLASSES.md, Injection", brief: "a value reaching a deserialiser, a template, eval or a dynamic dispatch" },
  { id: "path-and-file", signals: ["filesystem_write"], ref: "ATTACK-CLASSES.md, Resource and file handling", brief: "path traversal, symlinks, a gap between check and use, temp files, archive extraction, the permissions of what is written" },
  { id: "ssrf-outbound", signals: ["outbound_http"], ref: "ATTACK-CLASSES.md, Resource and file handling", brief: "a caller-controlled URL or host fetched by the process, redirects, internal addresses, certificate checks switched off" },
  { id: "web-protocol", signals: ["network_listener"], ref: "WEB-PROTOCOL-AND-AUTH.md", brief: "CSRF, CORS, cookies and sessions, request framing, TLS, size and rate limits, headers" },
  { id: "client-side", signals: ["browser_ui"], ref: "CLIENT-SIDE.md", brief: "XSS and DOM injection, unescaped HTML, message trust between windows, tokens kept in the page" },
  { id: "access-control", signals: ["auth_session", "network_listener"], ref: "ATTACK-CLASSES.md, Access control", brief: "a second path to the same state change with a weaker check; a field that overrides the permission system" },
  { id: "secrets-and-crypto", signals: ["secrets_handling"], ref: "ATTACK-CLASSES.md, Cryptography and secrets", brief: "a secret in a log, a file, a URL or an error; weak randomness; a failure that falls back to no crypto. Never quote a secret" },
  { id: "llm-context", signals: ["llm_prompt_surface"], ref: "AI-AND-LLM.md", brief: "text from a lower-trust source reaching a model context or durable memory; model output trusted by code. Prompt injection alone is not a finding" },
  { id: "hooks-and-plugins", signals: ["hooks_or_plugins"], ref: "SUPPLY-CHAIN-AND-RELEASE.md", brief: "code another tool runs: widened permissions, an exit status or output the host trusts, settings that are written, input a hook runs" },
];

/**
 * The state of each class from a surface: `applies` (a signal is touched by the change), `unknown` (a signal
 * could not be decided for the change), `repo` (the repository has the signal, the change does not touch it)
 * or `none`. `evidence` is the path of the first signal that decides it.
 */
export function classStates(surface) {
  return SECURITY_CLASSES.map((cls) => {
    const found = cls.signals.map((signal) => ({ signal, ...(surface.signals[signal] ?? { state: "unknown", touched_by_change: "unknown", evidence: null }) }));
    const pick = (test) => found.find(test);
    const touched = pick((s) => s.touched_by_change === true);
    const unknown = pick((s) => s.touched_by_change === "unknown" || (s.state === "unknown" && s.touched_by_change !== false));
    const repo = pick((s) => s.state === "yes");
    const [state, by] = touched ? ["applies", touched] : unknown ? ["unknown", unknown] : repo ? ["repo", repo] : ["none", undefined];
    return { id: cls.id, state, signal: by?.signal ?? null, evidence: by?.evidence ?? null };
  });
}

/** The block appended to the security prompt; empty when there is no surface. */
export function renderSecurityBlock(surface, skillDir) {
  if (!surface || typeof surface !== "object" || !surface.signals) return "";
  const states = classStates(surface);
  const byId = new Map(SECURITY_CLASSES.map((cls) => [cls.id, cls]));
  const live = states.filter((s) => s.state !== "none");
  const none = states.filter((s) => s.state === "none").map((s) => s.id);
  const tag = (s) => (s.touched_by_change === true ? "change" : s.touched_by_change === "unknown" ? "change unknown" : s.state === "yes" ? "repo" : "unknown");
  const present = Object.entries(surface.signals).filter(([, s]) => s.state !== "no").map(([name, s]) => `${name} (${tag(s)})`);
  return [
    "",
    "<security-profile>",
    `Profile, computed by a script from the files and this change: ${(surface.languages ?? []).join(", ") || "no language found"}${(surface.frameworks ?? []).length > 0 ? `; ${surface.frameworks.join(", ")}` : ""}. Signals: ${present.join(", ") || "none"}.`,
    "Classes (`applies`: the change touches the signal; `unknown`: undecided; `repo`: only the rest of the repository has it):",
    ...live.map((s) => `- ${s.id} [${s.state}${s.signal ? `: ${s.signal}${s.evidence ? `, ${s.evidence}` : ""}` : ""}] ${byId.get(s.id).brief}. Checklist: ${byId.get(s.id).ref}.`),
    none.length > 0 ? `- No signal, skip: ${none.join(", ")}.` : "- Every class has a signal.",
    "Open your answer with one line per class above: `CLASS <id>: applies (<signal>: <path>)` or `CLASS <id>: skipped (<reason>)`, then `CLASSES SKIPPED (no signal): <ids>`. Go deep only on the classes that apply: trace each value to the sink named, and say what bounds it. Never skip an `applies` or `unknown` class (for `unknown`, say so and check it); a `repo` class may be skipped with the reason when no value of this change reaches it. Suggest no network or deployment check where there is no `network_listener` and no `outbound_http`.",
    `Checklists are files of the security-audit skill${skillDir ? ` (\`${skillDir}\`)` : ""}: open one only when a trace needs more than the brief, find its section with Grep and read just that.`,
    "</security-profile>",
  ].join("\n");
}

const CLASS_LINE = /^[ \t]*[-*]?[ \t]*CLASS[ \t]+([a-z][a-z-]*)[ \t]*:[ \t]*(applies|skipped)\b(.*)$/gim;
const SKIPPED_LINE = /^[ \t]*[-*]?[ \t]*CLASSES SKIPPED[^:\n]*:[ \t]*(.*)$/gim;

/** The `CLASS` lines of a security answer: {id, verdict, rest}, and the ids named on the CLASSES SKIPPED line. */
export function parseClassLines(text) {
  const lines = [...text.matchAll(CLASS_LINE)].map((m) => ({ id: m[1], verdict: m[2].toLowerCase(), rest: m[3].trim() }));
  const skipped = [...text.matchAll(SKIPPED_LINE)].flatMap((m) => m[1].split(/[ ,;]+/).map((id) => id.replace(/[`.]/g, "")).filter(Boolean));
  return { lines, skipped };
}

/**
 * What is wrong with a security answer's class lines, as sentences; empty when it is sound. A class the
 * block listed must have a line; a class whose signal is true for the change, or unknown, must not be skipped.
 */
export function classProblems(text, surface) {
  const { lines } = parseClassLines(text);
  const live = classStates(surface).filter((s) => s.state !== "none");
  if (live.length === 0) return [];
  if (lines.length === 0) return ["no class lines at the start of the answer"];
  const problems = [];
  const said = new Map();
  for (const line of lines) said.set(line.id, line);
  for (const { id, state } of live) {
    const line = said.get(id);
    if (!line) {
      problems.push(`class ${id} has no line`);
    } else if (line.verdict === "skipped" && (state === "applies" || state === "unknown")) {
      problems.push(`class ${id} skipped though its signal is ${state === "applies" ? "true for the change" : "unknown"}`);
    }
  }
  return problems;
}
