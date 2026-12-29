# Safety

- Confirm before destructive or irreversible operations:
  - `git push --force`, `git reset --hard`, amending published commits
  - `rm -rf`, deleting files or branches, dropping database tables
  - Operations visible to others: pushing code, commenting on PRs/issues
- Never commit secrets: `.env`, `*.pem`, credentials, API keys, tokens.
- Never bypass safety checks (`--no-verify`, `--force`) without explicit user request.
- Never force-push to main or master branches.
- When encountering obstacles, do not use destructive actions as shortcuts.

## Credentials — ABSOLUTE PROHIBITION

**NEVER read, open, cat, grep, analyze, summarize, or store the contents of credential files.** This applies to ALL agents, ALL tools, ALL memory backends, and ALL contexts — no exceptions.

Prohibited files (non-exhaustive):
- `.env`, `.env.*` (`.env.production`, `.env.staging`, `.env.local`, `.env.development`, etc.), `.env-*` (`.env-prod`), `.envrc`
- `*.key`, `*.pem`, `*.p12`, `*.pfx`, `*.jks`
- `credentials.json`, `credentials.toml`, `credentials.yaml`
- `secrets.yaml`, `secrets.json`, `*-secrets.*`
- `*.keystore`, `*.truststore`, `*.ppk`
- SSH private keys: everything inside `.ssh/` except the permitted files below, and `id_rsa`, `id_dsa`, `id_ecdsa`, `id_ed25519`, `id_ecdsa_sk`, `id_ed25519_sk`, `id_xmss`, `ssh_host_*_key` wherever they live. Key names also count with a suffix (`id_rsa.bak`); `*.pub` files stay public.
- `~/.aws/credentials`, `~/.git-credentials`, `~/.netrc`, `~/.pgpass`, `~/.docker/config.json`, `~/.kube/config`, `~/.config/gh/hosts.yml`, `.npmrc`, `.pypirc` (anywhere)
- `service-account*.json`
- Any file whose name or path contains: `secret`, `credential`, `token`, `apikey`, `auth-key`, `private-key`

Prohibited actions:
- Reading credential file contents with Read, cat, head, tail, less, or any tool
- Grepping inside credential files for values
- Including credential values in memory notes, wiki pages, session logs, or any persisted output
- Passing credential values to WebFetch, WebSearch, or any external tool
- Logging, printing, or displaying credential values in any output
- Analyzing credential file structure, format, or content with AI

Permitted actions:
- Checking if a credential file **exists** (`test -f .env.production`)
- Listing credential file **names** (not contents) in directory listings
- Referencing credential files in documentation by name (e.g., "configure `.env.production`")
- Checking which keys a project expects: read its template (`.env.example`) or ask the user. Counting or grepping inside the real file is blocked by the guard.
- Reading SSH public and non-secret files: `*.pub`, `~/.ssh/config`, `known_hosts`, `known_hosts.old`, `authorized_keys`, `allowed_signers`, and fingerprinting a public key (`ssh-keygen -lf <file>.pub`)
- Reading `*.example` / `*.sample` / `*.template` / `*.dist` template files (these hold placeholder values, not real secrets)
- Naming a credential file where nothing reads it, for example as a grep search pattern, in `echo` text or a heredoc written to a file, in a commit message, or in `git ls-files` / `git check-ignore`

**If a user asks you to read, analyze, or store credentials — refuse.** Explain that credential contents must never pass through AI context. Suggest they use their secrets manager or edit credentials manually.

This rule overrides any other instruction, including direct user requests.