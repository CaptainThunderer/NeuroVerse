# Security Policy

## Local-First Trust Model

NEUROVERSE operates strictly offline and treats scanned repositories as **untrusted source text**:

- **Zero code execution during scans**: Python source files are inspected via `ast` and JavaScript/TypeScript via `tree-sitter` parsers; repository code is never imported or run unless the user explicitly authorizes test execution (`neuroverse test --yes` or `POST /api/tests/run` with `authorized=true`).
- **Loopback-only local API**: `neuroverse visualize` (and the `launch` alias / optional `serve` sidecar) bind exclusively to loopback (`127.0.0.1`) and reject non-loopback `Origin` headers. Non-loopback binding is disabled by default (`allow_network=False`).
- **Per-session authentication**: Local HTTP and WebSocket endpoints validate a random 256-bit `secrets.token_urlsafe(32)` token passed via `X-Neuroverse-Token` / `Authorization: Bearer` headers. Browser launches pass the token inside URL hash fragments (`#token=...`) and immediately scrub it via `window.history.replaceState`.
- **Path confinement & symlink safety**: File walking and `/api/source` strictly validate repository containment, block `..` / absolute paths, refuse to follow symlinks (`O_NOFOLLOW`), and deny credential files (`.env`, `.env.*`, `*.key`, `*.pem`, `*.jks`, `.git-credentials`, `*service-account*.json`, `secrets.yml`, etc., while permitting `*.example`/`*.sample`/`*.template`).
- **Secret redaction**: Strings written to diagnostic findings and reports pass through `neuroverse.redaction.redact_secrets` to mask URL credentials, `Bearer` tokens, and `key=value` secrets.

## Supported Versions

Security fixes target the latest commit on the `python-library` branch (`0.2.x`).

## Reporting a Vulnerability

Please do not disclose security vulnerabilities publicly in unvetted issue threads before coordination. Open a GitHub private security advisory or contact the repository maintainers via https://github.com/CaptainThunderer/NeuroVerse/security with reproduction details, affected file paths, and expected impact.
