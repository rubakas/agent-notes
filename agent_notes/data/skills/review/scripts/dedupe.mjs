// Merges the findings the finder steps report twice, before the verifier reads them, so each defect
// is verified once. Pure and deterministic, no model: the same entries give the same groups, whatever
// order the parts finished in. The engine inlines this file (engine/build.mjs); it cannot import.
//
//   node:  import { parseIndex, dedupeEntries, chunkGroups, renderGroups } from "./dedupe.mjs"
//
// A finder ends its answer with a findings index, one line per finding:
//   FINDINGS INDEX:
//   FINDING 1 | path/to/file.py:40-52 | code | major | one sentence
//   (`none` after the heading when it raised nothing). `test` marks a finding about a test that cannot
//   fail or is missing; every other finding is `code`.

/** One verify call carries about this many deduplicated entries, chunked by file. */
export const VERIFY_CHUNK_ENTRIES = 25;
/** Two entries on the same file whose line ranges come within this many lines are the same defect. */
export const DEDUPE_LINE_GAP = 3;

const INDEX_HEADER = /^[ \t#*_]*FINDINGS INDEX:?[ \t*_]*(.*)$/im;
const INDEX_LINE = /^[ \t]*[-*]?[ \t]*FINDING[ \t]+(\d+)[ \t]*\|([^|]*)\|[ \t]*(code|test)[ \t]*\|([^|]*)\|(.+)$/i;
const SEVERITIES = ["blocking", "major", "minor", "nit"];
const severityRank = (severity) => {
  const at = SEVERITIES.indexOf(severity);
  return at === -1 ? SEVERITIES.length : at;
};

/** `path:12`, `path:12-14` or `path` (no line): the file and the range, with `root` and `./` stripped. */
function parseLocation(text, root) {
  let value = text.trim().replace(/`/g, "");
  if (root && value.startsWith(`${root}/`)) value = value.slice(root.length + 1);
  value = value.replace(/^\.\//, "");
  const at = /^(.*?):(\d+)(?:[ \t]*[-–][ \t]*(\d+))?$/.exec(value);
  if (!at) return { file: value, start: undefined, end: undefined };
  const start = Number(at[2]);
  const end = at[3] === undefined ? start : Number(at[3]);
  return { file: at[1], start: Math.min(start, end), end: Math.max(start, end) };
}

/**
 * The findings index at the end of a finder's answer.
 * @returns {{ok: boolean, entries: object[], body: string}} `ok` is false when the heading is missing or
 *   nothing follows it (neither a finding line nor `none`); `body` is the answer without the index.
 */
export function parseIndex(text, root) {
  const heading = [...text.matchAll(new RegExp(INDEX_HEADER.source, "gim"))].pop();
  if (!heading) return { ok: false, entries: [], body: text };
  const body = text.slice(0, heading.index).replace(/\s+$/, "");
  const entries = [];
  let none = /^none\b/i.test(heading[1].trim());
  for (const line of text.slice(heading.index + heading[0].length).split("\n")) {
    const found = INDEX_LINE.exec(line);
    if (found) {
      const severity = found[4].trim().toLowerCase();
      entries.push({
        n: Number(found[1]),
        ...parseLocation(found[2], root),
        kind: found[3].toLowerCase(),
        severity: SEVERITIES.includes(severity) ? severity : "minor",
        claim: found[5].trim(),
      });
    } else if (/^[ \t]*none\b/i.test(line)) none = true;
  }
  return { ok: entries.length > 0 || none, entries, body };
}

const normal = (claim) => claim.toLowerCase().replace(/\s+/g, " ").trim();
const CLAIM_CLIP = 240;
const clip = (claim, length) => (claim.length > length ? `${claim.slice(0, length - 1)}…` : claim);

/**
 * Groups entries that are about the same place: same file, same kind (a finding about a test is never grouped
 * with a finding about code), line ranges overlapping or within `gap` lines. An entry with no line number is
 * a group of its own. A group is a batching device for verification, never one defect: one function can hold
 * several defects with different causes and fixes, so the verifier is shown every claim (`claimLines`, each with
 * its ids and its own proposed severity) and settles each one. A group carries the longest claim as `claim`, the
 * other wordings as `alsoReported`, the highest proposed severity, and `sources`: the `id` of every entry it holds.
 * @param {{id: number, origin?: string, file: string, start?: number, end?: number, kind: string, severity?: string, claim: string}[]} entries
 * @returns {{id: number, file: string, start?: number, end?: number, kind: string, severity: string, claim: string, origin?: string, alsoReported: string[], sources: number[]}[]}
 */
export function dedupeEntries(entries, gap = DEDUPE_LINE_GAP) {
  const buckets = new Map();
  for (const entry of entries) {
    const key = `${entry.file}\u0000${entry.kind}`;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(entry);
  }
  const clusters = [];
  for (const bucket of buckets.values()) {
    const located = bucket.filter((entry) => entry.start !== undefined).sort((a, b) => a.start - b.start || a.id - b.id);
    let open;
    for (const entry of located) {
      if (open && entry.start <= open.end + gap) {
        open.members.push(entry);
        open.end = Math.max(open.end, entry.end);
      } else {
        open = { start: entry.start, end: entry.end, members: [entry] };
        clusters.push(open);
      }
    }
    for (const entry of bucket.filter((e) => e.start === undefined)) clusters.push({ start: undefined, end: undefined, members: [entry] });
  }
  const groups = clusters.map((cluster) => {
    const members = [...cluster.members].sort((a, b) => b.claim.length - a.claim.length || a.id - b.id);
    const [primary] = members;
    // The same words from two steps are one claim with two ids; any other wording stays its own line.
    const claimLines = [{ ids: [primary.id], severity: primary.severity ?? "minor", text: primary.claim }];
    const lineOf = new Map([[normal(primary.claim), claimLines[0]]]);
    for (const member of members.slice(1)) {
      const known = lineOf.get(normal(member.claim));
      if (known) {
        known.ids.push(member.id);
        continue;
      }
      const line = { ids: [member.id], severity: member.severity ?? "minor", text: clip(member.claim, CLAIM_CLIP) };
      lineOf.set(normal(member.claim), line);
      claimLines.push(line);
    }
    for (const line of claimLines) line.ids.sort((a, b) => a - b);
    const alsoReported = claimLines.slice(1).map((line) => line.text);
    return {
      file: primary.file,
      start: cluster.start,
      end: cluster.end,
      kind: primary.kind,
      severity: members.map((m) => m.severity ?? "minor").sort((a, b) => severityRank(a) - severityRank(b))[0],
      claim: primary.claim,
      origin: primary.origin,
      dim: primary.dim,
      alsoReported,
      claimLines,
      sources: members.map((m) => m.id).sort((a, b) => a - b),
    };
  });
  groups.sort((a, b) => (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) || (a.start ?? 0) - (b.start ?? 0) || a.sources[0] - b.sources[0]);
  return groups.map((group, i) => ({ id: i + 1, ...group }));
}

/**
 * Chunks the groups for the verifier: about `size` entries per chunk, a file's groups kept together (a
 * chunk then reads few files), a file with more than `size` groups split at `size`. Always at least one chunk.
 */
export function chunkGroups(groups, size = VERIFY_CHUNK_ENTRIES) {
  const byFile = new Map();
  for (const group of groups) {
    if (!byFile.has(group.file)) byFile.set(group.file, []);
    byFile.get(group.file).push(group);
  }
  const chunks = [];
  let current = [];
  const flush = () => {
    if (current.length > 0) chunks.push(current);
    current = [];
  };
  for (const bucket of byFile.values()) {
    if (bucket.length > size) {
      flush();
      for (let i = 0; i < bucket.length; i += size) chunks.push(bucket.slice(i, i + size));
    } else {
      if (current.length + bucket.length > size) flush();
      current.push(...bucket);
    }
  }
  flush();
  return chunks.length > 0 ? chunks : [[]];
}

/**
 * The groups as the verifier reads them: one numbered place each, with every claim raised about it tagged `[c<k> <severity>]`
 * (k is the claim's id; a second step's identical words share the tag), so the verifier can account for each one.
 */
export function renderGroups(groups) {
  const tag = ({ ids, severity }) => `[${ids.map((id) => `c${String(id)}`).join(",")} ${severity}]`;
  return groups
    .map((group) => {
      const where = group.start === undefined ? group.file : `${group.file}:${group.start}${group.end !== group.start ? `-${group.end}` : ""}`;
      const [first, ...others] = group.claimLines;
      const head = `[g${group.id}] ${where} | ${group.kind === "test" ? "about a test" : "about code"} | highest proposed ${group.severity} | ${tag(first)} ${first.text}`;
      return [head, ...others.map((line) => `    other claim: ${tag(line)} ${line.text}`)].join("\n");
    })
    .join("\n");
}
