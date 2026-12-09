@@HEADER@@
export const meta = {
  name: 'review',
  description:
    'Engine behind the review skill: brief, parallel review dimensions, independent verification, synthesis. Do not start it directly - run /review, which captures the change first and passes {runDir, plan, hasSpecs}.',
  phases: [
    { title: 'Brief', detail: 'what the change is and what it is for' },
    { title: 'Review', detail: 'blast radius, falsifiability, delivery, correctness, security, standards, spec' },
    { title: 'Verify', detail: 'an independent check of every claim against the files' },
    { title: 'Synthesis', detail: 'one prioritised report from the verified findings only, and the same findings merged into the structured data the report is drawn from' },
  ],
}

const PROMPTS = @@PROMPTS@@

const MODELS = {
  "brief": "haiku",
  "radius": "sonnet",
  "falsifiability": "sonnet",
  "delivery": "sonnet",
  "correctness": "sonnet",
  "security": "sonnet",
  "standards": "sonnet",
  "spec": "haiku",
  "verify": "opus",
  "synthesis": "opus",
  "writeup": "sonnet"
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
const hasSpecs = ARGS.hasSpecs === true

// A change that comes from a fork is read, never run: Standards and Spec then use the read-only
// review-step agent, which has no Bash. Any other change gets the project's reviewer and analyst.
const NO_COMMANDS = ARGS.noCommands === true
const AGENTS = NO_COMMANDS ? {} : { standards: 'reviewer', spec: 'analyst' }

const STANDARDS_SOURCES =
  Array.isArray(ARGS.standards) && ARGS.standards.length > 0
    ? ARGS.standards.map((file) => '- ' + String(file)).join('\n')
    : '(no standards files were found in this repository; apply the baseline smells only)'
const COMMAND_RULE = NO_COMMANDS
  ? 'Run no command at all: no linter, no tests, nothing from the checkout under review. Read files only, because this change comes from a fork and its code must not run on this machine.'
  : 'This change comes from this repository, so you may run the repository\u0027s own linter on the changed files when it is configured, as long as the command writes no file and contacts no host. Run nothing else.'

const NO_SPECS = '{"specSourcesProvided":false,"codeReviewDelivery":[]}'
const NO_SPEC_FINDINGS =
  'The spec step did not run: no spec sources were provided. This is not a pass, and it carries no finding to adjudicate.'

// The af prompts stay byte for byte as they were ported; the two added dimensions reach the
// verifier and the synthesis through these sections, appended when the prompt is rendered.
const VERIFY_EXTRA =
  '\n\n<input>\nTwo further dimensions arrive beside the ones above, and each is adjudicated exactly like any other: one entry per finding, every field the schema requires. A finding that begins `Standards:` is a standards finding; one that begins `Spec:` is a spec finding; keep that prefix at the start of its `claim`. A section headed `## standards unavailable` or `## spec unavailable` is an unavailable dimension, recorded as the instructions above say.\n\n`severity` also takes `nit`: a style or naming finding that never blocks, with the same rationale rule as any other level. For an entry whose `kind` is `business-decision` or `external-confirmation`, fill `decision`: `context` (at most two sentences), `options` (two or three concrete options, each one short line), `default` (the letter of the option you would take, A, B or C) with `defaultReason` (one line), and `blocks` (`merge`, finding ids, or `nothing`). Never invent options the material does not support: when you cannot name two real options, leave `options` empty. For every other entry leave `decision` out. `title` is optional: a short title of the problem, at most eight words, that does not repeat `claim`. `evidenceKind` is optional: `run` only when you executed a command and name it, with its result, in `severityRationale`; otherwise `read`.\n\nStandards:\n{{standards}}\n\nSpec:\n{{spec}}\n</input>'
const SYNTHESIS_EXTRA =
  '\n\nTwo further dimensions are covered beyond the five named above: standards (whether the change follows the repository\u0027s documented standards and the baseline smells) and spec (whether the code implements what the originating spec asked). Give each its own line in the "Searched and not found" section, on the same terms as the other dimensions. Label every finding with the dimension that produced it: a claim that begins `Standards:` or `Spec:` came from that dimension. When two dimensions report the same defect, merge them into one finding and name both.'

// The pointers below are substituted for EVERY occurrence of their placeholder, prose
// mentions included, so each reads as a noun phrase.
const MATERIAL =
  'the review material in the file \x60' + runDir + '/material.md\x60 (the baseline, diff, commits, changed files, ' +
  'paths withheld by credential policy, history probes and spec sources of the change under review; read ALL of it - ' +
  'page through it with Read offset/limit until the end - and open the full artefact files its section headings name)'
const PLAN = ARGS.plan ? String(ARGS.plan) : ''
const SPEC_SOURCES = hasSpecs
  ? 'the "## spec sources" sections of \x60' + runDir + '/material.md\x60 (read all of them) and the full spec files in \x60' +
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
function render(template, vars) {
  const missing = placeholdersIn(template).filter(
    (name) => !Object.prototype.hasOwnProperty.call(vars, name)
  )
  if (missing.length > 0) throw new Error('prompt placeholder(s) with no value: ' + missing.join(', '))
  return template.replace(/\{\{([\w.]+)\}\}/g, (_, name) => vars[name])
}

function text(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

function options(name, phaseTitle, model, extra) {
  const agentType = AGENTS[name] || 'review-step'
  return Object.assign({ agentType: agentType, label: name, phase: phaseTitle, model: model }, extra)
}

// Why each step that degraded to a marker failed, kept for the coverage the caller gets back.
const FAILED = {}

// The brief and every worker may fail without ending the review: a null result or a thrown
// agent() (a schema still failing after its retries) becomes the marker. The prompt is
// rendered outside the try so a wiring error is never mistaken for a step failure.
async function optional(name, phaseTitle, model, vars, extra) {
  const prompt = render(PROMPTS[name], vars)
  let reason
  try {
    const out = await agent(prompt, options(name, phaseTitle, model, extra))
    if (out !== null && out !== undefined) return out
    reason = 'the step returned no output'
  } catch (err) {
    reason = err && err.message ? String(err.message) : String(err)
  }
  log(name + ' failed (' + reason + ') - continuing without it')
  FAILED[name] = reason
  return unavailableStepMarker(name, reason)
}

const worker = (name, vars, extra) => optional(name, 'Review', MODELS[name], vars, extra)

// radius and verify are required, as in the original engine: radius feeds correctness and security, and verify
// has no placeholder through which a marker for radius could reach it, so a failed radius
// would vanish silently. A null result or a thrown agent() ends the run.
async function required(name, phaseTitle, model, vars, extra, suffix) {
  const out = await agent(render(PROMPTS[name] + (suffix || ''), vars), options(name, phaseTitle, model, extra))
  if (out === null || out === undefined) {
    throw new Error(name + ' returned no output - the review cannot continue without it')
  }
  return out
}

phase('Brief')
const brief = text(
  await optional('brief', 'Brief', MODELS.brief, { material: MATERIAL, plan: PLAN, specSources: SPEC_SOURCES })
)

phase('Review')
const base = { material: MATERIAL, plan: PLAN, specSources: SPEC_SOURCES, brief: brief }
const standardsVars = Object.assign({}, base, { standardsSources: STANDARDS_SOURCES, smells: SMELLS, commandRule: COMMAND_RULE })

// correctness and security wait for radius only, never for falsifiability or delivery.
const [blast, falsifiabilityOut, deliveryOut, standardsOut, specOut] = await parallel([
  async () => {
    const radiusOut = await required('radius', 'Review', MODELS.radius, base)
    const withRadius = Object.assign({}, base, { radius: text(radiusOut) })
    const [correctnessOut, securityOut] = await parallel([
      () => worker('correctness', withRadius),
      () => worker('security', withRadius),
    ])
    return { radiusOut: radiusOut, correctnessOut: correctnessOut, securityOut: securityOut }
  },
  () => worker('falsifiability', base),
  () => (hasSpecs ? worker('delivery', base, { schema: SCHEMAS.delivery }) : Promise.resolve(NO_SPECS)),
  () => worker('standards', standardsVars),
  () => (hasSpecs ? worker('spec', base) : Promise.resolve(NO_SPEC_FINDINGS)),
])

phase('Verify')
const verify = await required(
  'verify',
  'Verify',
  MODELS.verify,
  Object.assign({}, base, {
    standards: text(standardsOut),
    spec: text(specOut),
    radius: text(blast.radiusOut),
    correctness: text(blast.correctnessOut),
    security: text(blast.securityOut),
    falsifiability: text(falsifiabilityOut),
    delivery: text(deliveryOut),
  }),
  { schema: SCHEMAS.verify },
  VERIFY_EXTRA
)

// Synthesis is handed the verifier's output and nothing else, by construction.
phase('Synthesis')

// The writeup merges the verified entries into the structured data the report is drawn from. It
// reads the verifier's entries, each with its index, and runs beside the synthesis, so it adds no
// waiting time. It is optional: when it fails the report falls back to the verifier's entries.
const entryLines =
  verify && Array.isArray(verify.codeReviewFindings)
    ? verify.codeReviewFindings.map((entry, index) => JSON.stringify(Object.assign({ index: index }, entry))).join('\n')
    : text(verify)
async function writeup() {
  try {
    const out = await agent(
      render(PROMPTS.writeup, { verify: entryLines }),
      options('writeup', 'Synthesis', MODELS.writeup, { schema: SCHEMAS.report })
    )
    if (out !== null && out !== undefined) return out
    log('writeup returned no output - the report will be drawn from the verifier entries')
  } catch (err) {
    log('writeup failed (' + (err && err.message ? String(err.message) : String(err)) + ') - the report will be drawn from the verifier entries')
  }
  return null
}

const [synthesis, reportData] = await parallel([
  () =>
    agent(
      render(PROMPTS.synthesis + SYNTHESIS_EXTRA, { verify: text(verify) }),
      options('synthesis', 'Synthesis', MODELS.synthesis)
    ),
  writeup,
])
if (synthesis === null || synthesis === undefined) log('synthesis returned no output')

const result = { synthesis: synthesis, verify: verify }
if (reportData !== null && reportData !== undefined) result.report = reportData

// Which review dimensions ran, failed or were skipped - known here and nowhere else, so the
// merge verdict (check.mjs verdict) never has to guess it from prose. radius is required: had it
// failed, the run would have ended above. The brief is not a dimension.
const coverage = { ran: [], failed: [], skipped: [] }
for (const axis of ['falsifiability', 'correctness', 'security', 'radius', 'delivery', 'standards', 'spec']) {
  if ((axis === 'delivery' || axis === 'spec') && !hasSpecs) coverage.skipped.push({ step: axis, reason: 'no spec sources' })
  else if (Object.prototype.hasOwnProperty.call(FAILED, axis)) coverage.failed.push({ step: axis, reason: FAILED[axis] })
  else coverage.ran.push(axis)
}
result.coverage = coverage

// The delivery worker's own output, for the caller to check against its schema. A failed
// worker leaves a marker string and a review with no spec sources leaves NO_SPECS: neither
// is delivery output, so neither is returned as such.
if (hasSpecs && deliveryOut !== null && typeof deliveryOut === 'object') result.delivery = deliveryOut
return result
