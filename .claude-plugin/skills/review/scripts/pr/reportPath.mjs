// A review never overwrites or moves an existing report. `freeReportPath` returns the target when it is free,
// otherwise the same name with -2, -3, ... before the extension. The report's sidecar (`<name>.ids.json`) counts
// as part of the report: a name whose sidecar exists is taken too. Node built-ins only.

import { existsSync } from "node:fs";

const sidecarOf = (file) => `${file.replace(/\.md$/, "")}.ids.json`;
const taken = (file) => existsSync(file) || existsSync(sidecarOf(file));

/** @param {string} target a path ending in .md */
export function freeReportPath(target) {
  if (!taken(target)) return target;
  const stem = target.replace(/\.md$/, "");
  for (let n = 2; ; n += 1) {
    const candidate = `${stem}-${n}.md`;
    if (!taken(candidate)) return candidate;
  }
}
