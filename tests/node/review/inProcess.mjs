// Runs a script's exported `main(argv)` in this process and returns what a spawn would have: the exit status and the
// text written to stdout and stderr. Tests that check the command line itself keep a real spawn.
export function runMain(main, argv) {
  const out = [];
  const err = [];
  const write = process.stdout.write;
  const writeErr = process.stderr.write;
  process.stdout.write = (chunk) => (out.push(String(chunk)), true);
  process.stderr.write = (chunk) => (err.push(String(chunk)), true);
  let status;
  try {
    status = main(argv);
  } finally {
    process.stdout.write = write;
    process.stderr.write = writeErr;
  }
  return { status, stdout: out.join(""), stderr: err.join("") };
}
