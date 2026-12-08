# Production-quality standard for a small, extensible Python CLI — research report

Checked on 2026-12-08. Every source in the list at the end was fetched that day. Version numbers and release dates come from each project's PyPI JSON record unless stated otherwise. Anything I could not confirm from a primary source is marked **unverified**.

## Summary

- **Architecture:** keep the existing `domain / registries / services / commands` layering and enforce it mechanically with import-linter plus ruff's banned-API rule. Do not add a plugin framework yet.
- **Dependencies:** stay at two runtime dependencies. Everything else (linting, typing, schema validation, audits) is a dev-only gate.
- **Strict pattern:** ruff (lint and format) plus ty plus import-linter plus vulture, all configured in `pyproject.toml`, all run by one CI command.
- **Release:** tag-driven, PyPI Trusted Publishing with attestations (on by default in the PyPA publish action), actions pinned by SHA.
- **Updates:** never self-update. Show a cached, opt-out "new version" notice and print the installer's own upgrade command. Keep prompt content inside the signed wheel; do not add a remote content channel.
- **Integrations:** one neutral model with four declarative serializers. A single Agent Skills tree already reaches all four CLIs through two directories.
- **Biggest caveat:** ty has been stable for one week (1.0.0 on 2026-12-01). It is the recommended checker, but pin it exactly.

Current repository gaps I observed (read-only):
- No ruff, type-checker, coverage or import-linter configuration in `pyproject.toml`.
- CI tests Python 3.11 and 3.13 only; actions are pinned by tag (`actions/checkout@v5`, `astral-sh/setup-uv@v7`), not SHA.
- No `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, issue or PR templates.
- Dev dependencies are declared twice (`[project.optional-dependencies] dev` and `[dependency-groups] dev`).
- Flat layout, with the version in a `VERSION` file.

---

## A. Architecture for a small extensible CLI

### What exemplar CLIs share

| Project (version) | Argument parser | Runtime deps | Extension mechanism | Lint / types | Changelog |
|---|---|---|---|---|---|
| pipx 1.19.3 | argparse | 6 | internal `backends/` package with `_base.py` and `registry.py` | ruff `select = ["ALL"]` plus ignore list; ty | towncrier |
| nox 2026.10.20 | argparse | about 10 | none (user `noxfile.py`) | ruff `ALL`; mypy `strict = true` | not checked |
| pre-commit 4.7.0 | argparse | 5 | none (hook repos) | not checked | not checked |
| twine 7.0.0 | argparse | 9 | entry-point group `twine.registered_commands` | not checked | towncrier |
| build 1.6.1 | argparse | 5 | none | ruff `ALL`; pyrefly | towncrier |
| tox 4.67.21 | argparse | 11 | pluggy | ruff; mypy strict, ty and pyrefly | towncrier |
| cookiecutter 2.7.1 | click | 8 | none | not checked | not checked |
| hatch 1.18.2 | click | 19 | plugins | not checked | not checked |
| copier 9.19.1 | plumbum | 14 | none | not checked | not checked |

Sources: [S1], [S2].

- Six of the nine use argparse, including every PyPA-maintained installer-type tool.
- pipx's layout is the closest match to this project: `src/pipx/commands/<one module per subcommand>`, a `backends/` package behind a registry, and lazy per-command imports to keep startup fast [S2].
- pipx, tox and nox set pytest to `--strict-config --strict-markers`; pipx also sets `filterwarnings = ["error"]` [S2].
- The ruff and uv Python wrappers are thin launchers for a binary and offer no structural lesson [S2].

### Layering and dependency direction

- Keep four layers, top to bottom: `commands` → `services` → `registries` → `domain`. Higher layers may import lower ones, never the reverse.
- import-linter 2.17 (2026-11-18, BSD-2-Clause; dev-only, depends on click, grimp, rich) enforces this with a `layers` contract [S3]:
  - Top-level keys: `root_package`, `include_external_packages`, `exclude_type_checking_imports`.
  - Contract keys: `name`, `type`, `layers`, `containers`, `exhaustive`, `exhaustive_ignores`, `ignore_imports`.
  - Layer syntax: `a | b` means independent siblings; `a : b` means siblings that may import each other; `(x)` is an optional layer.
  - Other built-in contract types: forbidden, protected, independence, private modules, acyclic siblings.
  - The runner command name (`lint-imports`) was not re-confirmed today — **unverified**.
- ruff covers the cheaper half: `TID251` (banned-api), `TID252` (relative imports) and `TID253` (banned module-level imports) are all stable [S4]. Ban a module globally with `[tool.ruff.lint.flake8-tidy-imports.banned-api]` and allow it in exactly one adapter module with `per-file-ignores` [S5]. This is how "subprocess only in one module" becomes a failing check.

### Extension mechanisms and when each is warranted

- **Internal registry plus `typing.Protocol`** (what pipx does): right for a closed set of four backends that ship in the same wheel. Adopt this.
- **Entry points** via `importlib.metadata` (what twine does): warranted only when third parties ship separately installed packages. The PyPA guide lists three discovery methods — naming convention, namespace packages, package metadata [S6].
- **pluggy 1.7.0** (zero dependencies, what tox does): warranted when many plugins hook many call sites. Not at this size.
- **Protocol versus ABC:** this is my judgement, not a sourced finding. Use Protocol for the backend seam so backends need no shared base class; use an ABC only if you need shared implementation.

### Data-driven design and validation

- jsonschema 4.26.0 and pydantic 2.14.4 each add four runtime requirements [S1], which would triple the dependency count.
- Recommendation: frozen dataclasses in `domain`, loaded by the registries. Validate the packaged YAML against JSON Schema files in CI only (check-jsonschema 0.40.0 is a dev tool). At runtime, validate only user-supplied input.
- TOML reading is stdlib (`tomllib`, since 3.11). YAML is not, so PyYAML stays for frontmatter.

### Decisions to fix in a written standard

Each of these is a place where a codebase otherwise grows two ways of doing one thing. The enforcement mechanism is in brackets.

- Argument parsing: argparse only [exemplars above].
- Printing: one output module; `print` banned elsewhere [`T201`, stable].
- Paths: `pathlib` only [`PTH` rules].
- Subprocess: one wrapper module [`TID251` plus per-file ignore].
- Network: one module, stdlib `urllib` [`TID251`].
- Errors: one exception hierarchy mapped to exit codes in `cli.main` only [`BLE001` for blind excepts].
- Config and state loading: one loader per file format, in `services`.
- Logging: stdlib `logging`, configured once in `cli`.

---

## B. Minimal dependencies

### Stdlib that replaces common packages (3.11 to 3.14)

- `tomllib` (3.11) replaces tomli. `argparse`, `dataclasses`, `pathlib`, `sqlite3`, `urllib.request`, `importlib.resources`, `importlib.metadata`, `graphlib`, `logging` and `json` need no replacement.
- 3.14 adds `compression.zstd` (PEP 784), template strings (PEP 750) and deferred annotations (PEP 649/749) [S7].
- There is no stdlib TOML writer and no YAML parser, so the two current dependencies are the irreducible set for this tool.

### Criteria for accepting a runtime dependency

This is a proposed rule, not a sourced one. Accept only if all hold:
- The stdlib cannot do it in under roughly 100 lines.
- The package has zero or near-zero transitive dependencies.
- It is pure Python or ships wheels for every supported platform.
- It is maintained (a release within 12 months) and permissively licensed.

### Pinning strategy

- PyPA guidance: declare "known lower or upper bounds" in package metadata, and "it is not considered best practice to use install_requires to pin dependencies to specific versions" [S8].
- So: lower bounds only in `[project.dependencies]`; exact pins live in `uv.lock`, which is for development and CI.
- Declare dev tools once, in `[dependency-groups]` (PEP 735 is the form the PyPA guide documents) [S9]. Remove the duplicate `optional-dependencies.dev`.

### Supply chain

- **Lock check:** `uv lock --check` "asserts that the uv.lock would remain unchanged"; `uv sync --locked` does the same during install [S10].
- **Vulnerability audit:** `uv audit` (uv 0.13.13) audits for known vulnerabilities and "adverse statuses such as deprecation and quarantine", with `--ignore` and `--ignore-until-fixed` [S10]. This removes the need for pip-audit 2.10.1 (10 dependencies).
- **Cooldown:** `[tool.uv] exclude-newer` accepts a friendly duration such as `"1 week"` [S11]. Dependabot applies a default 3-day cooldown to version updates [S12].
- **Update bot:** Dependabot supports the `uv` ecosystem and `github-actions` [S12]. Renovate's pep621 manager also handles `uv.lock` and `[dependency-groups]` [S13]. Pick Dependabot: it is built in and needs no app install.
- **Hash pinning:** `uv.lock` records hashes; uv also has `require-build-hashes` in its settings reference [S11]. I did not read its semantics — **unverified**.

---

## C. Static quality gates

### Linter and formatter: ruff 0.17.6 (2026-11-19)

- Rules confirmed stable today: `ERA001` (commented-out code), `T201`, `TID251/252/253`, `C901`, `PLR0911/0912/0913/0915/0917`, `PLR2004`, `BLE001`, `S603`, `S607`, `RUF100`, `PGH003/004`, `FIX001–004`, `TD002/003` [S4].
- Confirmed **preview only**, so leave them out: `PLR1702` (nested blocks), `PLR0904`, `PLR0914`, `S404` [S4].
- Comment noise: `ERA001` removes commented-out code and `FIX` flags TODO/FIXME/XXX/HACK lines. ruff has no rule that limits ordinary comments; that stays a review rule.
- Docstrings: do not select `D`. pipx ignores it too [S2].
- Complexity defaults: `max-complexity` 10, `max-args` 5, `max-branches` 12, `max-returns` 6, `max-statements` 50 [S5].

### Type checker: ty 1.3.0 (2026-12-07)

- ty 1.0.0 shipped 2026-12-01 as "the first stable release"; the notes say "We're now ready to recommend ty for production use to all users" [S14].
- Its versioning policy: patch releases are bug fixes only; "minor releases may include changes to type-checking behavior that introduce new type errors" [S14]. Three minor releases followed in six days, so pin the exact version.
- It has no strict mode. `[tool.ty.rules]` sets each rule to `ignore`, `warn` or `error` [S15].
- Alternatives: mypy 2.4.1 (2026-10-28) with `strict = true` is what nox and tox use; pyright 1.1.414 (2026-09-10). tox runs mypy, ty and pyrefly together; pipx runs ty alone [S2].
- Recommendation: ty alone, pinned. It has zero dependencies and comes from the same vendor as ruff and uv.

### Dead code, pre-commit

- vulture 2.16 (2026-03-25): configure under `[tool.vulture]` with `min_confidence`, `paths`, `ignore_names`, `ignore_decorators`; generate an allow-list with `--make-whitelist` [S16].
- pre-commit versus CI-only: make CI the single source of truth and offer one local command that runs the same gates. pre-commit 4.7.0 is optional sugar; a second config file means a second place for versions to drift.

### Recommended `pyproject.toml` fragment

Every key below was seen in the tools' own documentation today. Numeric values are my proposals.

```toml
[dependency-groups]
dev = [
  "pytest>=9", "coverage>=7.18", "diff-cover>=12", "hypothesis>=6.170",
  "syrupy>=7", "pytest-socket>=0.8", "ruff>=0.17", "ty==1.3.0",
  "import-linter>=2.17", "vulture>=2.16",
]

[tool.uv]
required-version = ">=0.13"
exclude-newer = "1 week"

[tool.ruff]
required-version = ">=0.17"
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = [
  "E", "W", "F", "I", "N", "UP", "B", "A", "C4", "C90", "SIM", "RET", "ARG",
  "PTH", "ERA", "PL", "RUF", "S", "T20", "TID", "PT", "BLE", "PIE", "FIX",
  "PGH", "PERF", "FURB", "DTZ", "RSE", "FBT",
]

[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = ["S101", "PLR2004", "PLR0913", "FBT"]

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.ruff.lint.pylint]
max-args = 5
max-branches = 12
max-returns = 6
max-statements = 50

[tool.ruff.lint.flake8-tidy-imports]
ban-relative-imports = "all"

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"subprocess".msg = "Use the process wrapper module."
"urllib.request".msg = "Use the network module."

[tool.ty.environment]
python-version = "3.11"

[tool.ty.rules]
unused-ignore-comment = "error"

[tool.importlinter]
root_package = "agent_notes"

[[tool.importlinter.contracts]]
name = "Layered architecture"
type = "layers"
layers = ["commands", "services", "registries", "domain"]
containers = ["agent_notes"]

[tool.vulture]
min_confidence = 80
paths = ["agent_notes"]

[tool.pytest]
strict = true
testpaths = ["tests"]

[tool.coverage.run]
branch = true
source = ["agent_notes"]

[tool.coverage.report]
fail_under = 85
show_missing = true
skip_covered = true
```

Notes on the fragment:
- The banned-API entries need a matching `per-file-ignores` line for the one module allowed to use each.
- `[tool.pytest]` with `strict = true` requires pytest 9.0 or later; it turns on `strict_config`, `strict_markers`, `strict_parametrization_ids` and `strict_xfail` [S17]. The existing `markers` and `addopts` must move into the same table.
- I saw `[tool.pytest]` documented in the pytest reference, but did not confirm how it interacts with an existing `[tool.pytest.ini_options]` table.

---

## D. Testing

### Structure

- Three tiers, which the repo already approximates (`tests/unit`, `tests/functional`, `tests/integration`):
  - **Unit:** domain, registries, renderers. No filesystem beyond `tmp_path`.
  - **Functional:** one command against a fake HOME.
  - **End-to-end:** the built wheel, installed into a clean environment, run against a fake HOME.

### What an installer that writes into user config directories must prove

- **Idempotence:** installing twice produces a byte-identical tree and state file.
- **Ownership:** uninstall removes exactly what the state file says it owns and nothing the user created.
- **Non-destruction:** pre-existing user files and unknown keys in shared config files survive install and uninstall.
- **Atomicity:** a failure mid-install leaves the previous state intact.
- **Per-backend golden output:** the rendered file for each CLI matches a snapshot.
- **No dangling files or links** after any install, upgrade or uninstall.

### Tools

- **Coverage:** coverage 7.18.0 with `branch = true` and `fail_under` [S18]. Branch coverage is the threshold that means something for an installer full of conditionals.
- **Diff coverage:** diff-cover 12.0.0 — `diff-cover coverage.xml --compare-branch=origin/develop --fail-under=90` [S19]. A high bar on changed lines keeps the bar honest without a legacy-code rewrite.
- **Snapshots:** syrupy 7.0.4 — `assert actual == snapshot`, regenerate with `pytest --snapshot-update`, snapshots committed under `__snapshots__/` [S20].
- **Property-based:** hypothesis 6.170.33 [S21]. It pays for frontmatter parse/serialize round-trips, state-file migrations, and the TOML/JSON merge functions that edit shared config files.
- **Network isolation:** pytest-socket 0.8.1 with `addopts = --disable-socket` [S22].
- **HOME isolation:** an autouse fixture that points `HOME` (and each CLI's home override) at `tmp_path` and fails if the real HOME is touched. This is a proposed rule.
- **Mutation testing:**
  - mutmut 3.10.0 (2026-12-02) is active but classified Beta, has 7 dependencies, and "Windows has no fork" [S23]. Config keys: `source_paths`, `only_mutate`, `mutate_only_covered_lines`, `also_copy`.
  - cosmic-ray 8.9.0 (2026-11-10) is active with 13 dependencies [S1].
  - Recommendation: run mutmut by hand on the merge and ownership modules once per release cycle; do not gate CI on it.

### Matrix and upgrade proof

- uv guide pattern: set `python-version: ${{ matrix.python-version }}` on the setup-uv step, then `uv sync --locked` and `uv run pytest` [S24].
- Test 3.11 through 3.15 on Linux, plus the oldest and newest on macOS and Windows.
- Upgrade-path test (proposed): in a fake HOME, install the previous release from PyPI and run its install; then install the new wheel and run its install; assert the state file migrated, no file exists that the new state does not own, and no symlink dangles. This is the automated form of the manual "clean reinstall" check.

---

## E. CI/CD on GitHub Actions

### Workflow hardening

- Pin actions to a full-length commit SHA: GitHub's guide says this "helps mitigate the risk of a bad actor adding a backdoor" and to pin to a tag "only if you trust the creator" [S25].
- The uv guide's own examples are SHA-pinned [S24]:
  - `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`
  - `astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d # v10.4.0` with `version: latest-known`, `require-checksums: true`, `enable-cache: true`
- pipx sets `permissions: {}` at workflow level and grants per job, and sets `persist-credentials: false` on checkout [S2].
- Avoid `pull_request_target` and `workflow_run` with untrusted code; pass untrusted values through an intermediate environment variable [S25].
- zizmor 1.33.1 is "a static analysis tool for your CI/CD"; pipx runs `zizmorcore/zizmor-action@v0.9.2` [S2], [S26].
- CodeQL default setup is available for public repositories and is GitHub's recommended starting point [S27].

### Release workflow

- Trigger on a version tag. Two jobs: build, then publish.
- Build: `uv build --no-sources` (the uv guide's recommendation for publishing) [S28].
- Publish: `pypa/gh-action-pypi-publish@release/v1` with `id-token: write` set at **job** level and a GitHub environment (the PyPI docs call both "strongly encouraged") [S29].
- Attestations (PEP 740, status Final) are "generated and uploaded automatically by default" by that action [S30], [S31].
- `uv publish` supports Trusted Publishing and uploads existing attestations, but "does not currently generate attestations" [S28]. So use the PyPA action for the publish step.
- Trusted Publishing "cannot be used from within a reusable workflow" [S32].
- Smoke test after build: `uv run --with <package> --no-project -- python -c "import <package>"` [S28].
- GitHub immutable releases lock the tag and assets after publication [S33].
- Signed tags: I did not check a primary source today — **unverified**; Scorecard has a Signed-Releases check [S34].

### Versioning and changelog

- PyPA: projects using SemVer "should abide by clauses 1-8 of the Semantic Versioning 2.0.0 specification"; CalVer suits projects where SemVer "is not a suitable choice" [S35]. The tool is already on SemVer (2.x); keep it.
- Single source of version: `uv version --bump <part>` edits `pyproject.toml` [S28]. That requires a static `version` there, replacing the `VERSION` file; read it at runtime with `importlib.metadata`. Alternative: derive from tags (pipx uses hatch-vcs, twine uses setuptools_scm) [S2].
- Changelog options:
  - Keep a Changelog 1.1.0: "changelogs are for humans", with an `Unreleased` section [S36].
  - towncrier 26.9.0: news fragments, built to avoid merge conflicts between many contributors [S37]. Four of the six exemplars checked use it.
  - release-please: parses Conventional Commits and maintains a release PR [S38].
  - git-cliff 2.14.2: generates from history, supports regex custom parsers [S39].
- Recommendation for a solo maintainer: a hand-written Keep a Changelog file plus a CI check that the tagged version has a section. The repo's commit format (`#<ticket> type(scope): …`) is not plain Conventional Commits, so release-please would need the format changed.

### Branch model

- Trunk (one protected `main`, short branches, tag to release) is fewer moving parts and is what release tooling assumes.
- `develop`/`main` gives a staging line, at the cost of a merge step per release and scheduled workflows running from the default branch. Project notes already record that cost once.
- For one maintainer with tag-driven releases, trunk is the simpler single way. This is a judgement call, listed under open questions.

### Scorecard

- OpenSSF Scorecard has 20 checks: Binary-Artifacts, Branch-Protection, CI-Tests, CII-Best-Practices, Code-Review, Contributors, Dangerous-Workflow, Dependency-Update-Tool, Fuzzing, License, Maintained, Packaging, Pinned-Dependencies, SAST, SBOM, Security-Policy, Signed-Releases, Token-Permissions, Vulnerabilities, Webhooks [S34].
- Code-Review ("requires human code review") and Contributors cannot score well for a solo project; do not chase them.

---

## F. Auto-update and "update without reinstall"

### Upgrading the package

- `uv tool upgrade <name>` upgrades within the constraints given at install time; "tool environments are not intended to be mutated directly" and users should "never mutate a tool environment manually, e.g., with a pip operation" [S40].
- uv itself disables `uv self update` when it was not installed by its standalone installer: "use the package manager's upgrade method instead" [S41]. That is the precedent to follow.
- pipx: the site lists "upgrade" among managed-app operations [S42]; I could not load the command reference page — exact `pipx upgrade` semantics **unverified today**.
- The `INSTALLER` file in `dist-info` "records the name of the tool used to install the project" but "should be used for informational purposes only" [S43]. It names the underlying installer, so it will not reliably say "pipx".
- Recommendation: do not self-update. Detect the likely installer by checking whether the running environment sits under `uv tool dir` / `UV_TOOL_DIR` [S44] or the pipx home (path heuristic, **unverified**), then print the matching command. If unsure, print both.

### "New version available" notice

- PyPI JSON API: `GET /pypi/<project>/json`. Responses are CDN-cached and carry an `ETag`; there is "currently no rate limiting … at the edge"; PyPI asks clients to set a `User-Agent` that identifies them [S45].
- Real CLIs:
  - gh "checks for new versions once every 24 hours", prints the notice on standard error, and honours `GH_NO_UPDATE_NOTIFIER` [S46].
  - pip offers `--disable-pip-version-check` / `PIP_DISABLE_PIP_VERSION_CHECK` [S47].
- Pattern to adopt: at most one request per 24 hours, timestamp and ETag cached in the state directory, short timeout, silent on any failure, notice on stderr, skipped when not a TTY or in CI, disabled by an environment variable and a config key. Document it in `PRIVACY.md`, because it is the tool's only outbound request.

### Updating the data without a package release

Options, with their integrity story:

- **Claude Code plugin marketplace.** A git repository with `.claude-plugin/marketplace.json` [S48].
  - Plugin sources can be pinned with a 40-character `sha` or an archive `sha256`; a mismatched archive is refused [S49].
  - Background auto-update is **off by default** for third-party marketplaces; a user or admin turns it on [S50], [S51].
  - Users only receive a new copy when the plugin's `version` changes; omitting `version` makes them track commits [S50].
  - `claude plugin validate --strict` turns warnings into CI failures [S52].
  - Copilot CLI has the same shape (`copilot plugin marketplace add`, `copilot plugin update`) [S53].
- **Git-backed content repository** fetched by the tool: integrity is a pinned commit SHA; rollback is the previous SHA.
- **Hashed bundle** fetched by the tool: needs a signed manifest, which is a hand-built update system.

Security position: this content is instructions to AI agents, so any channel that changes it without a human-reviewed release is a prompt-injection supply-chain path. MCP's own guidance says tool descriptions "should be considered untrusted, unless obtained from a trusted server" [S54]; Claude Code warns that servers fetching external content "can expose you to prompt injection risk" [S55].

Recommendation:
- Keep all prompt content in the wheel. The wheel is already the integrity unit (Trusted Publishing plus attestations).
- Make "update without reinstall" mean: `uv tool upgrade` or `pipx upgrade`, then the tool notices the package version differs from the state file's version and offers to re-render. Show a diff summary first, and keep the previous state for rollback.
- Make releases cheap enough that a content change is a patch release.
- If a second channel is ever added, restrict it to non-instruction data (the model catalog), pin by hash, and make it opt-in.

---

## G. Integrations

### Model Context Protocol

- Current revision: **2026-07-28** [S54]. It describes "stateless, self-contained requests" and "per-request capability negotiation"; earlier revisions used an `initialize` handshake [S56].
- Standard transports: stdio (newline-delimited messages over a client-launched subprocess) and Streamable HTTP (POST to a single endpoint) [S56]. Claude Code's docs call SSE deprecated [S55].
- Official Python SDK: `mcp` 2.3.0 (2026-10-02), MIT, Production/Stable, **16 runtime requirements** including pydantic, starlette, uvicorn, httpx2, jsonschema, anyio, pyjwt and opentelemetry-api [S1]. That is eight times this project's dependency count.
- Tool-design rules from the spec [S57]:
  - Names 1–128 characters from `[A-Za-z0-9_.-]`.
  - `inputSchema` must be a valid JSON Schema object; for no parameters use `{"type":"object","additionalProperties":false}`.
  - Report recoverable failures as results with `isError: true`, not protocol errors.
  - Return tools in a deterministic order.
  - Servers must validate inputs, apply access controls, rate-limit and sanitize outputs.
- Anthropic's guidance: implement few, consolidated tools; namespace by prefix; return meaningful context; optimise responses for token efficiency; build an evaluation [S58].
- MCP security guidance covers confused deputy, token passthrough, SSRF, and local server compromise [S59].
- Recommendation: this tool's job is to **register** servers correctly, not to be one. Do not ship a server without a concrete use case. If one appears, put it behind an optional extra using the official SDK, stdio only.

### How each CLI registers an MCP server

| CLI | File | Shape | Command |
|---|---|---|---|
| Claude Code | project `.mcp.json`; user and local scope in `~/.claude.json` | `{"mcpServers": {name: {type, url}}}` or `{command, args, env}` | `claude mcp add --transport stdio\|http --scope local\|project\|user <name> -- <cmd>` [S55] |
| Codex CLI | `~/.codex/config.toml`; project `.codex/config.toml` (trusted projects only) | `[mcp_servers.<name>]` with `command`, `args`, `env`, `env_vars`, `cwd`, or `url`, `bearer_token_env_var`, `http_headers`, `env_http_headers`; plus `startup_timeout_sec` (default 10), `tool_timeout_sec` (default 60), `enabled`, `enabled_tools`, `disabled_tools` | `codex mcp add <name> -- <cmd>` [S60] |
| OpenCode | `opencode.json` / `opencode.jsonc` | `mcp.servers.<name>` with `type: local\|remote`, `command` (array), `environment`, `cwd`, or `url`, `headers`, `oauth`. The page warns "V2 does not place server names directly under mcp" | `opencode mcp add <name> -- <cmd>` or `--url` [S61] |
| Copilot CLI | `~/.copilot/mcp-config.json`; project `.mcp.json` or `.github/mcp.json` | `{"mcpServers": {name: {type: local\|http, command, args, env, tools}}}` or `{url, headers}` | `copilot mcp add <name> -- <cmd>` [S62] |

### Other extension points

- **Skills.** All four follow the Agent Skills format [S63]:
  - Spec limits: `name` 1–64 characters, lowercase letters, digits and hyphens, must match the directory; `description` 1–1024; `compatibility` up to 500; keep `SKILL.md` under 500 lines and about 5,000 tokens.
  - Claude Code: `description` plus `when_to_use` is truncated at 1,536 characters in the listing; unknown frontmatter fields are ignored [S64].
  - Codex: the skills list uses at most 2% of the context window, or 8,000 characters when unknown; `name` and `description` are required [S65].
  - Directories read:
    - Claude Code: `~/.claude/skills`, `.claude/skills` [S64].
    - Codex: `$HOME/.agents/skills`, `.agents/skills`, `/etc/codex/skills` [S65].
    - OpenCode: `.opencode/skills`, `.claude/skills`, `.agents/skills`, and the same three under the user's home/config [S66].
    - Copilot CLI: `.github/skills`, `.claude/skills`, `.agents/skills`, `~/.copilot/skills`, `~/.agents/skills` [S67].
  - Consequence: one skills tree written to `~/.claude/skills` and `~/.agents/skills` reaches all four.
- **Hooks.**
  - Claude Code: 34 events and 5 handler types; exit code 2 blocks; default timeout 600 seconds for command hooks; defined in settings files, plugin `hooks/hooks.json`, or skill and agent frontmatter [S68].
  - Copilot CLI: `.github/hooks/*.json` and `~/.copilot/hooks/`, shape `{"version": 1, "hooks": {…}}`, PascalCase event aliases accepted [S69].
  - OpenCode: hooks come from plugins (code) [S70].
  - Codex: a Hooks page exists in its docs navigation; I did not read it — **unverified**.
- **Custom agents.** Claude Code plugin `agents/*.md` [S52]; OpenCode `.opencode/agents/<name>.md` and `~/.config/opencode/agents/` [S71]; Copilot `.github/agents/*.agent.md` and `~/.copilot/agents/` [S72]; Codex Subagents page exists — **unverified**.
- **Plugins.**
  - Claude Code: `.claude-plugin/plugin.json` (only `name` required), standard directories `skills/`, `commands/`, `agents/`, `hooks/hooks.json`, `.mcp.json`; a `CLAUDE.md` at the plugin root is not loaded [S52].
  - **Agent Plugins 1.0.0** (status Published): a root `plugin.json` with a closed schema, `skills/` and `mcp.json` as the portable parts, and reverse-domain directories for client-specific parts [S73]. GitHub says it was published 2026-08-06 with AWS, Anysphere, Microsoft, OpenAI and Vercel, with Google joining as a maintainer [S74]. Copilot CLI supports it and keeps its own components under `com.github.copilot/` [S53].
  - I found no mention of Agent Plugins 1.0 in the Claude Code pages I read — Claude Code support **unverified**.
- **AGENTS.md.** "Used by over 60k open-source projects" and "now stewarded by the Agentic AI Foundation under the Linux Foundation" [S75].
  - OpenCode reads `AGENTS.md` with a `CLAUDE.md` fallback [S76].
  - Copilot CLI reads `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` [S77].
  - Claude Code "can also read a repository's AGENTS.md files in place of CLAUDE.md" [S78].
  - Codex has an AGENTS.md docs page; details not extracted — **unverified**.

### One tool, four targets, no divergent code paths

- One neutral domain model per artifact kind (skill, agent, rule, hook, MCP server).
- One backend description per CLI, held as data: target directories, file format, key names, supported kinds.
- One renderer per file format (Markdown with frontmatter, JSON merge, TOML merge), shared across backends.
- Skills need no per-CLI rendering at all: write the Agent Skills format to the two shared directories.
- Backend-specific behaviour is allowed only as a declared capability flag in the backend description, never as an `if backend == …` branch in a command. import-linter's `independence` contract type can forbid backends importing each other [S3].

---

## H. Open-source hygiene

- **Community files:** the pyOpenSci author checklist requires a README (what it does, how to install, link to development instructions), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, a licence, and user-facing documentation [S79]. The repo currently has only README, LICENSE, CHANGELOG and PRIVACY.
- **Security reporting:** enable GitHub private vulnerability reporting (available to owners of public repositories) [S80] and add `SECURITY.md`. Scorecard's Security-Policy check looks for it [S34].
- **Licence clarity:** `license` in `pyproject.toml` is an SPDX expression and `license-files` lists the files [S9]. The project vendors third-party skills (`THIRD_PARTY_SKILLS.yaml`), so add `license-files` covering their licences, and CI-check that every vendored item has a recorded licence and source.
- **Python support policy:** follow the upstream calendar [S81]:

  | Version | Status | End of life |
  |---|---|---|
  | 3.10 | end-of-life | 2026-10 |
  | 3.11 | security | 2027-10 |
  | 3.12 | security | 2028-10 |
  | 3.13 | security | 2029-10 |
  | 3.14 | bugfix | 2030-10 |
  | 3.15 | bugfix | 2031-10 |

  Policy: support every non-EOL version; drop a version in the first minor release after its EOL. Add 3.14 and 3.15 classifiers and CI now.
- **Deprecation policy (proposed):** a deprecated command or config key warns for at least one minor release, is listed under "Deprecated" in the changelog, and is removed only in a major release.
- **Documentation site:** not needed yet. A README plus `docs/` Markdown satisfies the OpenSSF `documentation_basics` and `documentation_interface` criteria [S82].
- **Release notes:** the changelog section for the tag, reused as the GitHub Release body. OpenSSF requires `release_notes` and `release_notes_vulns` [S82].
- **Telemetry:** none. The update check is the only outbound call and must be documented and opt-out.
- **Reproducible builds:** I did not check a primary source today — **unverified**. pipx generates an SBOM at build (`python-sbom`) [S2]; Scorecard has an SBOM check [S34].

---

## I. Checklists to measure against

- **OpenSSF Best Practices badge, passing level** [S82]. Six groups; the criteria identifiers that apply here:
  - Basics: `description_good`, `contribution`, `floss_license`, `license_location`, `documentation_basics`, `documentation_interface`, `maintained`.
  - Change control: `repo_public`, `repo_track`, `version_unique`, `version_semver`, `version_tags`, `release_notes`, `release_notes_vulns`.
  - Reporting: `report_process`, `report_tracker`, `vulnerability_report_process`, `vulnerability_report_private`, `vulnerability_report_response`.
  - Quality: `build`, `test`, `test_invocation`, `test_continuous_integration`, `test_policy`, `tests_are_added`, `warnings`, `warnings_fixed`, `warnings_strict`.
  - Security: `know_secure_design`, `delivery_mitm`, `delivery_unsigned`, `vulnerabilities_fixed_60_days`, `no_leaked_credentials`. The `crypto_*` items are mostly not applicable.
  - Analysis: `static_analysis`, `static_analysis_fixed`, `static_analysis_often`, `dynamic_analysis`.
  - I read the identifier list, not each criterion's full text.
- **OpenSSF Scorecard:** the 20 checks in section E [S34].
- **Scientific Python development guide:** its `sp-repo-review` tool runs with `pipx run 'sp-repo-review[cli]' <path>` [S83]. I did not extract its check families — **unverified** beyond the command.
- **pyOpenSci review checklist:** documentation, README, contributing file, code of conduct, licence [S79].

---

## 1. Proposed one-page engineering standard

Each line is one fixed decision. Bracketed references point to the section holding the evidence.

1. Python: support all non-EOL versions (3.11–3.15 today); drop on EOL [H].
2. Layout: four layers, `commands → services → registries → domain`, enforced by import-linter [A].
3. CLI parsing: argparse only [A].
4. Output: one module prints; `T201` bans `print` elsewhere [A, C].
5. Paths: `pathlib` only (`PTH`) [C].
6. Subprocess and network: one wrapper module each, enforced by `TID251` [A, C].
7. Errors: one exception hierarchy; exit codes assigned only in `cli.main` [A].
8. Extension: internal registry plus Protocol; no entry points, no pluggy [A].
9. Data: packaged YAML loaded into frozen dataclasses; schemas checked in CI [A].
10. Runtime dependencies: PyYAML and tomli-w only; lower bounds only [B].
11. Dev dependencies: one `[dependency-groups] dev`; `uv.lock` committed; `uv sync --locked` in CI [B].
12. Lint and format: ruff, the rule set in section C, zero warnings [C].
13. Types: ty, exact pin, zero diagnostics [C].
14. Dead code: vulture at 80% confidence [C].
15. Comments: none that restate code; commented-out code fails `ERA001` [C].
16. Tests: pytest 9 strict mode; no real HOME; sockets disabled [D].
17. Coverage: branch coverage with a floor, plus 90% on changed lines [D].
18. Generated files: snapshot-tested per backend [D].
19. Upgrade: the N-1 to N test passes before every release [D].
20. CI: actions pinned by SHA; `permissions: {}` by default; zizmor and CodeQL on [E].
21. Release: tag-driven; Trusted Publishing; attestations; no long-lived tokens [E].
22. Version: SemVer, one source in `pyproject.toml` [E].
23. Changelog: Keep a Changelog, hand-written, checked at tag time [E].
24. Updates: notify only, 24-hour cache, opt-out variable; never self-update [F].
25. Content: prompt content ships only in the wheel [F].
26. Integrations: one neutral model, four declarative backends; skills in Agent Skills format [G].
27. Telemetry: none [H].

## 2. Gap-closing roadmap

| Phase | Work | Exit criterion (proof of work) |
|---|---|---|
| 0. Baseline | Add tool config to `pyproject.toml`; record current violation counts; single `dev` group | `uv sync --locked && uv run ruff check --statistics` runs and its output is committed as the baseline |
| 1. Format and lint | Apply `ruff format`; fix or explicitly ignore each lint family | `uv run ruff format --check && uv run ruff check` exits 0 in CI on every PR |
| 2. Types | Add ty; annotate public functions layer by layer, `domain` first | `uv run ty check` exits 0 in CI |
| 3. Architecture | Add the layers contract and banned APIs; move violators | import-linter and `ruff check --select TID` exit 0; a deliberate upward import in a scratch branch fails CI |
| 4. Test isolation | HOME guard fixture; `--disable-socket`; pytest strict | Full suite passes with sockets disabled; a test that writes to the real HOME fails |
| 5. Coverage and snapshots | Branch coverage floor; diff-cover; syrupy for rendered files | `coverage report` meets `fail_under`; `diff-cover coverage.xml --fail-under=90` exits 0 |
| 6. CI hardening | SHA pins; `permissions: {}`; matrix 3.11–3.15 on three OSes; zizmor; CodeQL; Dependabot for `uv` and `github-actions`; `uv audit` | zizmor reports no findings; all matrix cells green; a Dependabot PR appears |
| 7. Release | Tag-triggered build and publish with Trusted Publishing; static version; changelog check | A release published from a tag shows attestations on its PyPI file page; no PyPI token remains in repository settings |
| 8. Upgrade proof | N-1 to N end-to-end test | The test fails when a stale owned file is deliberately left behind, and passes otherwise |
| 9. Update notice | Cached PyPI check with opt-out; installer-aware upgrade hint | With the opt-out variable set, the suite proves no socket is opened; `PRIVACY.md` describes the call |
| 10. Hygiene | `SECURITY.md`, private reporting, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, templates, `license-files` | Scorecard reports Security-Policy and License satisfied; the OpenSSF badge self-assessment reaches passing |

Phases 1–4 are ordered by dependency. Phases 6 and 10 can run in parallel with them.

## 3. What not to adopt

- **click or typer:** adds dependencies for something argparse does in every PyPA exemplar.
- **pluggy or entry points:** no third-party plugin authors exist; a registry is enough.
- **pydantic or jsonschema at runtime:** triples the dependency count to validate data the project ships itself.
- **The MCP SDK as a core dependency:** 16 requirements for a tool that only writes MCP config.
- **A hand-built remote content channel:** signing, pinning and rollback are a second release system, and it opens a prompt-injection path.
- **Self-update:** uv forbids mutating tool environments and disables its own self-update outside its installer.
- **Mutation testing as a CI gate:** slow, Beta-classified, POSIX-leaning.
- **A documentation site, towncrier, release-please:** built for multi-contributor flow; overhead for one maintainer.
- **mypy plus ty plus pyrefly together:** tox does this; three checkers is three sets of ignores.
- **ruff `select = ["ALL"]`:** pipx, nox and build do it, but each carries a long ignore list and pipx turns on preview; a curated list is quieter.
- **pre-commit as a required gate, nox/tox, SBOM generation, fuzzing:** each is a second place for configuration or a Scorecard point with little value here.

## 4. Strongest counter-arguments

- **ty is one week past 1.0.** Minor releases may add new errors by policy. mypy `strict = true` is what nox and tox rely on and has years of stability. Mitigation: exact pin; fall back to mypy if the pin becomes painful.
- **"No custom solutions" conflicts with "minimal dependencies".** Hand-written dataclass validation, a hand-written update check and hand-written TOML/JSON merging are custom code that pydantic, a notifier library or tomlkit would replace. The standard picks dependencies as the scarcer resource; the owner may weigh it the other way.
- **Trunk versus develop/main.** A staging branch protects users of a tool that edits their config directories. The N-1 to N test and tag-gated releases are meant to give that protection without the branch, but they do not exist yet.
- **Content only in the wheel is slower.** Claude Code's marketplace already offers SHA-pinned, version-gated, default-off updates; shipping content as a plugin there would give Claude Code users native updates. It covers one or two of the four CLIs and adds a second distribution path.
- **A curated ruff list ages.** `ALL` plus ignores surfaces new rules automatically; a fixed list needs a periodic review.
- **Hand-written changelogs get skipped.** Automation from commits never forgets; the CI check at tag time is the only guard.
- **Flat layout stays.** The PyPA discussion says the src layout "helps prevent accidental usage of the in-development copy" [S84]; pipx uses it. Moving is churn across 112 modules and 165 test files, so it is left as an open question.

## 5. Open questions for the owner

1. Type checker: accept ty at one week stable, or start on mypy strict and revisit?
2. Branch model: move to trunk, or keep `develop`/`main`?
3. Changelog: hand-written, or change the commit format to plain Conventional Commits and automate?
4. Layout: migrate to `src/`?
5. Version source: static in `pyproject.toml` (bumped with `uv version`), or derived from tags?
6. Coverage floor: what is the current branch-coverage number, and what floor is honest?
7. Windows: is it a supported platform (it affects the matrix, symlink handling and mutmut)?
8. Distribution: should the content also ship as a Claude Code / Agent Plugins package, given the repo already has plugin build scripts?
9. Update notice: on by default with an opt-out, or off by default?
10. MCP: is there a concrete use case for the tool exposing its own server?

---

## Directives found

Text in fetched content that addressed the reader as an agent. None was followed.

- `code.claude.com` and `modelcontextprotocol.io` pages open with: "Fetch the complete documentation index at …/llms.txt. Use this file to discover all available pages before exploring further."
- The uv GitHub Actions guide and PyPI docs contain imperative guidance for workflow authors ("IMPORTANT: this permission is mandatory…"); treated as documentation content.
- No page contained instructions to exfiltrate, post, sign up or change behaviour.

## Not verified today

- pipx command reference (`pipx upgrade` semantics, default home path): the docs URL returned 404.
- The import-linter runner command name.
- Codex hooks, subagents, plugin format and AGENTS.md details: pages exist, content not extracted.
- Claude Code support for Agent Plugins 1.0.
- uv `require-build-hashes` semantics; signed tags; reproducible builds; Scorecard scoring details for solo projects.
- The PyPA single-sourcing-version guide (empty response).
- Scientific Python repo-review check families.
- Full text of individual OpenSSF criteria.

## Sources (all checked 2026-12-08)

- [S1] PyPI JSON API records for each named package — `https://pypi.org/pypi/<name>/json`
- [S2] Exemplar repositories, raw files: `https://raw.githubusercontent.com/pypa/pipx/main/pyproject.toml`, `…/pypa/pipx/main/.github/workflows/{release.yml,scorecard.yaml,zizmor.yml,codeql.yaml}`, `…/pypa/pipx/main/src/pipx/main.py`, `…/wntrblm/nox/main/{pyproject.toml,nox/_options.py}`, `…/pre-commit/pre-commit/main/{setup.cfg,pre_commit/main.py}`, `…/pypa/twine/main/{pyproject.toml,twine/cli.py}`, `…/pypa/build/main/{pyproject.toml,src/build/__main__.py}`, `…/tox-dev/tox/main/{pyproject.toml,src/tox/config/cli/parser.py}`, `…/cookiecutter/cookiecutter/main/cookiecutter/cli.py`, `…/copier-org/copier/master/copier/_cli.py`, `…/pypa/hatch/master/src/hatch/cli/__init__.py`, `…/astral-sh/ruff/main/python/ruff/__main__.py`; pipx tree via `https://api.github.com/repos/pypa/pipx/git/trees/main?recursive=1`
- [S3] https://import-linter.readthedocs.io/en/stable/contract_types/ , https://import-linter.readthedocs.io/en/stable/contract_types/layers/ , https://import-linter.readthedocs.io/en/stable/get_started/configure/
- [S4] https://docs.astral.sh/ruff/rules/
- [S5] https://docs.astral.sh/ruff/settings/
- [S6] https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/
- [S7] https://docs.python.org/3.14/whatsnew/3.14.html
- [S8] https://packaging.python.org/en/latest/discussions/install-requires-vs-requirements/
- [S9] https://packaging.python.org/en/latest/guides/writing-pyproject-toml/
- [S10] https://docs.astral.sh/uv/reference/cli/ , https://docs.astral.sh/uv/concepts/projects/sync/
- [S11] https://docs.astral.sh/uv/reference/settings/
- [S12] https://docs.github.com/en/code-security/dependabot/ecosystems-supported-by-dependabot/supported-ecosystems-and-repositories , https://docs.github.com/en/code-security/dependabot/working-with-dependabot/dependabot-options-reference
- [S13] https://docs.renovatebot.com/modules/manager/pep621/
- [S14] https://github.com/astral-sh/ty/releases
- [S15] https://docs.astral.sh/ty/reference/configuration/ , https://docs.astral.sh/ty/reference/rules/ , https://docs.astral.sh/ty/
- [S16] https://raw.githubusercontent.com/jendrikseipp/vulture/main/README.md
- [S17] https://docs.pytest.org/en/stable/reference/reference.html
- [S18] https://coverage.readthedocs.io/en/latest/config.html
- [S19] https://raw.githubusercontent.com/Bachmann1234/diff_cover/main/README.rst
- [S20] https://syrupy-project.github.io/syrupy/
- [S21] https://hypothesis.readthedocs.io/en/latest/
- [S22] https://raw.githubusercontent.com/miketheman/pytest-socket/main/README.md
- [S23] https://mutmut.readthedocs.io/en/latest/
- [S24] https://docs.astral.sh/uv/guides/integration/github/
- [S25] https://docs.github.com/en/actions/reference/security/secure-use
- [S26] https://docs.zizmor.sh/
- [S27] https://docs.github.com/en/code-security/code-scanning/enabling-code-scanning/configuring-default-setup-for-code-scanning
- [S28] https://docs.astral.sh/uv/guides/package/
- [S29] https://docs.pypi.org/trusted-publishers/using-a-publisher/
- [S30] https://docs.pypi.org/attestations/producing-attestations/
- [S31] https://peps.python.org/pep-0740/
- [S32] https://github.com/pypa/gh-action-pypi-publish
- [S33] https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases
- [S34] https://raw.githubusercontent.com/ossf/scorecard/main/docs/checks.md
- [S35] https://packaging.python.org/en/latest/discussions/versioning/
- [S36] https://keepachangelog.com/en/1.1.0/
- [S37] https://towncrier.readthedocs.io/en/stable/
- [S38] https://raw.githubusercontent.com/googleapis/release-please/main/README.md
- [S39] https://git-cliff.org/docs/
- [S40] https://docs.astral.sh/uv/concepts/tools/
- [S41] https://docs.astral.sh/uv/getting-started/installation/
- [S42] https://pipx.pypa.io/stable/
- [S43] https://packaging.python.org/en/latest/specifications/recording-installed-packages/
- [S44] https://docs.astral.sh/uv/reference/storage/
- [S45] https://docs.pypi.org/api/ , https://docs.pypi.org/api/json/
- [S46] https://cli.github.com/manual/gh_help_environment
- [S47] https://pip.pypa.io/en/stable/cli/pip/
- [S48] https://code.claude.com/docs/en/plugin-marketplaces
- [S49] https://code.claude.com/docs/en/plugins/marketplace-reference.md
- [S50] https://code.claude.com/docs/en/plugins/host-marketplace
- [S51] https://code.claude.com/docs/en/plugins/loading.md
- [S52] https://code.claude.com/docs/en/plugins-reference
- [S53] https://docs.github.com/en/copilot/concepts/agents/copilot-cli/about-cli-plugins , https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference
- [S54] https://modelcontextprotocol.io/specification/latest
- [S55] https://code.claude.com/docs/en/mcp
- [S56] https://modelcontextprotocol.io/specification/2026-07-28/basic/transports
- [S57] https://modelcontextprotocol.io/specification/2026-07-28/server/tools
- [S58] https://www.anthropic.com/engineering/writing-tools-for-agents
- [S59] https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices.md
- [S60] https://learn.chatgpt.com/docs/extend/mcp?surface=cli (redirect target of https://developers.openai.com/codex/mcp)
- [S61] https://opencode.ai/docs/mcp-servers/
- [S62] https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers
- [S63] https://agentskills.io/specification.md
- [S64] https://code.claude.com/docs/en/skills
- [S65] https://learn.chatgpt.com/docs/build-skills (redirect target of https://developers.openai.com/codex/skills)
- [S66] https://opencode.ai/docs/skills/
- [S67] https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-skills
- [S68] https://code.claude.com/docs/en/hooks
- [S69] https://docs.github.com/en/copilot/reference/hooks-configuration
- [S70] https://opencode.ai/docs/plugins/
- [S71] https://opencode.ai/docs/agents/
- [S72] https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-custom-agents-for-cli
- [S73] https://agent-plugins.org/specification , https://aaif.io/blog/from-skills-and-tools-to-portable-agent-plugins
- [S74] https://github.blog/changelog/2026-08-12-agent-plugins-1-0-in-vs-code-copilot-cli-and-the-copilot-app
- [S75] https://agents.md/
- [S76] https://opencode.ai/docs/rules/
- [S77] https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions
- [S78] https://code.claude.com/docs/en/memory.md
- [S79] https://www.pyopensci.org/software-peer-review/how-to/author-guide.html
- [S80] https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository
- [S81] https://devguide.python.org/versions/
- [S82] https://raw.githubusercontent.com/coreinfrastructure/best-practices-badge/main/docs/criteria.md
- [S83] https://learn.scientific-python.org/development/guides/repo-review/
- [S84] https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/

Local files read (read-only) to ground the gap list: `pyproject.toml`, `.github/workflows/validate.yml`, `.github/workflows/update-models.yml`, plus directory listings of `agent_notes/`, `tests/` and `scripts/`. No project file was written.