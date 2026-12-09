// The prove step's two decisions, as pure functions: which verified findings are worth a run, and what a
// run changes in the finding. build.mjs inlines this file into engine/review.js (the engine cannot import),
// so it takes no import and its top-level names must not clash with the engine's.

/** At most this many findings are run in one review. */
export const MAX_PROVE = 5;

/** Lines of a run's output kept on a finding. */
export const PROOF_LINES = 40;

/**
 * The entries the prove step runs: a real defect (CONFIRMED or PARTIAL) that the change introduced, rated
 * blocking or major, not already run. Blocking first, then major, each in the order the verifier gave them;
 * at most `max`. A pre-existing finding blocks nothing, so a run would change no verdict and is not spent.
 * @returns {{entry: object, index: number}[]}
 */
export function pickToProve(entries, max = MAX_PROVE) {
  const rank = { blocking: 0, major: 1 };
  return (Array.isArray(entries) ? entries : [])
    .map((entry, index) => ({ entry, index }))
    .filter(({ entry }) =>
      entry && typeof entry === "object" &&
      entry.kind === "defect" &&
      (entry.verdict === "CONFIRMED" || entry.verdict === "PARTIAL") &&
      entry.scope !== "pre-existing" &&
      entry.evidence !== "run" &&
      Object.prototype.hasOwnProperty.call(rank, entry.severity)
    )
    .sort((a, b) => rank[a.entry.severity] - rank[b.entry.severity] || a.index - b.index)
    .slice(0, max);
}

/** The first `max` lines of a text, with the cut said. */
export function capLines(text, max = PROOF_LINES) {
  const lines = String(text ?? "").replace(/\s+$/, "").split("\n");
  return lines.length <= max ? lines.join("\n") : lines.slice(0, max).join("\n") + "\n... (" + String(lines.length - max) + " more lines)";
}

const clipped = (text, max) => (text.length > max ? text.slice(0, max - 3) + "..." : text);

/**
 * Applies the answer of one prove agent to its verifier entry, in place, and says what happened:
 *   proved         the evidence becomes `run` and `repro` holds the command and what it printed
 *   not-reproduced the evidence stays, `repro` says the attempt failed and what was tried
 *   could-not-run  nothing changes
 *   invalid        the answer was not usable (a proof with no command or no output): nothing changes
 */
export function applyProof(entry, proof) {
  if (!proof || typeof proof !== "object") return "invalid";
  const command = String(proof.command ?? "").trim();
  const output = String(proof.output ?? "").trim();
  const note = String(proof.note ?? "").replace(/\s+/g, " ").trim();
  if (proof.result === "proved") {
    if (command === "" || output === "") return "invalid";
    entry.evidence = "run";
    entry.repro = clipped("$ " + command + "\n" + capLines(output), 4000);
    return "proved";
  }
  if (proof.result === "not-reproduced") {
    entry.repro = clipped("reproduction attempt failed: " + (note || "the run did not show the outcome") + (command === "" ? "" : " (ran: " + command + ")"), 1000);
    return "not-reproduced";
  }
  return proof.result === "could-not-run" ? "could-not-run" : "invalid";
}
