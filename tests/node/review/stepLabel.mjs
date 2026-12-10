// The engine labels every agent call "<target> · <step> · <k>/<n>" (target absent: "<step> · <k>/<n>").
// The scripted launchers of the engine tests answer by step, so they read the step out of the label.

const ORDINAL = /^\d+\/\d+$/;

/** The step of an engine label: "correctness 2/3" from "#5 · correctness 2/3 · 4/14". */
export function stepOf(label) {
  const parts = String(label).split(" · ");
  if (parts.length > 1 && ORDINAL.test(parts.at(-1))) parts.pop();
  return parts.at(-1);
}

/** The options a scripted launcher sees: `label` is the step, `fullLabel` what the engine sent. */
export function withStep(opts) {
  return { ...opts, fullLabel: opts.label, label: stepOf(opts.label) };
}
