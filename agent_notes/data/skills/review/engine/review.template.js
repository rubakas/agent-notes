@@HEADER@@
export const meta = {
  name: 'review',
  description:
    'Engine behind the review skill: brief, parallel review dimensions (correctness and security once per part on a large change), independent verification, write-up. Do not start it directly - run /review, which captures the change first and passes {runDir, plan, hasSpecs, parts}.',
  phases: [
    { title: 'Brief', detail: 'what the change is and what it is for', model: 'haiku' },
    { title: 'Review', detail: 'blast radius, falsifiability, delivery, correctness, security, standards, spec' },
    { title: 'Verify', detail: 'an independent check of every claim against the files', model: 'opus' },
    { title: 'Writeup', detail: 'the verified findings merged into the structured data the report is drawn from', model: 'sonnet' },
  ],
}

const PROMPTS = @@PROMPTS@@

// Every step is pinned: an agent() with no model inherits the session's model, which for most
// owners is the most expensive one. The two steps that find behavioural defects (correctness,
// security) get the strongest tier because the baseline showed a single-run recall of 55-70% on a
// real change with them on sonnet. The mechanical steps (radius, standards, writeup) run at medium
// effort; haiku takes no effort setting. The one table, passed through options(), is the only place
// a model or an effort is set: there is no args override.
const STEPS = {
  "brief": { "model": "haiku" },
  "radius": { "model": "sonnet", "effort": "medium" },
  "correctness": { "model": "opus", "effort": "high" },
  "security": { "model": "opus", "effort": "high" },
  "falsifiability": { "model": "sonnet", "effort": "high" },
  "standards": { "model": "sonnet", "effort": "medium" },
  "spec": { "model": "sonnet", "effort": "high" },
  "delivery": { "model": "sonnet", "effort": "high" },
  "verify": { "model": "opus", "effort": "high" },
  "prove": { "model": "sonnet", "effort": "medium" },
  "writeup": { "model": "sonnet", "effort": "medium" }
}

const SCHEMAS = @@SCHEMAS@@

const SMELLS = @@SMELLS@@

// args may arrive as the caller's raw JSON string; accept both.
const ARGS =
  typeof args === 'string'
    ? (() => {
        try {
          return JSON.parse(args)
        } catch (e) {
          return undefined
        }
      })()
    : args

if (!ARGS || !ARGS.runDir) {
  throw new Error('review requires args {runDir, plan?, hasSpecs} - start it through /review')
}
const runDir = String(ARGS.runDir)
// The repository under review (meta.json `root`). Step agents start in the session's working
// directory, which may be another checkout, so every prompt names the root and says to use it.
if (!ARGS.root || !/^(\/|[A-Za-z]:[\\/])/.test(String(ARGS.root))) {
  throw new Error('review requires args.root, the absolute path of the repository under review (the root in meta.json) - start it through /review')
}
const ROOT = String(ARGS.root).replace(/[\\/]+$/, '')
const hasSpecs = ARGS.hasSpecs === true

// A change that comes from a fork is read, never run: Standards and Spec then use the read-only
// review-step agent, which has no Bash. Any other change gets the project's reviewer and analyst.
const NO_COMMANDS = ARGS.noCommands === true
// The profile of the repository and of this change (scripts/profile.mjs, written by capture) and the directory of the
// security-audit skill: the security step goes deep on the classes the profile says apply.
const SURFACE = ARGS.surface && typeof ARGS.surface === 'object' && ARGS.surface.signals ? ARGS.surface : null
const SECURITY_SKILL = ARGS.securitySkill ? String(ARGS.securitySkill) : ''
// The prove step runs a reproduction, so it is the one step with Bash that has an agent of its own (review-prove). It runs
// only when the skill says allowRun (the review is of the session's own repository and the user did not ask for read-only)
// and the change is not from a fork.
const PROVE = ARGS.allowRun === true && !NO_COMMANDS
const AGENTS = Object.assign({ prove: 'review-prove' }, NO_COMMANDS ? {} : { standards: 'reviewer', spec: 'analyst' })

const STANDARDS_SOURCES =
  Array.isArray(ARGS.standards) && ARGS.standards.length > 0
    ? ARGS.standards.map((file) => '- ' + String(file)).join('\n')
    : '(no standards files were found in this repository; apply the baseline smells only)'
const COMMAND_RULE = NO_COMMANDS
  ? 'Run no command at all: no linter, no tests, nothing from the checkout under review. Read files only, because this change comes from a fork and its code must not run on this machine.'
  : 'This change comes from this repository, so you may run the repository\u0027s own linter on the changed files when it is configured, as long as the command writes no file and contacts no host. Run nothing else.'

// A large change arrives split into parts (capture.mjs writes material.part-<n>.md for each):
// correctness and security then run once per part. Anything malformed is ignored, so a bad
// `parts` argument means a whole-change review, never a half one.
const PARTS = (Array.isArray(ARGS.parts) ? ARGS.parts : [])
  .filter((part) => part && Number.isInteger(part.n) && part.n > 0 && Array.isArray(part.files))
  .sort((a, b) => a.n - b.n)
const PART_NOTES = Array.isArray(ARGS.partNotes) ? ARGS.partNotes.map(String) : []
const PART_FILES = [].concat(...PARTS.map((part) => part.files.map(String)))

// A short name for this run, set by the skill (#<pr number>, else the branch, else the short head sha), so that the agents
// of several reviews running at once can be told apart. meta.name has to be a literal, so the name goes into the agent labels
// and the log lines. It is cut to [A-Za-z0-9._/#-] and 40 characters, and left out when absent.
const TARGET = ARGS.target === undefined || ARGS.target === null ? '' : String(ARGS.target).replace(/[^A-Za-z0-9._\/#-]/g, '-').slice(0, 40)
const say = (line) => log(TARGET ? TARGET + ': ' + line : line)
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's')

// Every agent label reads "<target> \u00b7 <step> \u00b7 <k>/<n>": k is the call's ordinal in the run and n the number of calls
// planned. The brief, the radius, the dimensions and the writeup are known once the capture is; the verify chunks and the
// proofs are not, so the plan starts with one verify call and no proof and is corrected by verifyCalls and proveCalls as soon as
// their counts are known. The label is computed when a call is made, so a later call shows the corrected n.
const FIXED_CALLS = 4 + (hasSpecs ? 2 : 0) + 2 * Math.max(PARTS.length, 1) + 1
const DIMENSIONS = hasSpecs ? 7 : 5
let verifyCalls = PARTS.length > 0 ? PARTS.length + 1 : 1
let proveCalls = 0
let callsMade = 0
function progressLabel(step) {
  callsMade += 1
  const planned = Math.max(callsMade, FIXED_CALLS + verifyCalls + proveCalls)
  return (TARGET ? TARGET + ' \u00b7 ' : '') + step + ' \u00b7 ' + callsMade + '/' + planned
}

// The confinement block, appended to every step prompt by render(): one fragment, so it cannot
// drift between steps. The last sentence says how the step reports its reads: a step with an output
// schema has a field for it, a text step ends with a line the engine reads.
const SCHEMA_STEPS = ['delivery', 'verify', 'writeup']
const READS_LINE = 'READS OUTSIDE ROOT:'
function confinement(name) {
  const skill = name === 'security' && SURFACE ? ' You may also open the checklist files of the security-audit skill that the security profile names: they are not a read outside the repository and are not reported.' : ''
  const base =
    '\n\n<repository-root>\nThe repository under review is at \x60' + ROOT + '\x60. Every path you pass to Read, Grep or Glob MUST be absolute and under \x60' + ROOT +
    '\x60 or under the run directory \x60' + runDir + '\x60; a relative path is forbidden. The paths in the material files are relative to the root: prefix them with \x60' + ROOT +
    '/\x60. Your session\u0027s working directory is a DIFFERENT checkout that may hold other code under the same file names, and reading it would make you review the wrong code without any sign of it, so never read it. When a tool result is too long, the harness may save it to a file outside the root and name that file: opening that file is allowed and is not reported.'
  if (name === 'prove') return base + ' The one other place you may read and write is the temporary directory the step tells you to make, and nothing inside the root is ever written.\n</repository-root>'
  const report = SCHEMA_STEPS.indexOf(name) >= 0
    ? ' Fill \x60readsOutsideRoot\x60 with every path you opened outside the root, and leave it an empty array when there is none.'
    : ' End your answer with one last line, \x60' + READS_LINE + ' none\x60, or \x60' + READS_LINE + '\x60 followed by every path you opened outside the root, separated by commas.'
  const verifier = name === 'verify'
    ? ' An entry whose \x60file\x60 is not under the root, or whose \x60quote\x60 you can find only in a file outside the root, is \x60DECLINED\x60 with \x60citationAccurate\x60 false and a \x60severityRationale\x60 that begins \x60outside-root:\x60.'
    : ''
  return base + skill + report + verifier + '\n</repository-root>'
}

// What a step says it read outside the root: the `readsOutsideRoot` field of an object, or the last
// READS OUTSIDE ROOT line of a text answer. A step that says nothing is taken to have read nothing.
// A file the harness saved a long tool result to (.../tool-results/toolu_<id>.txt) is not a read of
// another checkout: it is ignored by its path, whatever the step says about it (a trailing note in
// parentheses is not part of the path).
const isHarnessFile = (item) => /\/tool-results\/toolu_[^/]*$/.test(item.replace(/\s*\(.*$/, '').trim())
const isSkillFile = (item) => SECURITY_SKILL_FILE.test(item.replace(/\s*\(.*$/, '').trim())
// Splits a reported list at the commas outside parentheses.
function splitReported(value) {
  const items = []
  let depth = 0
  let current = ''
  for (const ch of value) {
    if (ch === '(') depth += 1
    if (ch === ')' && depth > 0) depth -= 1
    if (ch === ',' && depth === 0) {
      items.push(current)
      current = ''
    } else current += ch
  }
  items.push(current)
  return items.map((item) => item.trim()).filter((item) => item !== '')
}
function outsideReads(out) {
  if (out && typeof out === 'object' && !Array.isArray(out)) {
    return Array.isArray(out.readsOutsideRoot) ? out.readsOutsideRoot.map(String).filter((item) => item.trim() !== '' && !isHarnessFile(item) && !isSkillFile(item)) : []
  }
  if (typeof out !== 'string') return []
  const lines = out.split('\n').filter((line) => line.trim().indexOf(READS_LINE) === 0)
  if (lines.length === 0) return []
  const value = lines[lines.length - 1].trim().slice(READS_LINE.length).trim().replace(/\x60/g, '')
  if (value === '' || /^(none|n\/a|-|\(none\))\.?$/i.test(value)) return []
  return splitReported(value).filter((item) => !isHarnessFile(item) && !isSkillFile(item))
}
const withoutReadsLine = (out) =>
  typeof out === 'string' ? out.split('\n').filter((line) => line.trim().indexOf(READS_LINE) !== 0).join('\n').replace(/\s+$/, '') : out
const outsideReason = (paths) => 'read outside the repository under review: ' + paths.join(', ')

// scripts/vocabulary.mjs, inlined by build.mjs: the severity words the user reads (the verifier's blocking is shown as critical).
@@VOCABULARY@@

// scripts/dedupe.mjs, inlined by build.mjs: merges the findings the finders report twice.
@@DEDUPE@@

// scripts/security-classes.mjs, inlined by build.mjs: the classes of the security step and what each one needs.
@@SECURITY_CLASSES@@

// scripts/prove.mjs, inlined by build.mjs: which verified findings are run, and what a run changes in them.
@@PROVE@@

// scripts/reportRules.mjs, inlined by build.mjs: the rules the report data keeps and the fields code derives for it.
// check.mjs imports the same file, so the engine and the check cannot disagree.
@@REPORT_RULES@@

// The findings index every finder ends its answer with, so a script (not a model) can merge the
// findings reported twice before the verifier reads them. One fragment, appended by render().
const FINDER_STEPS = ['correctness', 'security', 'falsifiability', 'standards', 'spec']
function findingsIndex(name) {
  if (FINDER_STEPS.indexOf(name) < 0) return ''
  return (
    '\n\n<findings-index>\nAfter the rest of your answer, add a section whose first line is exactly \x60FINDINGS INDEX:\x60 and then one line per finding you raised, numbered from 1: ' +
    '\x60FINDING <n> | <file>:<line, or first-last> | <code or test> | <blocking, major, minor or nit> | <the finding in one sentence>\x60. ' +
    'Use \x60test\x60 only for a finding about a test that cannot fail or is missing, and \x60code\x60 for every other finding. When you raised no finding, write \x60none\x60 on the line after the heading. ' +
    'The index repeats your findings so that a script can merge the ones reported twice; it does not replace them.\n</findings-index>'
  )
}

const NO_SPECS = '{"specSourcesProvided":false,"codeReviewDelivery":[]}'
const NO_SPEC_FINDINGS =
  'The spec step did not run: no spec sources were provided. This is not a pass, and it carries no finding to adjudicate.'

// The af prompts stay byte for byte as they were ported; the two added dimensions reach the
// verifier through this section, appended when the prompt is rendered.
const VERIFY_EXTRA =
  '\n\n<input>\nTwo further dimensions arrive beside the ones above, and each is adjudicated exactly like any other: one entry per finding, every field the schema requires. A finding that begins `Standards:` is a standards finding; one that begins `Spec:` is a spec finding; keep that prefix at the start of its `claim`. A section headed `## standards unavailable` or `## spec unavailable` is an unavailable dimension, recorded as the instructions above say.\n\n`severity` also takes `nit`: a style or naming finding that never blocks, with the same rationale rule as any other level. For an entry whose `kind` is `business-decision` or `external-confirmation`, fill `decision`: `context` (at most two sentences), `options` (two or three concrete options, each one short line), `default` (the letter of the option you would take, A, B or C) with `defaultReason` (one line), and `blocks` (`merge`, finding ids, or `nothing`). Never invent options the material does not support: when you cannot name two real options, leave `options` empty. For every other entry leave `decision` out. `title` is optional: a short title of the problem, at most eight words, that does not repeat `claim`. `evidence` is required on every entry and says how far you got. `traced`: you can quote the whole path from the entry point to the wrong outcome with file:line at each hop: where the input arrives (`probes.reachability`), the guard you checked (`probes.guard`: the line that would stop it, or the named search that found none) and the sink that goes wrong (`file`, `line`, `quote`); `probes.callers` filled too, and no probe marked `unverified`. `run`: you executed a command that shows it; give the command and what it printed in `repro`. `needs-validation`: anything less, such as a hop you could not quote, a probe you had to mark `unverified`, or a fact outside the source (configuration, a live service, data). Never lower the severity for it: keep the severity the defect would have if it holds, set `evidence` to `needs-validation` and `howToValidate` to the exact command or experiment that would settle it. A finding that needs validation blocks nothing and is listed apart, so it is not a way out of a verdict you can reach: when the path reads through, it is `traced`. For a DECLINED entry, `traced` means you read the guard that closes it.\n\nStandards:\n{{standards}}\n\nSpec:\n{{spec}}\n</input>'
// Appended to the verify prompt only when the findings arrive deduplicated.
const VERIFY_GROUPS =
  '\n\n<input>\nThe findings of this call arrive grouped by place: each numbered entry \x60[g<n>]\x60 is ONE PLACE in the code (a file and lines, about code or about a test) with every claim the steps raised about it, each tagged \x60[c<k> <severity>]\x60 with its own proposed severity. A place is not a defect: one function can hold several defects with different causes, failure scenarios and fixes, and the grouping only saves reading the same lines twice. Settle every claim, and write ONE ENTRY PER DISTINCT DEFECT. Two claims are the same defect only if they share the cause and the fix; a different failure scenario with a different fix is a different defect even on the same line, and gets its own entry. Set \x60group\x60 on every entry to the number n of its place, and \x60claimIds\x60 to the numbers k of every claim the entry settles, the duplicates it absorbs included; a DECLINED entry lists the claims it declines, with the reason. Every claim of a place appears in exactly one entry\'s \x60claimIds\x60; none vanishes. Give each entry the severity it earns on its own merits, not the place\'s highest: a defect that only crashes on bad input is not critical because its neighbour is. The sentence of a claim is only the claim: read the repository yourself to settle it, as for any finding.\n</input>'
// The pointers below are substituted for EVERY occurrence of their placeholder, prose
// mentions included, so each reads as a noun phrase.
// What each step is told to read of the material. A pointer holds no parenthesis inside its brackets.
// The sections a step does not need are named, so that it does not page through them: the spec sources
// reach the steps that judge a spec through their own pointer, and a diff is searched, not read, by the
// steps that only look things up in it.
const materialPointer = (instruction) =>
  'the review material in the file \x60' + runDir + '/material.md\x60 (the baseline, diff, commits, changed files, ' +
  'paths withheld by credential policy, history probes and spec sources of the change under review; ' + instruction + ')'
const PAGE = 'page through a section with Read offset/limit until it ends'
// correctness, security, standards, spec and radius: the whole change except the spec sources.
const MATERIAL_CODE = materialPointer(
  'read every section except \x60## spec sources\x60, which is not your input: ' + PAGE + ', and open the full artefact file a section heading names only where its text is capped and you need what it left out'
)
// falsifiability: the changed files, then the hunks of the tests and of the code under test.
const MATERIAL_TESTS = materialPointer(
  'read \x60## changed files\x60 and \x60## baseline\x60 in full, then only the hunks of \x60## diff\x60 that belong to a changed test file or to the code a test of the change exercises: find a file with Grep for its \x60diff --git\x60 line and Read from there. Skip \x60## spec sources\x60 and \x60## commits\x60. ' +
  'Open the full artefact file a heading names only where its section is capped and you need what it left out'
)
// brief: the intent of the change, not a review of it.
const MATERIAL_BRIEF = materialPointer(
  'read \x60## baseline\x60, \x60## commits\x60, \x60## changed files\x60 and \x60## spec sources\x60 in full. Of \x60## diff\x60 list the files with Grep for \x60diff --git\x60 and read only the hunks you need to say what a changed file is for. Skip \x60## history probes\x60'
)
// delivery: the spec sources in full, the change by lookup.
const MATERIAL_DELIVERY = materialPointer(
  'read \x60## spec sources\x60 in full, then \x60## baseline\x60, \x60## commits\x60 and \x60## changed files\x60. Look in \x60## diff\x60 only for what a requirement points at: Grep it for the file or identifier and Read those hunks, never the whole diff. ' +
  'Open the full spec file only where its section ends in a cut marker'
)
// verify: the evidence the Scope probe is settled from, and the hunks of the findings it carries.
const MATERIAL_VERIFY = materialPointer(
  'read \x60## baseline\x60, \x60## commits\x60, \x60## changed files\x60 and \x60## history probes\x60 for the Scope probe. Look in \x60## diff\x60 only for the files of the findings you carry: Grep it for each file and Read those hunks. Read \x60## spec sources\x60 only when a finding begins \x60Spec:\x60 or you adjudicate a delivery entry. ' +
  'Open each cited file only at the cited range and what its code calls, never the whole file'
)
const PLAN = ARGS.plan ? String(ARGS.plan) : ''
const SPEC_SOURCES = hasSpecs
  ? 'the "## spec sources" sections of \x60' + runDir + '/material.md\x60 (read all of them), and, only for a source whose section ends in a cut marker, its full spec file in \x60' +
    runDir + '/specs/\x60'
  : '(no spec sources were provided)'

// Byte-identical port of unavailableStepMarker in src/bindings/mastra/buildSteps.ts: what a
// failed step leaves for the steps after it, and what the verify prompt knows how to record.
function unavailableStepMarker(stepId, reason) {
  return (
    '## ' + stepId + ' unavailable\n' +
    'The "' + stepId + '" step failed, so this dimension was NOT examined.\n' +
    'Reason: ' + reason + '\n' +
    'Treat it as not run: it is not an empty result, it is not a pass, and nothing here may be read as evidence that this dimension is clean.'
  )
}

function placeholdersIn(template) {
  return [...template.matchAll(/\{\{([\w.]+)\}\}/g)].map((match) => match[1])
}

// A placeholder with no value is a wiring bug, not an empty section: fail loudly.
function render(template, vars, step, suffix) {
  const missing = placeholdersIn(template).filter(
    (name) => !Object.prototype.hasOwnProperty.call(vars, name)
  )
  if (missing.length > 0) throw new Error('prompt placeholder(s) with no value: ' + missing.join(', '))
  return template.replace(/\{\{([\w.]+)\}\}/g, (_, name) => vars[name]) + (suffix || '') + findingsIndex(step) + confinement(step)
}

function text(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

function options(name, phaseTitle, extra) {
  const step = STEPS[name]
  if (!step) throw new Error('no model table entry for step ' + name)
  const agentType = AGENTS[name] || 'review-step'
  const base = { agentType: agentType, label: name, phase: phaseTitle, model: step.model }
  if (step.effort) base.effort = step.effort
  const merged = Object.assign(base, extra)
  merged.label = progressLabel(merged.label)
  return merged
}

// Why each step that degraded to a marker failed, kept for the coverage the caller gets back.
const FAILED = {}

// The brief and every worker may fail without ending the review: a null result or a thrown
// agent() (a schema still failing after its retries) becomes the marker. The prompt is
// rendered outside the try so a wiring error is never mistaken for a step failure.
async function optional(name, phaseTitle, vars, extra, key, suffix) {
  const slot = key || name
  const prompt = render(PROMPTS[name], vars, name, suffix)
  let reason
  try {
    const out = await agent(prompt, options(name, phaseTitle, extra))
    if (out !== null && out !== undefined) {
      const outside = outsideReads(out)
      if (outside.length === 0) {
        if (name === 'security' && SURFACE && typeof out === 'string') flagClasses(out, slot)
        return withoutReadsLine(out)
      }
      reason = outsideReason(outside)
    } else reason = 'the step returned no output'
  } catch (err) {
    reason = err && err.message ? String(err.message) : String(err)
  }
  log(slot + ' failed (' + reason + ') - continuing without it')
  FAILED[slot] = reason
  return unavailableStepMarker(slot, reason)
}

const worker = (name, vars, extra) => optional(name, 'Review', vars, extra)

// The security step opens with one line per class of its profile. A class skipped though its signal is true for the
// change, or unknown, or a class with no line, is a coverage failure: the findings stay, the dimension is recorded as failed.
function flagClasses(out, slot) {
  const problems = classProblems(out, SURFACE)
  if (problems.length === 0) return
  const reason = 'security classes: ' + problems.join('; ')
  log(slot + ' ' + reason)
  FAILED[slot] = reason
}

// radius and verify are required, as in the original engine: radius feeds correctness and security, and verify
// has no placeholder through which a marker for radius could reach it, so a failed radius
// would vanish silently. A null result or a thrown agent() ends the run.
async function required(name, phaseTitle, vars, extra, suffix) {
  const out = await agent(render(PROMPTS[name] + (suffix || ''), vars, name), options(name, phaseTitle, extra))
  if (out === null || out === undefined) {
    throw new Error(name + ' returned no output - the review cannot continue without it')
  }
  const outside = outsideReads(out)
  if (outside.length > 0) throw new Error(name + ' ' + outsideReason(outside) + ' - the review cannot continue on it')
  return withoutReadsLine(out)
}

const SECURITY_BLOCK = SURFACE ? renderSecurityBlock(SURFACE, SECURITY_SKILL) : ''

phase('Brief')
say('review started, ' + (FIXED_CALLS + verifyCalls + proveCalls) + ' calls planned')
const brief = text(
  await optional('brief', 'Brief', { material: MATERIAL_BRIEF, plan: PLAN, specSources: SPEC_SOURCES })
)
say('brief done')

phase('Review')
if (PARTS.length === 0) say('reviewing ' + plural(DIMENSIONS, 'dimension'))
const base = { material: MATERIAL_CODE, plan: PLAN, specSources: SPEC_SOURCES, brief: brief }
const testsVars = Object.assign({}, base, { material: MATERIAL_TESTS })
const deliveryVars = Object.assign({}, base, { material: MATERIAL_DELIVERY })
const standardsVars = Object.assign({}, base, { standardsSources: STANDARDS_SOURCES, smells: SMELLS, commandRule: COMMAND_RULE })

// What a verify call that does not carry a dimension is told in its place.
const NOT_HERE = 'No findings are carried in this call: this dimension is verified in a separate call.'

function partMaterial(part) {
  return (
    'the review material of part ' + part.n + ' of ' + PARTS.length + ' in the file \x60' + runDir + '/material.part-' + part.n +
    '.md\x60 (this part\u0027s diff hunks only; read ALL of it - page through it with Read offset/limit until the end). ' +
    'The change is larger than this part: its ' + PART_FILES.length + ' changed files are ' + PART_FILES.join(', ') +
    '; the whole change, with its baseline, commits and history probes, is in \x60' + runDir + '/material.md\x60, of which you need only those sections: its diff and its spec sources are not your input, and the other parts are reviewed elsewhere. ' +
    'Review this part, and open a file of the repository, in any part, only to follow a call, a type or a value out of this part\u0027s hunks. ' +
    'A concern that depends on code in another part is yours to report: name that part, never drop it'
  )
}
const partLabel = (name, part) => name + ' ' + part.n + '/' + PARTS.length

function mergeVerify(outputs) {
  const entries = []
  for (const out of outputs) if (out && Array.isArray(out.codeReviewFindings)) entries.push(...out.codeReviewFindings)
  return Object.assign({}, outputs[0], { codeReviewFindings: entries })
}

// The finder outputs in a fixed order (the order that numbers the findings), whole-change or by part.
// The finders run first; the verifier reads their findings after, deduplicated across steps and parts.
let finders
let deliveryOut
let radiusOut
if (PARTS.length === 0) {
  // correctness and security wait for radius only, never for falsifiability or delivery.
  const [blast, falsifiabilityOut, delivered, standardsOut, specOut] = await parallel([
    async () => {
      const radiusResult = await required('radius', 'Review', base)
      const withRadius = Object.assign({}, base, { radius: text(radiusResult) })
      const [correctnessOut, securityOut] = await parallel([
        () => worker('correctness', withRadius),
        () => optional('security', 'Review', withRadius, undefined, undefined, SECURITY_BLOCK),
      ])
      return { radiusOut: radiusResult, correctnessOut: correctnessOut, securityOut: securityOut }
    },
    () => worker('falsifiability', testsVars),
    () => (hasSpecs ? worker('delivery', deliveryVars, { schema: SCHEMAS.delivery }) : Promise.resolve(NO_SPECS)),
    () => worker('standards', standardsVars),
    () => (hasSpecs ? worker('spec', base) : Promise.resolve(NO_SPEC_FINDINGS)),
  ])
  deliveryOut = delivered
  radiusOut = blast.radiusOut
  finders = [
    { dim: 'correctness', part: 0, out: blast.correctnessOut },
    { dim: 'security', part: 0, out: blast.securityOut },
    { dim: 'falsifiability', part: 0, out: falsifiabilityOut },
    { dim: 'standards', part: 0, out: standardsOut },
    { dim: 'spec', part: 0, out: specOut, skipped: !hasSpecs },
  ]
} else {
  for (const note of PART_NOTES) log(note)
  log('reviewing in ' + PARTS.length + ' parts: correctness and security run once per part, then the findings are deduplicated and verified together')
  // radius feeds every part; start it once.
  const radiusRun = required('radius', 'Review', base)
  const [parted, whole] = await parallel([
    async () => {
      const radiusResult = await radiusRun
      const withRadius = Object.assign({}, base, { radius: text(radiusResult) })
      const outs = await pipeline(PARTS, async (part) => {
        const vars = Object.assign({}, withRadius, { material: partMaterial(part) })
        const [correctnessOut, securityOut] = await parallel([
          () => optional('correctness', 'Review', vars, { label: partLabel('correctness', part) }, 'correctness[part ' + part.n + ']'),
          () => optional('security', 'Review', vars, { label: partLabel('security', part) }, 'security[part ' + part.n + ']', SECURITY_BLOCK),
        ])
        return { part: part, correctnessOut: correctnessOut, securityOut: securityOut }
      })
      for (let i = 0; i < PARTS.length; i++) {
        if (!outs || outs[i] === null || outs[i] === undefined) throw new Error('part ' + PARTS[i].n + ' did not finish - the review cannot continue without it')
      }
      return { radiusOut: radiusResult, outs: outs }
    },
    async () => {
      const [falsifiabilityOut, delivered, standardsOut, specOut] = await parallel([
        () => worker('falsifiability', testsVars),
        () => (hasSpecs ? worker('delivery', deliveryVars, { schema: SCHEMAS.delivery }) : Promise.resolve(NO_SPECS)),
        () => worker('standards', standardsVars),
        () => (hasSpecs ? worker('spec', base) : Promise.resolve(NO_SPEC_FINDINGS)),
      ])
      return { falsifiabilityOut: falsifiabilityOut, delivered: delivered, standardsOut: standardsOut, specOut: specOut }
    },
  ])
  deliveryOut = whole.delivered
  radiusOut = parted.radiusOut
  finders = []
  for (const item of parted.outs) {
    finders.push({ dim: 'correctness', part: item.part.n, out: item.correctnessOut })
    finders.push({ dim: 'security', part: item.part.n, out: item.securityOut })
  }
  finders.push(
    { dim: 'falsifiability', part: 0, out: whole.falsifiabilityOut },
    { dim: 'standards', part: 0, out: whole.standardsOut },
    { dim: 'spec', part: 0, out: whole.specOut, skipped: !hasSpecs }
  )
}

// A step that failed left the unavailable marker in place of its output.
const isMarker = (out) => typeof out === 'string' && /^## .+ unavailable\n/.test(out)
const labelOf = (finder) => finder.dim + (finder.part > 0 ? ' ' + finder.part + '/' + PARTS.length : '')
const prefixed = (dim, claim) =>
  dim === 'standards' && claim.indexOf('Standards:') !== 0 ? 'Standards: ' + claim
    : dim === 'spec' && claim.indexOf('Spec:') !== 0 ? 'Spec: ' + claim
    : claim

// The findings of every finder as indexed entries, or null when a finder gave no readable index: the
// review then verifies the finders' texts as they are, without deduplication.
function indexedFindings() {
  const entries = []
  const markers = {}
  const bodies = []
  let id = 0
  for (const finder of finders) {
    if (finder.skipped) continue
    if (isMarker(finder.out)) {
      if (!markers[finder.dim]) markers[finder.dim] = []
      markers[finder.dim].push(finder.out)
      bodies.push(finder.out)
      continue
    }
    if (typeof finder.out !== 'string') return null
    const parsed = parseIndex(withoutReadsLine(finder.out), ROOT)
    if (!parsed.ok) return null
    bodies.push(parsed.body)
    for (const entry of parsed.entries) {
      entries.push(Object.assign({}, entry, { id: id++, dim: finder.dim, origin: labelOf(finder), claim: prefixed(finder.dim, entry.claim) }))
    }
  }
  return { entries: entries, markers: markers, bodies: bodies }
}

say('dimension reviews done')
phase('Verify')
const verifyCommon = Object.assign({}, base, { material: MATERIAL_VERIFY, radius: text(radiusOut) })
const indexed = indexedFindings()
let verify
let dedupeSummary
if (indexed === null) {
  say('the findings could not be indexed, verifying them as written in ' + plural(verifyCalls, 'call'))
  // The legacy path: the finders' texts go to the verifier as they are, whole-change or part by part.
  const textOf = (dim, part) => {
    const finder = finders.find((f) => f.dim === dim && f.part === part)
    return finder ? text(finder.out) : NOT_HERE
  }
  const wholeVars = (extra) => Object.assign({}, verifyCommon, extra)
  if (PARTS.length === 0) {
    verify = await required(
      'verify',
      'Verify',
      wholeVars({
        standards: textOf('standards', 0),
        spec: textOf('spec', 0),
        correctness: textOf('correctness', 0),
        security: textOf('security', 0),
        falsifiability: textOf('falsifiability', 0),
        delivery: text(deliveryOut),
      }),
      { schema: SCHEMAS.verify },
      VERIFY_EXTRA
    )
  } else {
    const calls = PARTS.map((part) => () =>
      required(
        'verify',
        'Verify',
        wholeVars({
          standards: NOT_HERE,
          spec: NOT_HERE,
          correctness: textOf('correctness', part.n),
          security: textOf('security', part.n),
          falsifiability: NOT_HERE,
          delivery: NO_SPECS,
        }),
        { schema: SCHEMAS.verify, label: partLabel('verify', part) },
        VERIFY_EXTRA
      )
    )
    calls.push(() =>
      required(
        'verify',
        'Verify',
        wholeVars({
          standards: textOf('standards', 0),
          spec: textOf('spec', 0),
          correctness: NOT_HERE,
          security: NOT_HERE,
          falsifiability: textOf('falsifiability', 0),
          delivery: text(deliveryOut),
        }),
        { schema: SCHEMAS.verify },
        VERIFY_EXTRA
      )
    )
    // A fixed order, so the indexes the writeup cites do not move: part by part, then the whole change.
    verify = mergeVerify(await parallel(calls))
  }
} else {
  // The findings of all steps and parts, grouped by place (a batching device, not one defect) and verified in chunks by
  // file: the verifier writes one entry per distinct defect in a place and accounts for every claim.
  const groups = dedupeEntries(indexed.entries)
  const chunks = chunkGroups(groups)
  verifyCalls = chunks.length
  say(plural(indexed.entries.length, 'finding') + ' grouped into ' + plural(groups.length, 'place') + ', verifying in ' + plural(chunks.length, 'call'))
  const chunkVars = (chunk, i) => {
    const forDim = (dim) => {
      const own = chunk.filter((group) => group.dim === dim)
      const pieces = own.length > 0 ? [renderGroups(own)] : []
      if (i === 0) pieces.push(...(indexed.markers[dim] || []))
      return pieces.length > 0 ? pieces.join('\n\n') : NOT_HERE
    }
    return Object.assign({}, verifyCommon, {
      correctness: forDim('correctness'),
      security: forDim('security'),
      falsifiability: forDim('falsifiability'),
      standards: forDim('standards'),
      spec: i === 0 && !hasSpecs ? NO_SPEC_FINDINGS : forDim('spec'),
      delivery: i === 0 ? text(deliveryOut) : NO_SPECS,
    })
  }
  const outs = await parallel(
    chunks.map((chunk, i) => () =>
      required(
        'verify',
        'Verify',
        chunkVars(chunk, i),
        { schema: SCHEMAS.verify, label: chunks.length > 1 ? 'verify ' + (i + 1) + '/' + chunks.length : 'verify' },
        VERIFY_EXTRA + VERIFY_GROUPS
      )
    )
  )
  verify = mergeVerify(outs)
  dedupeSummary = {
    entries: indexed.entries.length,
    // dims: the steps that raised any of the group's findings. The report decides what is "checked and clean" from them.
    groups: groups.map((group) => ({
      id: group.id,
      file: group.file,
      start: group.start,
      end: group.end,
      sources: group.sources,
      dims: group.sources.map((i) => indexed.entries[i].dim).filter((dim, at, all) => all.indexOf(dim) === at).sort(),
      // which step raised each claim: an entry that settles only some of the place's claims is attributed to theirs
      claimDims: Object.fromEntries(group.sources.map((i) => [String(i), indexed.entries[i].dim])),
    })),
    chunks: chunks.length,
  }
}

const verifiedEntries = () => (verify && Array.isArray(verify.codeReviewFindings) ? verify.codeReviewFindings : [])
const countOf = (entries, test) => entries.filter(test).length
const isReal = (entry) => entry.verdict === 'CONFIRMED' || entry.verdict === 'PARTIAL'
say(
  'verification done: ' + countOf(verifiedEntries(), isReal) + ' confirmed or partial, ' + countOf(verifiedEntries(), (entry) => entry.verdict === 'DECLINED') + ' declined, ' +
    countOf(verifiedEntries(), (entry) => entry.verdict === 'UNVERIFIABLE') + ' unverifiable'
)

// The prove step runs a reproduction of the heaviest verified defects (at most MAX_PROVE, blocking first), one agent each in
// parallel, and changes only the entry it ran: proved becomes evidence run with its repro, a failed attempt adds a line saying
// so, anything else changes nothing. A failed agent leaves its finding as it was. It never ends the review.
let proveSummary
// Set when the harness cannot launch the prove agent at all (the review-prove agent type is not installed): one plain
// note in the coverage then, not one failure per finding.
let proveNotInstalled = false
async function proveHeaviest() {
  if (!PROVE || !verify || !Array.isArray(verify.codeReviewFindings)) return
  const chosen = pickToProve(verify.codeReviewFindings)
  if (chosen.length === 0) return
  phase('Prove')
  proveCalls = chosen.length
  say('proving ' + plural(chosen.length, 'finding'))
  const outcomes = await parallel(
    chosen.map(({ entry, index }, n) => async () => {
      const label = 'prove ' + (n + 1) + '/' + chosen.length
      try {
        const finding = JSON.stringify({ file: entry.file, line: entry.line, quote: entry.quote, claim: entry.claim, correctedWording: entry.correctedWording, severity: entry.severity, probes: entry.probes })
        const out = await agent(render(PROMPTS.prove, { finding: finding, root: ROOT, runDir: runDir }, 'prove'), options('prove', 'Prove', { schema: SCHEMAS.prove, label: label }))
        return applyProof(verify.codeReviewFindings[index], out)
      } catch (err) {
        const why = err && err.message ? String(err.message) : String(err)
        if (/agent type/i.test(why) && /not found/i.test(why)) proveNotInstalled = true
        log(label + ' failed (' + why + ') - the finding stays as verified')
        return 'invalid'
      }
    })
  )
  proveSummary = { attempted: chosen.length, proved: 0, notReproduced: 0, couldNotRun: 0, invalid: 0 }
  for (const outcome of outcomes) {
    if (outcome === 'proved') proveSummary.proved += 1
    else if (outcome === 'not-reproduced') proveSummary.notReproduced += 1
    else if (outcome === 'could-not-run') proveSummary.couldNotRun += 1
    else proveSummary.invalid += 1
  }
  say('prove done: ' + proveSummary.proved + ' of ' + proveSummary.attempted + ' proved')
}
await proveHeaviest()

// The writeup merges the verified entries into the structured data the report is drawn from. It
// reads the verifier's entries, each with its index, and nothing else. It is optional: when it fails
// the result has no report and the report is drawn from the verifier's entries.
phase('Writeup')
say('writing the report data from ' + (verifiedEntries().length === 1 ? '1 verified entry' : verifiedEntries().length + ' verified entries'))
const entryLines =
  verify && Array.isArray(verify.codeReviewFindings)
    ? verify.codeReviewFindings.map((entry, index) => JSON.stringify(Object.assign({ index: index }, entry))).join('\n')
    : text(verify)
// The writeup returns prose and groupings only (references/schemas/writeup.json); completeReport fills in everything the
// entries determine, and reportRuleErrors, the function check.mjs uses, judges the result. A writeup that breaks a rule
// is asked once more with the violations listed verbatim; if it still does, a title that is too long is cut at eight
// words (it can drop a qualifier from the end of a title; the other fields of the finding carry the meaning) and the
// report is judged again; anything else left means no writeup, and the report is drawn from the verifier's entries. When
// the retry returns nothing at all, the first answer is repaired the same way instead of falling back at once. It never
// ends in a report that fails its check.
const WRITEUP_ENTRIES = verify && Array.isArray(verify.codeReviewFindings) ? verify.codeReviewFindings : []
async function askWriteup(violations) {
  const prompt =
    render(PROMPTS.writeup, { verify: entryLines }, 'writeup') +
    (violations
      ? '\n\n<violations>\nYour previous answer broke these rules. Answer again, with the same grouping where it was right, and fix every one:\n' + violationLines(violations) + '\n</violations>'
      : '')
  const out = await agent(prompt, options('writeup', 'Writeup', { schema: SCHEMAS.writeup }))
  if (out === null || out === undefined) return { none: 'returned no output' }
  if (typeof out !== 'object' || Array.isArray(out)) return { none: 'returned no structured output' }
  const outside = outsideReads(out)
  if (outside.length > 0) return { none: outsideReason(outside) }
  const report = completeReport(WRITEUP_ENTRIES, out)
  return { report: report, errors: reportRuleErrors(WRITEUP_ENTRIES, report) }
}
async function writeup() {
  try {
    const first = await askWriteup(null)
    let attempt = first
    if (first.report && first.errors.length > 0) {
      log('writeup broke ' + plural(first.errors.length, 'rule') + ' (' + first.errors[0] + '), asking again with the violations listed')
      attempt = await askWriteup(first.errors)
      if (attempt.none) {
        // The retry gave nothing: what the first answer broke may still be repairable (a title that is too long).
        log('writeup retry ' + attempt.none + ' - repairing the first answer instead')
        attempt = first
      }
    }
    if (attempt.none) {
      log('writeup ' + attempt.none + ' - the report will be drawn from the verifier entries')
      return null
    }
    if (attempt.errors.length > 0) {
      const repaired = cutTitles(attempt.report)
      const left = reportRuleErrors(WRITEUP_ENTRIES, attempt.report)
      for (const line of repaired) log('writeup repaired: ' + line)
      if (left.length === 0) return attempt.report
      log('writeup still breaks ' + plural(left.length, 'rule') + ' (' + left[0] + ') - the report will be drawn from the verifier entries')
      return null
    }
    return attempt.report
  } catch (err) {
    log('writeup failed (' + (err && err.message ? String(err.message) : String(err)) + ') - the report will be drawn from the verifier entries')
  }
  return null
}

const reportData = await writeup()
{
  // The same unit the report and the verdict count: the merged findings (a nit is one), or the verified defects when
  // there is no writeup. The words are the user's: critical, major, minor, nit.
  const shownSeverities =
    reportData && Array.isArray(reportData.findings)
      ? reportData.findings.map((finding) => severityShown(finding.severity)).concat((reportData.nits || []).map(() => 'nit'))
      : verifiedEntries().filter((entry) => isReal(entry) && entry.kind === 'defect').map((entry) => severityShown(entry.severity))
  const tally = (severity) => countOf(shownSeverities, (word) => word === severity)
  // Only a count: the verdict is computed afterwards by check.mjs from the same findings and the coverage.
  say('finished, ' + tally('critical') + ' critical, ' + tally('major') + ' major, ' + tally('minor') + ' minor, ' + tally('nit') + ' nit (the verdict comes from the checks)')
}
const result = { verify: verify }
if (reportData !== null && reportData !== undefined) result.report = reportData
if (dedupeSummary) result.dedupe = dedupeSummary
if (proveSummary) result.prove = proveSummary

// Which review dimensions ran, failed or were skipped - known here and nowhere else, so the
// merge verdict (check.mjs verdict) never has to guess it from prose. radius is required: had it
// failed, the run would have ended above. The brief is not a dimension.
const coverage = { ran: [], failed: [], skipped: [] }
// With parts, a dimension counts as ran only if every part ran: a failed part is named in failed
// as `correctness[part 3]`, which refuses the verdict like any failed dimension.
const failedParts = (axis) => Object.keys(FAILED).filter((key) => key.indexOf(axis + '[part ') === 0)
for (const axis of ['falsifiability', 'correctness', 'security', 'radius', 'delivery', 'standards', 'spec']) {
  if ((axis === 'delivery' || axis === 'spec') && !hasSpecs) coverage.skipped.push({ step: axis, reason: 'no spec sources' })
  else if (Object.prototype.hasOwnProperty.call(FAILED, axis)) coverage.failed.push({ step: axis, reason: FAILED[axis] })
  else if (PARTS.length > 0 && failedParts(axis).length > 0) {
    for (const key of failedParts(axis)) coverage.failed.push({ step: key, reason: FAILED[key] })
  } else coverage.ran.push(axis)
}
// Nothing the splitting did is silent: the parts and any merge or oversize note are recorded.
if (PARTS.length > 0) coverage.notes = ['reviewed in ' + PARTS.length + ' parts'].concat(PART_NOTES)
if (dedupeSummary) {
  coverage.notes = (coverage.notes || []).concat(
    dedupeSummary.entries + ' reported finding(s) grouped into ' + dedupeSummary.groups.length + ' place' + (dedupeSummary.groups.length === 1 ? '' : 's') + ', verified in ' + dedupeSummary.chunks + ' call(s)'
  )
} else if (PARTS.length > 0) {
  coverage.notes.push('a finder gave no readable findings index: the findings were verified without deduplication')
}
if (proveSummary && proveNotInstalled) {
  coverage.notes = (coverage.notes || []).concat('reproduction not run: agent type review-prove is not installed; reinstall agent-notes')
} else if (proveSummary) {
  coverage.notes = (coverage.notes || []).concat(
    'ran a reproduction of ' + proveSummary.attempted + ' critical or major finding(s): ' + proveSummary.proved + ' proved, ' + proveSummary.notReproduced + ' not reproduced, ' + (proveSummary.couldNotRun + proveSummary.invalid) + ' could not run'
  )
}
result.coverage = coverage

// The delivery worker's own output, for the caller to check against its schema. A failed
// worker leaves a marker string and a review with no spec sources leaves NO_SPECS: neither
// is delivery output, so neither is returned as such.
if (hasSpecs && deliveryOut !== null && typeof deliveryOut === 'object') result.delivery = deliveryOut
return result
