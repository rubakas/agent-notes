// The words the user reads, in one place. The verifier and the findings schema say `blocking`; everything the user
// sees (the verdict line, the report, the engine's log lines, the skill's answer) says `critical`. build.mjs inlines
// this file into engine/review.js (the engine cannot import), so it takes no import and its names must not clash
// with the engine's.

/** The verifier's severity word to the one shown. The only place the two meet. */
export const SEVERITY_OF = { blocking: "critical", critical: "critical", major: "major", minor: "minor", nit: "nit" };

/** Most to least severe, in the words shown. */
export const SEVERITY_ORDER = ["critical", "major", "minor", "nit"];

/** The four verdicts (spec 016, Requirement 16c), the only words a verdict line starts with. */
export const VERDICT_WORDS = ["MERGE", "FIX THEN MERGE", "DO NOT MERGE", "READINESS NOT ESTABLISHED"];

/** The severity as shown; an unknown word is a minor finding, never a blocking one. */
export const severityShown = (word) => SEVERITY_OF[word] ?? "minor";
