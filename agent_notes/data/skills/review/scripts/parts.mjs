// Splits a large change into parts a reviewer can read with full attention. Pure and
// deterministic: the same files give the same parts, whatever order they arrive in.
//
//   node:  import { diffFileStats, needsParts, partitionFiles, renderPartMaterial } from "./parts.mjs"

/** A change with more changed lines than this, or more files than the next constant, is reviewed in parts. */
export const PARTS_MIN_LINES = 1200;
export const PARTS_MIN_FILES = 20;
/** The size one part is packed to, in changed lines. A single larger file is a part of its own. */
export const PART_TARGET_LINES = 600;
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

/** More than PARTS_MIN_LINES changed lines or more than PARTS_MIN_FILES changed files. */
export function needsParts(files) {
  const lines = files.reduce((sum, file) => sum + file.lines, 0);
  return lines > PARTS_MIN_LINES || files.length > PARTS_MIN_FILES;
}

const TEST_NAME = [
  (base) => /^test_(.+)\.[^.]+$/.exec(base)?.[1],
  (base) => /^(.+)\.(?:test|spec)\.[^.]+$/.exec(base)?.[1],
];
const baseOf = (path) => path.slice(path.lastIndexOf("/") + 1);
const stemOf = (base) => base.replace(/\.[^.]+$/, "");

/** The name a test file claims to test, or undefined for a file that is not a test. */
const testedName = (path) => {
  for (const rule of TEST_NAME) {
    const name = rule(baseOf(path));
    if (name) return name;
  }
  return undefined;
};

/** The top two directory segments of a path; a file at the root has the empty key. */
const groupKey = (path) => path.split("/").slice(0, -1).slice(0, 2).join("/");

/**
 * Partitions the changed files into parts of at most PART_TARGET_LINES changed lines.
 *
 * Files group by their top two path segments. A test file moves to the group of the source file it
 * names (`test_x.py` with `x.py`, `x.test.mjs` with `x.mjs`) when that file is in the change.
 * Groups are packed greedily, in key order; a group over the target is split into its files and
 * source-and-test pairs, and a single unit over the target is a part of its own. When there are
 * more than MAX_PARTS parts the smallest is merged into its smaller neighbour until there are not.
 *
 * @param {{path: string, lines: number}[]} files
 * @returns {{parts: {n: number, files: string[], lines: number}[], notes: string[]}}
 */
export function partitionFiles(files) {
  const sorted = [...files].sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
  const sources = new Map();
  for (const file of sorted) {
    if (testedName(file.path) !== undefined) continue;
    const stem = stemOf(baseOf(file.path));
    if (!sources.has(stem)) sources.set(stem, file.path);
  }
  const keyOf = new Map();
  const unitOf = new Map();
  for (const file of sorted) {
    const name = testedName(file.path);
    const source = name === undefined ? undefined : sources.get(name);
    keyOf.set(file.path, groupKey(source ?? file.path));
    unitOf.set(file.path, source ?? file.path);
  }

  // Units: a source with its tests, or a file alone. Groups: the units that share a key.
  const units = new Map();
  for (const file of sorted) {
    const id = unitOf.get(file.path);
    if (!units.has(id)) units.set(id, { key: keyOf.get(id), files: [], lines: 0 });
    const unit = units.get(id);
    unit.files.push(file.path);
    unit.lines += file.lines;
  }
  const groups = new Map();
  for (const unit of [...units.values()].sort((a, b) => (a.files[0] < b.files[0] ? -1 : 1))) {
    if (!groups.has(unit.key)) groups.set(unit.key, []);
    groups.get(unit.key).push(unit);
  }

  const notes = [];
  const parts = [];
  let open;
  const close = () => {
    if (open) parts.push(open);
    open = undefined;
  };
  const add = (list) => {
    const lines = list.reduce((sum, unit) => sum + unit.lines, 0);
    if (open && open.lines + lines > PART_TARGET_LINES) close();
    open ??= { files: [], lines: 0 };
    for (const unit of list) open.files.push(...unit.files);
    open.lines += lines;
  };
  for (const key of [...groups.keys()].sort()) {
    const list = groups.get(key);
    const lines = list.reduce((sum, unit) => sum + unit.lines, 0);
    if (lines <= PART_TARGET_LINES) {
      add(list);
      continue;
    }
    for (const unit of list) {
      if (unit.lines > PART_TARGET_LINES) {
        close();
        parts.push({ files: [...unit.files], lines: unit.lines });
      } else {
        add([unit]);
      }
    }
  }
  close();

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

  const numbered = parts.map((part, i) => ({ n: i + 1, files: [...part.files].sort(), lines: part.lines }));
  for (const part of numbered) {
    if (part.lines > PART_TARGET_LINES) {
      const why = part.files.length === 1 ? "one file" : "parts merged under the cap";
      notes.push(`part ${String(part.n)} has ${String(part.lines)} changed lines, above the target of ${String(PART_TARGET_LINES)} (${why})`);
    }
  }
  return { parts: numbered, notes };
}

/** The text of one part's material file: its files and their diff hunks only. */
export function renderPartMaterial(part, total, stats, runDir) {
  const byPath = new Map(stats.map((file) => [file.path, file]));
  const lines = [
    `# Review material, part ${String(part.n)} of ${String(total)}`,
    "",
    `This file holds the diff hunks of this part only, ${String(part.lines)} changed lines in ${String(part.files.length)} file(s). The full material of the whole change is ${runDir}/material.md; the other parts are material.part-<n>.md beside this file.`,
    "",
    "## files in this part",
    "",
    ...part.files.map((path) => `- ${path} (${String(byPath.get(path)?.lines ?? 0)} changed lines)`),
    "",
    "## diff (this part)",
    "",
    ...part.files.map((path) => byPath.get(path)?.text ?? "").filter(Boolean),
  ];
  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}
