@@HEADER@@
export const meta = {
  name: 'review',
  description:
    'Engine behind the af review skill: brief, parallel review dimensions, independent verification, synthesis. Do not start it directly - run /branch-review, which captures the change first and passes {runDir, plan, hasSpecs}.',
  phases: [
    { title: 'Brief', detail: 'what the change is and what it is for' },
    { title: 'Review', detail: 'blast radius, falsifiability, delivery, correctness, security' },
    { title: 'Verify', detail: 'an independent check of every claim against the files' },
    { title: 'Synthesis', detail: 'one prioritised report from the verified findings only' },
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
  "verify": "opus",
  "synthesis": "opus"
}

const SCHEMAS = @@SCHEMAS@@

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
  throw new Error('review-engine requires args {runDir, plan?, hasSpecs} - start it through /branch-review')
}
const runDir = String(ARGS.runDir)
const hasSpecs = ARGS.hasSpecs === true

const NO_SPECS = '{"specSourcesProvided":false,"codeReviewDelivery":[]}'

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
  return Object.assign({ agentType: 'review-step', label: name, phase: phaseTitle, model: model }, extra)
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

// radius and verify are required, as in af: radius feeds correctness and security, and verify
// has no placeholder through which a marker for radius could reach it, so a failed radius
// would vanish silently. A null result or a thrown agent() ends the run.
async function required(name, phaseTitle, model, vars, extra) {
  const out = await agent(render(PROMPTS[name], vars), options(name, phaseTitle, model, extra))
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

// correctness and security wait for radius only, never for falsifiability or delivery.
const [blast, falsifiabilityOut, deliveryOut] = await parallel([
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
])

phase('Verify')
const verify = await required(
  'verify',
  'Verify',
  MODELS.verify,
  Object.assign({}, base, {
    radius: text(blast.radiusOut),
    correctness: text(blast.correctnessOut),
    security: text(blast.securityOut),
    falsifiability: text(falsifiabilityOut),
    delivery: text(deliveryOut),
  }),
  { schema: SCHEMAS.verify }
)

// Synthesis is handed the verifier's output and nothing else, by construction.
phase('Synthesis')
const synthesis = await agent(
  render(PROMPTS.synthesis, { verify: text(verify) }),
  options('synthesis', 'Synthesis', MODELS.synthesis)
)
if (synthesis === null || synthesis === undefined) log('synthesis returned no output')

const result = { synthesis: synthesis, verify: verify }

// Which review dimensions ran, failed or were skipped - known here and nowhere else, so the
// merge verdict (check.mjs verdict) never has to guess it from prose. radius is required: had it
// failed, the run would have ended above. The brief is not a dimension.
const coverage = { ran: [], failed: [], skipped: [] }
for (const axis of ['falsifiability', 'correctness', 'security', 'radius', 'delivery']) {
  if (axis === 'delivery' && !hasSpecs) coverage.skipped.push({ step: axis, reason: 'no spec sources' })
  else if (Object.prototype.hasOwnProperty.call(FAILED, axis)) coverage.failed.push({ step: axis, reason: FAILED[axis] })
  else coverage.ran.push(axis)
}
result.coverage = coverage

// The delivery worker's own output, for the caller to check against its schema. A failed
// worker leaves a marker string and a review with no spec sources leaves NO_SPECS: neither
// is delivery output, so neither is returned as such.
if (hasSpecs && deliveryOut !== null && typeof deliveryOut === 'object') result.delivery = deliveryOut
return result
