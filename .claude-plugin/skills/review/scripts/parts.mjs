// Splits a large change into parts a reviewer can read with full attention. Pure and
// deterministic: the same files give the same parts, whatever order they arrive in.
//
//   node:  import { classifyFiles, diffFileStats, needsParts, partitionFiles, renderPartMaterial } from "./parts.mjs"

/** A change with more changed source lines than this, or more source files than the next constant, is reviewed in parts. */
export const PARTS_MIN_LINES = 3000;
export const PARTS_MIN_FILES = 60;
/** The size one part is packed to, in changed source lines. A single larger file is a part of its own. */
export const PART_TARGET_LINES = 1500;
/** Never more parts than this: the smallest are merged. */
export const MAX_PARTS = 8;

/**
 * The changed files of a diff and their changed lines, in the diff's order.
 * @param {string} diff the text of a `git diff`
 * @returns {{path: string, lines: number, text: string}[]}
 */
export function diffFileStats(diff) {
  const files = [];
  let current;
  for (const line of diff.split("\n")) {
    const header = /^diff --git "?a\/(.*?)"? "?b\/(.*?)"?$/.exec(line);
    if (header) {
      current = { path: header[2], lines: 0, text: "", hunks: false };
      files.push(current);
    }
    if (!current) continue;
    current.text += `${line}\n`;
    if (line.startsWith("@@")) current.hunks = true;
    else if (current.hunks && (line.startsWith("+") || line.startsWith("-"))) current.lines += 1;
  }
  return files.map(({ path, lines, text }) => ({ path, lines, text: text.replace(/\n+$/, "\n") }));
}

/** Test directories: a path with one of these segments is a test. */
const TEST_DIRS = new Set(["tests", "test", "spec", "__tests__"]);
/**
 * Files that are not code, as one list. `anywhere` is never source; `data` (yaml, json, toml) is
 * source only when it sits in a directory that holds code in the change, and is otherwise config.
 */
export const OTHER_FILES = {
  anywhere: [/\.(?:md|txt|lock)$/i, /(?:^|\/)package-lock\.json$/i],
  data: [/\.(?:ya?ml|json|toml)$/i],
};
/** Directory names that say where a test lives, not what it tests: left out when mirroring directories. */
const GENERIC_DIRS = new Set([...TEST_DIRS, "unit", "functional", "integration", "e2e", "eval", "src", "lib"]);

const baseOf = (path) => path.slice(path.lastIndexOf("/") + 1);
const dirOf = (path) => path.slice(0, Math.max(0, path.lastIndexOf("/")));
const stemOf = (base) => base.replace(/\.[^.]+$/, "");
const normal = (name) => name.toLowerCase().replaceAll("-", "_");

const isTest = (path) => {
  const base = baseOf(path);
  return (
    dirOf(path).split("/").some((segment) => TEST_DIRS.has(segment)) ||
    /^test_/.test(base) ||
    /_test\.[^.]+$/.test(base) ||
    /\.(?:test|spec)\.[^.]+$/.test(base)
  );
};
const isData = (path) => OTHER_FILES.data.some((rule) => rule.test(path));

/**
 * Sorts changed files into `source`, `test` and `other` (docs, changelog, lockfiles, data and config).
 * @param {{path: string}[]} files
 * @returns {{source: object[], test: object[], other: object[]}}
 */
export function classifyFiles(files) {
  const fixed = new Map();
  for (const file of files) {
    if (isTest(file.path)) fixed.set(file.path, "test");
    else if (OTHER_FILES.anywhere.some((rule) => rule.test(file.path))) fixed.set(file.path, "other");
  }
  const codeDirs = new Set();
  for (const file of files) if (!fixed.has(file.path) && !isData(file.path)) codeDirs.add(dirOf(file.path));
  const out = { source: [], test: [], other: [] };
  for (const file of files) {
    const kind = fixed.get(file.path) ?? (isData(file.path) && !codeDirs.has(dirOf(file.path)) ? "other" : "source");
    out[kind].push(file);
  }
  return out;
}

/** More than PARTS_MIN_LINES changed source lines or more than PARTS_MIN_FILES changed source files. */
export function needsParts(files) {
  const { source } = classifyFiles(files);
  const lines = source.reduce((sum, file) => sum + file.lines, 0);
  return lines > PARTS_MIN_LINES || source.length > PARTS_MIN_FILES;
}

/** The name a test file claims to test (`test_x.py`, `x_test.go`, `x.test.mjs`), normalised. */
const testedStem = (path) => {
  const base = baseOf(path);
  const name =
    /^test_(.+)\.[^.]+$/.exec(base)?.[1] ??
    /^(.+)\.(?:test|spec)\.[^.]+$/.exec(base)?.[1] ??
    /^(.+)_test\.[^.]+$/.exec(base)?.[1] ??
    stemOf(base);
  return normal(name);
};
const wordsOf = (stem) => stem.split("_").filter(Boolean);
const indexOfRun = (words, run) => {
  for (let i = 0; i + run.length <= words.length; i++) if (run.every((word, k) => words[i + k] === word)) return i;
  return -1;
};
const packageSegments = (path) => new Set(dirOf(path).split("/").filter((segment) => segment && !GENERIC_DIRS.has(segment)));
const shared = (a, b) => [...a].filter((segment) => b.has(segment)).length;
const compare = (a, b) => {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
  return 0;
};

/** The top two directory segments of a path; a file at the root has the empty key. */
const groupKey = (path) => path.split("/").slice(0, -1).slice(0, 2).join("/");

/**
 * The source file a test belongs with, by the best of: the same stem (`test_x` with `x`); else a
 * stem prefix, the longest source stem that is a run of the test stem's `_`-separated words, ties
 * broken by the mirrored directory, then by the earliest word, then by path. Undefined when neither
 * names a source file.
 */
function sourceFor(test, sources) {
  const stem = testedStem(test.path);
  const words = wordsOf(stem);
  const mine = packageSegments(test.path);
  let best;
  for (const source of sources) {
    const sourceStem = normal(stemOf(baseOf(source.path)));
    if (sourceStem.startsWith("__")) continue;
    const run = wordsOf(sourceStem);
    const at = run.length > 0 ? indexOfRun(words, run) : -1;
    const same = sourceStem === stem;
    if (!same && at < 0) continue;
    const rank = [same ? 0 : 1, -run.length, -shared(mine, packageSegments(source.path)), same ? 0 : at, source.path];
    if (!best || compare(rank, best) < 0) best = rank;
  }
  return best?.[4];
}

/**
 * Partitions the changed files into parts of at most PART_TARGET_LINES changed source lines.
 *
 * Only source files are packed: they group by their top two path segments, groups are packed
 * greedily in key order to an even share of the target (the total over the number of parts it needs), a group over the target is split into its files, and a single file over
 * the target is a part of its own. When there are more than MAX_PARTS parts the smallest is merged
 * into its smaller neighbour until there are not. Each test file then joins the part of the source
 * file it names (see sourceFor); a test that names none joins the part with the most files in the
 * same mirrored package (`tests/unit/brain` with `agent_notes/brain`), else the smallest part.
 * Tests do not count toward the target. The other files (docs, config) are `context` of every part
 * and their hunks go into part 1. A change with no source file has no parts.
 *
 * @param {{path: string, lines: number}[]} files
 * @returns {{parts: {n: number, files: string[], lines: number, context: string[]}[], notes: string[]}}
 */
export function partitionFiles(files) {
  const sorted = [...files].sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
  const { source, test, other } = classifyFiles(sorted);
  if (source.length === 0) return { parts: [], notes: [] };

  const groups = new Map();
  for (const file of source) {
    const key = groupKey(file.path);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(file);
  }

  // Packed to the target, but spread evenly: 2,980 lines are two parts of about 1,500, not 1,500 and 1,480 in
  // two and a short tail in a third. The units (a directory group, or its files when the group is too big
  // for one part) are placed largest first into the part where they leave the least room (best fit), so
  // related files stay together and the number of parts is the least the sizes allow.
  const total = source.reduce((sum, file) => sum + file.lines, 0);
  const capacity = Math.min(PART_TARGET_LINES, Math.ceil(total / Math.max(1, Math.ceil(total / PART_TARGET_LINES))));
  const notes = [];
  const units = [];
  const parts = [];
  for (const key of [...groups.keys()].sort()) {
    const list = groups.get(key);
    const lines = list.reduce((sum, file) => sum + file.lines, 0);
    if (lines <= capacity) {
      units.push({ files: list.map((file) => file.path), lines });
      continue;
    }
    for (const file of list) {
      if (file.lines > PART_TARGET_LINES) parts.push({ files: [file.path], lines: file.lines });
      else units.push({ files: [file.path], lines: file.lines });
    }
  }
  const open = [];
  for (const unit of units.sort((a, b) => b.lines - a.lines || (a.files[0] < b.files[0] ? -1 : 1))) {
    let best;
    for (const part of open) {
      if (part.lines + unit.lines <= capacity && (!best || capacity - part.lines - unit.lines < capacity - best.lines - unit.lines)) best = part;
    }
    // No room left at the even share: with the least number of parts already open, the unit goes to the
    // smallest part it still fits in under the target, rather than into a part of its own.
    if (!best && open.length >= Math.ceil(total / PART_TARGET_LINES)) {
      for (const part of open) if (part.lines + unit.lines <= PART_TARGET_LINES && (!best || part.lines < best.lines)) best = part;
    }
    if (!best) {
      best = { files: [], lines: 0 };
      open.push(best);
    }
    best.files.push(...unit.files);
    best.lines += unit.lines;
  }
  parts.push(...open);
  parts.sort((a, b) => (a.files.slice().sort()[0] < b.files.slice().sort()[0] ? -1 : 1));

  while (parts.length > MAX_PARTS) {
    let at = 0;
    parts.forEach((part, i) => {
      if (part.lines < parts[at].lines) at = i;
    });
    const before = at > 0 ? parts[at - 1] : undefined;
    const after = at < parts.length - 1 ? parts[at + 1] : undefined;
    const into = before && (!after || before.lines <= after.lines) ? at - 1 : at + 1;
    const [low, high] = into < at ? [into, at] : [at, into];
    notes.push(`merged two parts to stay within ${String(MAX_PARTS)} parts (${String(parts[low].lines)} and ${String(parts[high].lines)} changed lines)`);
    parts.splice(low, 2, { files: [...parts[low].files, ...parts[high].files], lines: parts[low].lines + parts[high].lines });
  }

  const partOf = new Map();
  parts.forEach((part, i) => part.files.forEach((path) => partOf.set(path, i)));
  const held = parts.map((part) => part.lines);
  const tests = parts.map(() => []);
  for (const file of test) {
    const named = sourceFor(file, source);
    let at;
    if (named !== undefined) {
      at = partOf.get(named);
    } else {
      const mine = packageSegments(file.path);
      const score = parts.map((part) => part.files.filter((path) => shared(mine, packageSegments(path)) > 0).length);
      const most = Math.max(...score);
      at = most > 0 ? score.indexOf(most) : held.indexOf(Math.min(...held));
    }
    tests[at].push(file.path);
    held[at] += file.lines;
  }

  const context = other.map((file) => file.path);
  const numbered = parts.map((part, i) => ({
    n: i + 1,
    files: [...part.files, ...tests[i], ...(i === 0 ? context : [])].sort(),
    lines: part.lines,
    context,
  }));
  for (const part of numbered) {
    if (part.lines > PART_TARGET_LINES) {
      const why = part.files.filter((path) => partOf.has(path)).length === 1 ? "one file" : "parts merged under the cap";
      notes.push(`part ${String(part.n)} has ${String(part.lines)} changed lines, above the target of ${String(PART_TARGET_LINES)} (${why})`);
    }
  }
  return { parts: numbered, notes };
}

/** The first line of every material file: the step agents start elsewhere, so the root is stated. */
export const repositoryNote = (root) => `Repository under review: ${root}. All paths below are relative to it.`;

/** The text of one part's material file: its files and their diff hunks only. */
export function renderPartMaterial(part, total, stats, runDir, root) {
  const byPath = new Map(stats.map((file) => [file.path, file]));
  const inPart = new Set(part.files);
  const everything = part.files.reduce((sum, path) => sum + (byPath.get(path)?.lines ?? 0), 0);
  const context = (part.context ?? []).filter((path) => !inPart.has(path));
  const lines = [
    ...(root === undefined ? [] : [repositoryNote(root), ""]),
    `# Review material, part ${String(part.n)} of ${String(total)}`,
    "",
    `This file holds the diff hunks of this part only: ${String(part.lines)} changed source lines, ${String(everything)} changed lines in ${String(part.files.length)} file(s) with the tests that go with that source. The full material of the whole change is ${runDir}/material.md; the other parts are material.part-<n>.md beside this file.`,
    "",
    "## files in this part",
    "",
    ...part.files.map((path) => `- ${path} (${String(byPath.get(path)?.lines ?? 0)} changed lines)`),
    ...(context.length > 0
      ? ["", "## other changed files (context; their hunks are in part 1)", "", ...context.map((path) => `- ${path}`)]
      : []),
    "",
    "## diff (this part)",
    "",
    ...part.files.map((path) => byPath.get(path)?.text ?? "").filter(Boolean),
  ];
  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}
