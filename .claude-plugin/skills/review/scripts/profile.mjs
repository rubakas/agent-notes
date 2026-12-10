// What a repository is and what a change touches, as a small JSON `surface` for the security step.
// Pure and deterministic, no model: the same files give the same surface. Detection is by file names,
// imports, manifest entries and a short allow-list of calls per signal. A signal that was not found is
// `no` only when every source file was read in a language this table knows; otherwise it is `unknown`,
// never `no`.
//
//   node:  import { deriveSurface, SIGNALS } from "./profile.mjs"
//   deriveSurface({ files: ["a.py", ...], changed: ["a.py"], read: (path) => text | undefined })
//
// Result:
//   { languages: [...], frameworks: [...],
//     signals: { <signal>: { state: "yes"|"no"|"unknown", touched_by_change: true|false|"unknown", evidence: path|null } },
//     scanned: { files, truncated, unsupported: [extensions] } }
// `state` is about the repository, `touched_by_change` about the changed files (a hit in a changed file).

import { CAPTURE_DIR, LEGACY_CAPTURE_DIR, escapeForRegExp } from "./runDir.mjs";
import { classifyFiles } from "./parts.mjs";

export const SIGNALS = [
  "network_listener",
  "outbound_http",
  "database",
  "auth_session",
  "shell_exec",
  "filesystem_write",
  "deserialisation",
  "secrets_handling",
  "cli_only",
  "browser_ui",
  "llm_prompt_surface",
  "hooks_or_plugins",
];

/** At most this many source files are read, changed files first, then by path; the rest makes a `no` an `unknown`. */
export const MAX_READ_FILES = 600;
/** A file larger than this is not read. */
export const MAX_READ_BYTES = 1024 * 1024;

const LANGUAGES = {
  python: [".py"],
  javascript: [".js", ".mjs", ".cjs", ".jsx"],
  typescript: [".ts", ".tsx", ".mts", ".cts"],
  ruby: [".rb", ".rake", ".erb", ".haml", ".slim"],
  go: [".go"],
  rust: [".rs"],
  shell: [".sh", ".bash", ".zsh"],
  java: [".java"],
};
const UNSUPPORTED_SOURCE = new Set([
  ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".php", ".swift", ".kt", ".kts", ".scala", ".ex", ".exs", ".clj", ".dart", ".lua", ".pl", ".r", ".m", ".vue", ".svelte", ".sql", ".zig", ".nim", ".hs", ".erl", ".groovy", ".ps1",
]);
const EXT_LANGUAGE = new Map(Object.entries(LANGUAGES).flatMap(([language, exts]) => exts.map((ext) => [ext, language])));
// Vendored and generated trees, and the review's own output (this release's and the older one's).
const SKIPPED_DIRS = new RegExp(
  `(?:^|\\/)(?:node_modules|vendor|dist|build|target|coverage|third_party|__pycache__|\\.git|${escapeForRegExp(LEGACY_CAPTURE_DIR)}|${escapeForRegExp(CAPTURE_DIR)}|\\.venv|venv|site-packages)\\/`
);
// Never read: credential-shaped names. Their existence by name still counts as evidence of secrets handling.
const CREDENTIAL_NAME = /(?:^|\/)\.env(?:\.|$)|\.(?:pem|key|p12|pfx|jks|keystore)$|secret|credential|token|private[-_]?key|apikey|auth[-_]?key|(?:^|\/)id_(?:rsa|ed25519|ecdsa)/i;

const extOf = (path) => {
  const at = path.lastIndexOf(".");
  const slash = path.lastIndexOf("/");
  return at > slash ? path.slice(at).toLowerCase() : "";
};

// Manifest entries: a dependency name (a whole word of a manifest file) says a signal and a framework.
const MANIFESTS = /(?:^|\/)(?:requirements[^/]*\.txt|pyproject\.toml|setup\.cfg|setup\.py|Pipfile|package\.json|Gemfile|go\.mod|Cargo\.toml|pom\.xml|build\.gradle)$/;
const DEPENDENCIES = {
  flask: ["network_listener"], fastapi: ["network_listener"], starlette: ["network_listener"], tornado: ["network_listener"], uvicorn: ["network_listener"], gunicorn: ["network_listener"],
  sanic: ["network_listener"], bottle: ["network_listener"], falcon: ["network_listener"], django: ["network_listener", "database", "auth_session", "browser_ui"],
  express: ["network_listener"], fastify: ["network_listener"], koa: ["network_listener"], hapi: ["network_listener"], "@hapi/hapi": ["network_listener"], "@nestjs/core": ["network_listener"],
  next: ["network_listener", "browser_ui"], react: ["browser_ui"], "react-dom": ["browser_ui"], vue: ["browser_ui"], svelte: ["browser_ui"], "@angular/core": ["browser_ui"], jquery: ["browser_ui"],
  rails: ["network_listener", "database", "auth_session", "browser_ui"], sinatra: ["network_listener"], rack: ["network_listener"], puma: ["network_listener"],
  "github.com/gin-gonic/gin": ["network_listener"], "github.com/labstack/echo": ["network_listener"], "github.com/gofiber/fiber": ["network_listener"],
  "actix-web": ["network_listener"], axum: ["network_listener"], rocket: ["network_listener"], warp: ["network_listener"], "spring-boot-starter-web": ["network_listener"],
  requests: ["outbound_http"], httpx: ["outbound_http"], urllib3: ["outbound_http"], aiohttp: ["outbound_http"], axios: ["outbound_http"], "node-fetch": ["outbound_http"], got: ["outbound_http"],
  faraday: ["outbound_http"], httparty: ["outbound_http"], "rest-client": ["outbound_http"], reqwest: ["outbound_http"], ureq: ["outbound_http"], okhttp: ["outbound_http"],
  sqlalchemy: ["database"], psycopg: ["database"], psycopg2: ["database"], pymysql: ["database"], asyncpg: ["database"], peewee: ["database"], pg: ["database"], mysql2: ["database"],
  sqlite3: ["database"], "better-sqlite3": ["database"], knex: ["database"], sequelize: ["database"], prisma: ["database"], "@prisma/client": ["database"], typeorm: ["database"],
  mongoose: ["database"], mongodb: ["database"], pymongo: ["database"], redis: ["database"], activerecord: ["database"], sequel: ["database"], "gorm.io/gorm": ["database"], sqlx: ["database"], diesel: ["database"],
  pyjwt: ["auth_session"], passlib: ["auth_session"], authlib: ["auth_session"], "flask-login": ["auth_session"], passport: ["auth_session"], jsonwebtoken: ["auth_session"], "next-auth": ["auth_session"],
  devise: ["auth_session"], omniauth: ["auth_session"], bcrypt: ["auth_session"], "express-session": ["auth_session"],
  keyring: ["secrets_handling"], "python-dotenv": ["secrets_handling"], dotenv: ["secrets_handling"], hvac: ["secrets_handling"],
  openai: ["llm_prompt_surface"], anthropic: ["llm_prompt_surface"], "@anthropic-ai/sdk": ["llm_prompt_surface"], langchain: ["llm_prompt_surface"], "llama-index": ["llm_prompt_surface"], "ruby-openai": ["llm_prompt_surface"],
  jinja2: ["deserialisation"], mako: ["deserialisation"], ejs: ["deserialisation"], handlebars: ["deserialisation"], pug: ["deserialisation"],
  pluggy: ["hooks_or_plugins"],
  click: ["cli_entry"], typer: ["cli_entry"], commander: ["cli_entry"], yargs: ["cli_entry"], thor: ["cli_entry"], cobra: ["cli_entry"], clap: ["cli_entry"],
};
const FRAMEWORKS = new Set([
  "flask", "fastapi", "django", "starlette", "tornado", "express", "fastify", "koa", "next", "react", "vue", "svelte", "rails", "sinatra", "gin", "echo", "fiber", "actix-web", "axum", "rocket", "sqlalchemy", "click", "typer",
]);

// Call and import allow-lists per signal and language group. Each entry: [regex, language groups it applies to].
const PY = ["python"];
const JS = ["javascript", "typescript"];
const RB = ["ruby"];
const GO = ["go"];
const RS = ["rust"];
const SH = ["shell"];
const JV = ["java"];
const ANY = null;
const RULES = {
  network_listener: [
    [/^\s*(?:from|import)\s+(?:flask|fastapi|django|starlette|tornado|uvicorn|sanic|bottle|falcon|http\.server|socketserver|aiohttp\.web|wsgiref)\b/m, PY],
    [/(?:from|require\(?)\s*['"](?:express|fastify|koa|@hapi\/hapi|@nestjs\/core|restify)['"]|\bhttp2?\.createServer\(|\bnet\.createServer\(|\bhttps\.createServer\(/, JS],
    [/^\s*require\s*['"](?:sinatra|rack|webrick)|\bRails\.application\b|\bRack::|ActionController::|WEBrick::HTTPServer/m, RB],
    [/\bListenAndServe(?:TLS)?\(|"github\.com\/(?:gin-gonic\/gin|labstack\/echo|gofiber\/fiber)/, GO],
    [/\buse\s+(?:actix_web|axum|rocket|warp|hyper)\b|\bTcpListener::bind\(/, RS],
    [/@(?:RestController|Controller|SpringBootApplication)\b|\bHttpServer\.create\(|\bServerSocket\(/, JV],
  ],
  outbound_http: [
    [/^\s*(?:from|import)\s+(?:requests|httpx|urllib3|aiohttp|urllib\.request|http\.client)\b|\burlopen\(/m, PY],
    [/(?:from|require\(?)\s*['"](?:axios|node-fetch|got|undici|superagent|ky)['"]|\bfetch\(\s*[^)]|\bhttps?\.(?:get|request)\(/, JS],
    [/Net::HTTP|\bFaraday\b|\bHTTParty\b|\bRestClient\b|\bopen-uri\b|URI\.open\(/, RB],
    [/\bhttp\.(?:Get|Post|NewRequest|DefaultClient)\b|\bhttp\.Client\b/, GO],
    [/\breqwest::|\bureq::|\bhyper::Client/, RS],
    [/\bHttpClient\b|\bRestTemplate\b|\bOkHttpClient\b|\bHttpURLConnection\b/, JV],
    [/^\s*(?:curl|wget)\s|\|\s*(?:curl|wget)\s|\$\(\s*(?:curl|wget)\s/m, SH],
  ],
  database: [
    [/^\s*(?:from|import)\s+(?:sqlite3|psycopg2?|pymysql|mysql\.connector|asyncpg|sqlalchemy|peewee|django\.db|pymongo)\b|\bsqlite3\.connect\(/m, PY],
    [/(?:from|require\(?)\s*['"](?:pg|mysql2?|sqlite3|better-sqlite3|knex|sequelize|@prisma\/client|typeorm|mongoose|mongodb|redis)['"]/, JS],
    [/\bActiveRecord\b|\bApplicationRecord\b|\bSequel\.|\bPG\.connect\b|\bSQLite3::Database\b/, RB],
    [/"database\/sql"|"gorm\.io\/gorm"|"github\.com\/jmoiron\/sqlx"/, GO],
    [/\buse\s+(?:diesel|sqlx|rusqlite|sea_orm)\b/, RS],
    [/\bjava\.sql\.|\bJdbcTemplate\b|\bEntityManager\b/, JV],
  ],
  auth_session: [
    [/^\s*(?:from|import)\s+(?:flask_login|jwt|passlib|authlib|itsdangerous)\b|\blogin_required\b|\b(?:check|verify)_password\b|\bjwt\.decode\b|\bSessionMiddleware\b|django\.contrib\.(?:auth|sessions)|\brequest\.session\b|\bsession\[['"](?:user|user_id|uid|username|logged_in)['"]\]/m, PY],
    [/(?:from|require\(?)\s*['"](?:passport|jsonwebtoken|express-session|cookie-session|next-auth|bcrypt|bcryptjs)['"]|\breq\.session\b/, JS],
    [/\bdevise\b|\bhas_secure_password\b|\bbefore_action\s*:authenticate|\bsession\[:(?:user|user_id|current_user)\w*\]|\bcurrent_user\b|\bOmniAuth\b|\bwarden\b/i, RB],
    [/\bjwt\.|\bsessions\.NewCookieStore\b|"github\.com\/golang-jwt/, GO],
    [/\bjsonwebtoken::|\bactix_session\b/, RS],
    [/\bSpringSecurity\b|\bHttpSession\b|\bAuthenticationManager\b/, JV],
  ],
  shell_exec: [
    [/^\s*(?:from|import)\s+(?:subprocess|pty)\b|\bos\.(?:system|popen|exec[lv]p?e?|spawn[lv]p?e?)\(|\bsubprocess\.|\bshell\s*=\s*True/m, PY],
    [/\bchild_process\b|\bexecSync\(|\bspawnSync\(|\bexecFile(?:Sync)?\(|\bshelljs\b|\bexeca\b/, JS],
    [/`[^`\n]+`|\bsystem\(|\bOpen3\b|%x[\[{(]|\bKernel\.(?:system|exec|spawn)\b|\bIO\.popen\(/, RB],
    [/"os\/exec"|\bexec\.Command\(/, GO],
    [/\bstd::process::Command\b|\bCommand::new\(/, RS],
    [/\bRuntime\.getRuntime\(\)\.exec\(|\bProcessBuilder\b/, JV],
  ],
  filesystem_write: [
    [/\bopen\([^)]*['"][wax]b?\+?['"]|\.write_(?:text|bytes)\(|\bshutil\.(?:copy|copyfile|copytree|move|rmtree)\w*\(|\bos\.(?:makedirs|mkdir|rename|replace|remove|unlink|symlink|rmdir|chmod)\(|\btempfile\.|\.mkdir\(|\.unlink\(|\.symlink_to\(|\.touch\(/, PY],
    [/\b(?:fs|fsp|promises)\.(?:writeFile|writeFileSync|appendFile|appendFileSync|mkdir|mkdirSync|rm|rmSync|rename|renameSync|unlink|unlinkSync|symlink|copyFile|copyFileSync|createWriteStream)\b|\bwriteFileSync\(|\bwriteFile\(/, JS],
    [/\bFile\.(?:write|open\([^)]*['"][wa]|delete|rename|symlink)|\bFileUtils\.|\bDir\.mkdir\b|\bTempfile\b|\bIO\.write\b/, RB],
    [/\bos\.(?:WriteFile|Create|MkdirAll|Mkdir|Remove|RemoveAll|Rename|Symlink)\(|\bioutil\.WriteFile\(/, GO],
    [/\bfs::(?:write|create_dir|create_dir_all|remove_file|remove_dir_all|rename|copy)\b|\bFile::create\(|\bOpenOptions\b/, RS],
    [/\bFiles\.(?:write|createFile|createDirectories|delete|move|copy)\b|\bFileOutputStream\b|\bFileWriter\b/, JV],
    [/(?:^|[^>])>>?\s*[\w$"'\/.~-]+|\b(?:rm|mv|cp|mkdir|ln|touch|chmod|tee)\s/m, SH],
  ],
  deserialisation: [
    [/\bpickle\.loads?\(|\bmarshal\.loads?\(|\byaml\.load\(|\byaml\.unsafe_load\(|\bjinja2\b|\brender_template_string\(|\bmako\b|\beval\(|\bexec\(|\bshelve\.|\bdill\./, PY],
    [/\beval\(|\bnew Function\(|\bvm\.(?:runIn\w+|Script)\b|\bserialize-javascript\b|\bnode-serialize\b|\byaml\.load\(|\bejs\.render\b|\bhandlebars\b|\bpug\.render/, JS],
    [/\bMarshal\.load\b|\bYAML\.(?:load|unsafe_load)\b|\bERB\.new\b|\beval\(|\binstance_eval\b|\bclass_eval\b|\bconstantize\b|\.send\(\s*params/, RB],
    [/\bgob\.NewDecoder\(|\btemplate\.(?:New|Must)\(|\bhtml\/template\b|\btext\/template\b/, GO],
    [/\bserde_(?:yaml|pickle)\b|\bbincode::deserialize\b/, RS],
    [/\bObjectInputStream\b|\bXMLDecoder\b|\bScriptEngine\b/, JV],
    [/\beval\s/, SH],
  ],
  secrets_handling: [
    [/\bos\.(?:environ|getenv)\b[^\n]{0,60}(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)|\bkeyring\.|\bsecrets\.token_|\bhmac\.|\bhashlib\.pbkdf2/i, PY],
    [/\bprocess\.env\.\w*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)|\bprocess\.env\[['"]\w*(?:KEY|TOKEN|SECRET|PASSWORD)|\bcrypto\.(?:createHmac|pbkdf2|scrypt|randomBytes)/i, JS],
    [/\bENV\[['"]\w*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)|\bRails\.application\.credentials\b|\bOpenSSL::HMAC\b|\bSecureRandom\./i, RB],
    [/\bos\.Getenv\(\s*"\w*(?:KEY|TOKEN|SECRET|PASSWORD)|\bcrypto\/(?:hmac|rand)\b/i, GO],
    [/\benv::var\(\s*"\w*(?:KEY|TOKEN|SECRET|PASSWORD)/i, RS],
    [/\bSystem\.getenv\(\s*"\w*(?:KEY|TOKEN|SECRET|PASSWORD)/i, JV],
    [/\$\{?\w*(?:API_KEY|TOKEN|SECRET|PASSWORD)\w*\}?/, SH],
  ],
  browser_ui: [
    [/\binnerHTML\b|\bdocument\.(?:write|getElementById|querySelector|createElement)\b|\bwindow\.(?:location|addEventListener)\b|\bdangerouslySetInnerHTML\b/, JS],
    [/\bhtml_safe\b|\braw\s*\(|\bcontent_tag\b|<%=|\bturbo_stream\b/, RB],
    [/\brender_template\(|\bMarkup\(|\|\s*safe\b|\bmark_safe\(/, PY],
  ],
  llm_prompt_surface: [
    [/\badditionalContext\b|\bsystem[_ ]?prompt\b|\bhookSpecificOutput\b|\bmessages\.create\(|\bchat\.completions\b|\bChatCompletion\b|\bCLAUDE\.md\b|\bAGENTS\.md\b|\.claude\/(?:rules|agents|skills|commands)\b|\bprompt[_ ]template\b/i, ANY],
  ],
  hooks_or_plugins: [
    [/\bimportlib\.metadata\b[^\n]*entry_points|\bpluggy\b|\bentry_points\b|\bconsole_scripts\b/, PY],
    [/\[['"]hooks['"]\]|\bhooks\s*[:=]\s*[{\[]|\bSessionStart\b|\bPreToolUse\b|\bPostToolUse\b|\bUserPromptSubmit\b|"permissions"\s*:|\bpostinstall\b|\bpreinstall\b/, ANY],
    [/\bpre-commit\b|\bcore\.hooksPath\b|\.git\/hooks\b/, ANY],
  ],
  cli_entry: [
    [/^\s*(?:from|import)\s+(?:argparse|click|typer|optparse|fire)\b|\bargparse\.ArgumentParser\b/m, PY],
    [/\bprocess\.argv\b|(?:from|require\(?)\s*['"](?:commander|yargs|minimist|meow)['"]/, JS],
    [/\bOptionParser\b|\bThor\b|\bARGV\b/, RB],
    [/"flag"|\bcobra\.Command\b|\bos\.Args\b/, GO],
    [/\bclap::|\bstd::env::args\b|\buse\s+clap\b/, RS],
    [/\bpublic static void main\(/, JV],
    [/\$\{?1\}?|\bgetopts\b|"\$@"/, SH],
  ],
};
// Names and paths: a segment or a file name that says the signal without reading the file.
const PATH_RULES = {
  network_listener: [/(?:^|\/)config\/routes\.rb$|(?:^|\/)app\/controllers\//],
  database: [/(?:^|\/)db\/migrate\/|(?:^|\/)migrations\/[^/]+\.(?:py|rb|sql|js|ts)$|(?:^|\/)schema\.rb$|\.sqlite3?$/],
  // `session` alone is not auth (a terminal or a build session): only a name that says login, auth or a session controller.
  auth_session: [/(?:^|\/)(?:auth|authn|authz|oauth|login|permissions?|policies)(?:\/|\.[a-z]+$)/i, /(?:^|\/)sessions_controller\.rb$|(?:^|\/)(?:session_?middleware|login_session|auth_session)\.[a-z]+$/i],
  secrets_handling: [/(?:^|\/)\.env(?:\.|$)|(?:^|\/)credentials?(?:\.|\/)|(?:^|\/)secrets?(?:\.|\/)|\.(?:pem|key)$/i],
  browser_ui: [/\.(?:html?|erb|haml|slim|jsx|tsx|vue|svelte)$/i, /(?:^|\/)app\/views\//],
  llm_prompt_surface: [/(?:^|\/)(?:prompts?|agents|skills)\/|(?:^|\/)(?:SKILL|CLAUDE|AGENTS)\.md$/],
  hooks_or_plugins: [/(?:^|\/)(?:hooks?|plugins?|extensions)\/|(?:^|\/)\.claude(?:-plugin)?\/|(?:^|\/)plugin\.json$|(?:^|\/)\.pre-commit-config\.yaml$/],
  cli_entry: [/(?:^|\/)bin\/[^/]+$|(?:^|\/)__main__\.py$|(?:^|\/)cli\.(?:py|js|mjs|ts|rb|go|rs)$/],
};

const languageOf = (path) => EXT_LANGUAGE.get(extOf(path));
const BARE_SHELL = (path, text) => !extOf(path) && /^#!.*\b(?:ba|z)?sh\b/.test(text);

const TABLE_DECLARATION = /^\s*(?:export\s+)?const\s+(?:RULES|PATH_RULES|DEPENDENCIES|SECURITY_CLASSES)\s*=/m;
const definesDetectionTables = (text) => TABLE_DECLARATION.test(text) && /\bnetwork_listener\b/.test(text);

/**
 * @param {{files: string[], changed: string[], read: (path: string) => string | undefined}} input
 *   `files` every tracked path, `changed` the paths the change touches, `read` the text of a path
 *   (undefined when it cannot or must not be read).
 */
export function deriveSurface({ files, changed, read }) {
  const all = [...new Set(files)].filter((path) => !SKIPPED_DIRS.test(path)).sort();
  const changedSet = new Set(changed.filter((path) => !SKIPPED_DIRS.test(path)));
  const { source, test } = classifyFiles(all.map((path) => ({ path, lines: 1 })));
  const sourcePaths = new Set(source.map((file) => file.path));
  const testPaths = new Set(test.map((file) => file.path));

  const hits = Object.fromEntries([...SIGNALS, "cli_entry"].map((signal) => [signal, []]));
  const note = (signal, path) => {
    if (!hits[signal].some((hit) => hit.path === path)) hits[signal].push({ path, changed: changedSet.has(path) });
  };
  const languages = new Set();
  const frameworks = new Set();
  const unsupported = new Set();
  let touchedUnknown = false;
  let truncated = false;
  let scanned = 0;

  // Manifests first: their entries are signals and frameworks, whatever the language.
  for (const path of all.filter((p) => MANIFESTS.test(p) && !CREDENTIAL_NAME.test(p))) {
    const text = read(path);
    if (text === undefined) continue;
    for (const word of new Set(text.toLowerCase().match(/[a-z0-9@][a-z0-9@/_.-]*/g) ?? [])) {
      const signals = DEPENDENCIES[word];
      if (!signals) continue;
      for (const signal of signals) note(signal, path);
      const name = word.split("/").pop();
      if (FRAMEWORKS.has(word) || FRAMEWORKS.has(name)) frameworks.add(FRAMEWORKS.has(word) ? word : name);
    }
  }

  // Names and paths, then the contents of the source files, the changed ones first.
  for (const path of all) {
    if (testPaths.has(path) || /\.(?:md|txt|lock)$/i.test(path) || /(?:^|\/)docs?\//.test(path)) continue;
    for (const [signal, patterns] of Object.entries(PATH_RULES)) if (patterns.some((re) => re.test(path))) note(signal, path);
  }
  const order = [...sourcePaths].sort((a, b) => Number(changedSet.has(b)) - Number(changedSet.has(a)) || (a < b ? -1 : 1));
  for (const path of order) {
    const ext = extOf(path);
    let language = languageOf(path);
    if (language === undefined && UNSUPPORTED_SOURCE.has(ext)) {
      unsupported.add(ext);
      if (changedSet.has(path)) touchedUnknown = true;
      continue;
    }
    if (CREDENTIAL_NAME.test(path)) continue;
    if (language === undefined && ext !== "") continue;
    if (scanned >= MAX_READ_FILES) {
      truncated = true;
      if (changedSet.has(path)) touchedUnknown = true;
      continue;
    }
    const text = read(path);
    if (text === undefined) {
      if (changedSet.has(path)) touchedUnknown = true;
      truncated = true;
      continue;
    }
    scanned += 1;
    if (language === undefined && BARE_SHELL(path, text)) language = "shell";
    if (language === undefined) continue;
    languages.add(language);
    // A file that defines detection tables names signals, it does not exhibit them: its patterns would match themselves.
    if (definesDetectionTables(text)) continue;
    for (const [signal, patterns] of Object.entries(RULES)) {
      for (const [re, groups] of patterns) if ((groups === null || groups.includes(language)) && re.test(text)) { note(signal, path); break; }
    }
  }
  // A shell script is itself something that runs commands.
  for (const path of sourcePaths) if (extOf(path) && languageOf(path) === "shell") note("shell_exec", path);

  const complete = !truncated && unsupported.size === 0;
  const signals = {};
  for (const signal of SIGNALS) {
    if (signal === "cli_only") continue;
    const found = hits[signal];
    const inChange = found.find((hit) => hit.changed);
    signals[signal] = {
      state: found.length > 0 ? "yes" : complete ? "no" : "unknown",
      touched_by_change: inChange ? true : touchedUnknown && !complete ? "unknown" : false,
      evidence: (inChange ?? found[0])?.path ?? null,
    };
  }
  // cli_only: a command-line entry and nothing that listens or draws.
  const cli = hits.cli_entry;
  const listens = signals.network_listener.state;
  const draws = signals.browser_ui.state;
  const state = cli.length === 0 ? (complete ? "no" : "unknown") : listens === "yes" || draws === "yes" ? "no" : listens === "unknown" || draws === "unknown" ? "unknown" : "yes";
  const cliChange = cli.find((hit) => hit.changed);
  signals.cli_only = {
    state,
    touched_by_change: state === "yes" ? Boolean(cliChange) || !signals.network_listener.touched_by_change : false,
    evidence: (cliChange ?? cli[0])?.path ?? null,
  };
  return {
    languages: [...languages].sort(),
    frameworks: [...frameworks].sort(),
    signals,
    scanned: { files: scanned, truncated, unsupported: [...unsupported].sort() },
  };
}
