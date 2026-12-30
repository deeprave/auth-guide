# auth-guide

[![Build](https://img.shields.io/github/actions/workflow/status/deeprave/auth-guide/test.yaml?branch=main&label=build&logo=github)](https://github.com/deeprave/auth-guide/actions/workflows/test.yaml)
[![Maintenance](https://img.shields.io/badge/maintenance-active-brightgreen.svg)](https://github.com/deeprave/auth-guide)
[![PyPI version](https://img.shields.io/pypi/v/auth-guide.svg?logo=pypi&logoColor=white)](https://pypi.org/project/auth-guide/)
[![PyPI downloads](https://img.shields.io/pypi/dm/auth-guide.svg?logo=pypi&logoColor=white)](https://pypi.org/project/auth-guide/)
[![Python versions](https://img.shields.io/pypi/pyversions/auth-guide.svg?logo=python&logoColor=white)](https://pypi.org/project/auth-guide/)

auth-guide is a **reference authentication provider** for [mcp-guide](https://pypi.org/project/mcp-guide/) version 2.0.0 and later, used only when running the MCP in https mode.

This implementation is a local account and bearer-token service supporting Guide authentication decisions, and an HTTPS management API with an administration CLI. Persistent account data uses an encrypted SQLite database. This reference implementation does not support mTLS.

auth-guide requires Python 3.12 or later.

## Local TLS authority

The library provides a provider-owned local certificate authority for the reference service. Initialise it once before any other certificate operation; the CA and server private keys remain in the platform secret store, while public certificate lifecycle metadata is kept under the configuration directory, `~/.config/mcp-guide/auth/` by default. The administration CLI provides the supported initialisation and trust-management commands.

System trust changes are explicit privileged operations. Debian-family systems use `update-ca-certificates`; Red Hat-family systems use `update-ca-trust` and the p11-kit anchor directory. The latter is supported by its platform facade, but native Red Hat validation remains an operator/CI responsibility. macOS uses the System Keychain with an SSL-only trust setting. Linux systems that use Java-style trust stores such as Amazon Corretto require manual integration of the generated CA certificate.

## Platform secret store

Provider-owned secret values are held outside configuration and database files. The runtime asks [`keyring`](https://pypi.org/project/keyring/) for the sensible backend on the current operating system: normally macOS Keychain on macOS and Freedesktop Secret Service on Linux. Linux deployments need a running D-Bus session and a Secret-Service-compatible keyring, such as GNOME Keyring.

Operators can configure a compatible non-default backend using the standard `keyring` configuration mechanism. That choice is part of the host's security boundary; auth-guide neither substitutes a fallback nor attempts to classify the configured backend's storage security.

## Provider storage namespaces

Use `--namespace NAME` to isolate one provider's platform-secret entries, encrypted database, certificate metadata, and server lifecycle files from another provider using the same configuration directory. `AG_NAMESPACE` supplies the environment override; an explicit `--namespace` takes precedence. A namespace must contain only ASCII letters, numbers, hyphens, and underscores and is canonicalised to lowercase. The default is `auth-guide`.

Use `--configdir DIRECTORY` or `AG_CONFIGDIR` to select the provider storage root. The precedence is `--configdir`, `AG_CONFIGDIR`, the parent directory of an explicit `--config` or `AG_CONFIG` file, then the platform default. An explicit configuration file remains selected when a storage-root override is present; otherwise auth-guide uses `{configdir}/{namespace}-config.toml`.

Within the selected storage root, each namespace uses `{namespace}.lifecycle.lock`, `{namespace}.sqlite3`, `{namespace}.pid`, `{namespace}.meta.json`, `{namespace}-certificates.json`, and `{namespace}-config.toml`.

## Logging redaction

Set `redactor_file` in the selected configuration file to apply ordered substitutions to non-TRACE logging records before any standard handler formats them. Relative paths resolve from that configuration file’s directory; without this setting logging remains pass-through. An explicitly configured file must be readable and valid.

The rules file is UTF-8 text. Each non-empty, non-comment line uses `s<delimiter><pattern><delimiter><replacement><delimiter>g`; choose a delimiter that suits the rule and escape a literal delimiter with a backslash. Rules apply in file order. Python capture groups can be retained with `\g<1>` or `\g<name>`.

```text
s|([?&]token=)[^&\s]*|\g<1>***|g
s|(?i)authorization:\s*bearer\s+[^\s,;]+|authorization: Bearer ***|g
```

Rules should be added for observed log messages and accompanied by a regression test. TRACE records deliberately bypass configured substitutions for developer debugging; do not enable TRACE in production.

## Provider sessions

Browser clients use the same-origin `/rest/v1` interface. `GET /rest/v1/session` reports session status; before login it sets a temporary HttpOnly binding cookie and a separate JavaScript-readable CSRF cookie. Immediately before submitting `POST /rest/v1/session/login`, read the CSRF cookie and send its value in the `X-CSRF-Token` header. Successful login sets a Secure, HttpOnly session cookie and returns the password-change flag; the session's provider API bearer stays on the server. The CSRF cookie is bound to the new session and its value must accompany state-changing browser requests, including `POST /rest/v1/session/logout`. Successful logout returns 204 and invalidates the session and its API bearer.

Browser sessions use a sliding inactivity limit, configured with the positive integer `browser_session_idle_seconds` in provider TOML (default 1800 seconds). Authenticated requests renew the server-side expiry and session cookie; an expired session requires login. If the browser loses its authenticated CSRF cookie, it is treated as unauthenticated and must log in again. The browser does not receive a refresh credential. Session state and the internal API bearer are protected by the existing SQLCipher store. Provider `init` creates the separate CSRF signing secret in the configured platform-secret namespace; an unavailable secret prevents server readiness. Deploy the UI and browser API under the same HTTPS origin and configure any trusted reverse proxy appropriately. Session and CSRF cookies are host-only, Secure and SameSite=Lax. Every session and forwarded browser response, including errors and newly issued tokens, uses `Cache-Control: no-store`.

Request bodies are limited to 100,000 bytes by default. Set the positive integer `request_body_limit_bytes` in provider TOML to change the limit; larger requests receive HTTP 413.

An unauthenticated `GET /rest/v1/session` returns `{"authenticated": false}`; an active session returns `authenticated: true`, account ID, grants, notifications and expiry. Protected requests return 401 for an invalid or expired session, and mutations return 403 for an invalid CSRF token. If the pre-login CSRF token expires, fetch `/rest/v1/session` again and retry the login without clearing the form. Session-storage failures return 503 without clearing the cookie; if logout cannot be confirmed, retry it. The UI should navigate to login after a protected request returns 401.

Browser management calls under `/rest/v1/` forward to the corresponding `/api/v1/` operations using the server-held session bearer. The provider applies its usual permissions and returns its normal responses. An authorised user can create an independent API token through token management; its once-only response is distinct from the session bearer and may be shown to the user. Do not log cookies, CSRF headers, passwords, verification codes or bearer credentials at the application or reverse proxy.

### Application data

Applications can store a JSON object with an account or with an individual browser session. Both start as `{}` and are protected by the encrypted provider store. Account data follows the account across sessions and is deleted with the account; session data ends with its session. These objects are application data, separate from provider settings and credentials.

Use `GET`, `PUT` and `PATCH` on `/api/v1/accounts/me/data` with an account bearer, or on `/rest/v1/accounts/me/data` through an authenticated browser session. Use `/rest/v1/session/data` for the current browser session; there is no provider session-data route. Browser mutations require the session CSRF header. Authenticated `GET /rest/v1/session` also returns the complete session object as `data`.

GET returns the whole object unless a `fields` query selects comma-separated paths, such as `fields=theme,preferences.format`. Selected fields retain their nested shape; missing values are returned as `null`. Object keys cannot contain dots or commas. PUT replaces the complete object; PATCH accepts an RFC 6902 JSON Patch array. Successful writes return 204. Invalid data, non-finite numbers or an unappliable patch return 422 without a partial update. Concurrent patches apply to the latest object; a successful PUT replaces the whole object.

Account holders can access their own data without scopes. For another account, use `GET`, `PUT` or `PATCH` on `/api/v1/accounts/{account_id}/data` (or the corresponding browser `/rest` route). Both the caller account and its token must hold `guide:admin` or `accounts:manage`; unauthorised requests return 403.

In `fields`, slashes are literal characters in a field name, including at its beginning. For example, `/theme,nested./format` selects the keys `/theme` and `/format` inside `nested`. JSON Patch uses its separate JSON Pointer syntax for update paths.

The provider creates browser sessions internally after verifying credentials.

Public signup is disabled by default. Set `signup_enabled = true` in the provider TOML to enable `POST /api/v1/accounts/signup`; configure SMTP and the existing verification and login URLs as well. Submit an email, a password and an optional `full_name`. Signup passwords require at least 12 characters, uppercase and lowercase letters, a digit and one of `!@#$%^&*()_-+=;:’"<>,.?/\`. A bundled dictionary rejects whole words after digits and punctuation are removed. Names may be empty or use alphabetic characters, spaces, apostrophes, hyphens and periods. Privileged administrator password operations retain their existing policy.

Invalid input and duplicate addresses receive the same generic rejection. An accepted signup creates an unverified account without grants or a session and returns `verification_requested`; verification email is handed off without waiting for delivery. If the email does not arrive, a valid login attempt requests a replacement link. Disabled signup returns 403.

Submit `{"email": "user@example.com", "password": "..."}` to `POST /rest/v1/session/login` with the CSRF header. If a verification link was followed, include the `verification_code` cookie value as `verification_code`; the password is verified before the one-time code is consumed. The response includes `must_change_password`. Unknown or inactive accounts, incorrect passwords and invalid verification codes receive a generic 401.

When the email is unverified and no code is supplied, correct credentials trigger a new verification email. A 202 response with `{"status": "verification_requested"}` indicates that verification was requested; it does not assert email delivery and no session is created. A replacement invalidates the previous link, and email delivery is handed off without waiting for SMTP.

Expired session records are cleaned up automatically; validity is checked on every request regardless of cleanup timing. User-generated account tokens retain their independent lifecycle. Never put credentials in URLs or logs.

The signup, login, session and recovery operations are:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/accounts/signup` | Create an unverified account when public signup is enabled |
| `POST` | `/rest/v1/session/login` | Authenticate a password and create a browser session |
| `GET` | `/rest/v1/session` | Inspect the browser session and list pending notifications without consuming them |
| `POST` | `/rest/v1/session/notifications/acknowledge` | Acknowledge returned notification IDs |
| `POST` | `/rest/v1/session/logout` | Revoke the browser session |
| `GET` | `/rest/v1/email-verification/confirm` | Hand off a verification link to the login UI |
| `POST` | `/api/v1/password-recovery` | Request password recovery |
| `GET` | `/rest/v1/password-recovery/confirm` | Hand off a recovery link to the reset UI |
| `POST` | `/api/v1/password-recovery/complete` | Set a new password using a recovery code |

## Running the local provider

The local HTTPS provider is operated with `auth-guide server`. First create any optional configuration scaffold, initialise the local certificate authority, and create the first administrator. `init` displays the initial password and bearer token once, so run it from a terminal and store those credentials safely.

```console
$ auth-guide config init
$ auth-guide ca init
$ auth-guide init admin@example.com
```

Start the provider as a detached local process, then inspect its structured JSON status:

```console
$ auth-guide server start
$ auth-guide server status
```

`server start` waits for HTTPS readiness for up to 30 seconds. It does not create or migrate a certificate authority, encrypted account database, or platform-secret-store key; complete the explicit setup above first. Use `--listen` (or `-L`) only with `server start` or `server foreground` to override the configured listener for that invocation.

For development or external supervision, run the service in the foreground:

```console
$ auth-guide server foreground --listen https://localhost:8443
```

The lifecycle commands use state files that reside in the configuration directory. `server restart` rebuilds the running service in place after rereading its TOML configuration, while retaining its PID.

`server stop` requests graceful shutdown and never escalates to SIGKILL automatically.

```console
$ auth-guide server restart
$ auth-guide server stop
```

## API reference

This reference implementation exposes a bearer-authentication decision endpoint and a separate HTTPS management API. Alternative providers can implement the same contracts without using this database, CLI, or internal code.

The Guide authentication decision and account and token management operations require an account bearer token in an `Authorization: Bearer <token>` header. Signup, password login, verification hand-off and password recovery do not require a bearer token. Browser session inspection, notification acknowledgement and logout use the session cookie; acknowledgement and logout also require the CSRF header.

Responses use JSON unless otherwise stated. UUID values are strings; timestamps are ISO 8601 strings. An `Account` response contains `id`, `email`, `email_verified`, `grants`, `created_at`, `expires_at`, `full_name`, and `must_change_password`. A `Token` response contains `id`, `account_id`, `label`, `scopes`, and `created_at`. Successful deletion returns `204 No Content`.

`GET /api/openapi.json` describes the provider API and `GET /rest/openapi.json` describes the browser-facing hand-offs. Neither requires bearer authentication; interactive documentation is disabled. The provider operations previously under `/v1/` now use `/api/v1/`, and browser hand-offs use `/rest/v1/`. The sole legacy route is `POST /v1/authenticate`, retained for mcp-guide.

### Guide authentication decision

| Method | Path | Request | Response |
| --- | --- | --- | --- |
| `POST` | `/api/v1/authenticate` | No body | `200` `{"account_id": "UUID", "scopes": ["admin"]}`; `scopes` is empty for a non-administrator. |

### Management API

Management operations use the same bearer authentication. Account operations that target another account require the appropriate account-management grant; token operations for another account require `tokens:manage`.

Account responses include `email_verified` for the current address. New accounts are unverified unless created with `guide:admin`; changing the stored email clears verification. Email addresses are syntax-validated without a deliverability check, limited to 254 UTF-8 bytes, and unique without regard to case. The local-part spelling is preserved and the domain is lowercased. Invalid profile updates return 422; duplicate account creation returns 409.

| Method | Path | Request parameters or JSON body | Response |
| --- | --- | --- | --- |
| `GET` | `/api/v1/accounts/me` | None | `200` `Account` |
| `PATCH` | `/api/v1/accounts/me` | JSON: optional `email`, `full_name` | `200` `Account` |
| `POST` | `/api/v1/accounts/me/password` | JSON: `current_password`, `password` (minimum 12 characters) | `200` `Account` |
| `POST` | `/api/v1/accounts/me/close` | None | `200` `Account` with an immediate expiry |
| `GET` | `/api/v1/accounts` | Optional query: `email` | `200` `Account[]`, or one `Account` when `email` is supplied |
| `POST` | `/api/v1/accounts` | JSON: `email`, `password`, `grants`; optional `full_name`, timezone-aware `expires_at` | `201` `Account` |
| `GET` | `/api/v1/accounts/{account_id}` | Path: `account_id` | `200` `Account` |
| `PATCH` | `/api/v1/accounts/{account_id}` | Path: `account_id`; JSON: one complete `grants` list or `add_grants`/`remove_grants`, optional `reactivate` | `200` `Account` |
| `DELETE` | `/api/v1/accounts/{account_id}` | Path: `account_id` | `204` |
| `PATCH` | `/api/v1/accounts?email={email}` | Query: `email`; JSON: as for the UUID-targeted `PATCH` | `200` `Account` |
| `POST` | `/api/v1/accounts/password?email={email}` | Query: `email`; JSON: `password` (minimum 12 characters) | `200` `Account` |
| `DELETE` | `/api/v1/accounts?email={email}` | Query: `email` | `204` |
| `POST` | `/api/v1/accounts/{account_id}/password` | Path: `account_id`; JSON: `password` (minimum 12 characters) | `200` `Account` |
| `GET` | `/api/v1/tokens` | Optional query: exactly one of `account_id`, `account_email` | `200` `Token[]` |
| `POST` | `/api/v1/tokens` | JSON: `label`, `scopes`; optional exactly one of `account_id`, `account_email` | `201` `Token` plus once-only `token` bearer string |
| `PATCH` | `/api/v1/tokens/{token_id}` | Path: `token_id`; JSON: `label` | `200` `Token` |
| `DELETE` | `/api/v1/tokens/{token_id}` | Path: `token_id` | `204` |

## CLI reference

The administration CLI is an HTTPS API client, not a direct database interface. Supply an operator bearer through `AUTH_GUIDE_TOKEN` or `--token`; use `--address`/`-A` to select the provider address.

| Commands | Management operation |
| --- | --- |
| `account list`, `account show ACCOUNT`, `account me` | List accounts, retrieve an account by UUID or email, or retrieve the authenticated account. |
| `account create EMAIL`, `account delete ACCOUNT` | Create or permanently delete an account; creation prompts for the initial password. |
| `account update`, `account reactivate ACCOUNT`, `account password`, `account reset-password ACCOUNT`, `account close` | Update the authenticated profile, reactivate an account, replace a password, or close the authenticated account. Password commands use hidden prompts. |
| `grant list ACCOUNT`, `grant set ACCOUNT`, `grant add ACCOUNT GRANT`, `grant remove ACCOUNT GRANT` | Read, replace, add, or remove an account's grants. Replacing with no grants requires `--clear`. |
| `token create LABEL`, `token list`, `token relabel TOKEN_ID LABEL`, `token revoke TOKEN_ID` | Create, list, relabel, or revoke bearer tokens. Token creation displays the new bearer value once. |

Run `auth-guide --help` or `auth-guide COMMAND --help` for command-specific options, including configuration, certificate-authority, and server lifecycle commands.

## License

MIT. See [LICENSE](LICENSE).

### SMTP delivery configuration

SMTP delivery is optional. Configure it in the selected provider TOML file:

```toml
[smtp]
host = { keyring = "smtp-host" } # A literal hostname is also supported.
port = 587
sender = "auth-guide@example.com"
tls = "starttls" # Use "implicit" for TLS from connection establishment.
username = { keyring = "smtp-username" } # A literal username is also supported.
password = { keyring = "smtp-password" }
timeout = 30
```

Host, sender, username, port, TLS mode and timeout may be literals or `smtp-`-prefixed keyring references. Keyring-backed port and timeout values must be positive decimal integers; the TLS mode must be `starttls` or `implicit`. When port is omitted, it defaults to 587 for STARTTLS or 465 for implicit TLS. The password must be a keyring reference. Omit both username and password when authentication is not required. TLS is mandatory; the SMTP server certificate and hostname are verified using system trust. Delivery success means the server accepted all recipients, not that the messages reached them. The async interface distinguishes definite rejection (`EmailDeliveryRejectedError`), partial acceptance (`EmailDeliveryPartialError`, with `refused_recipients`), and uncertain acceptance (`EmailDeliveryUncertainError`). A connection failure during message submission is reported as uncertain because the server may already have accepted it. Callers decide whether to retry; delivery does not retry or deduplicate messages.

Manage keyring entries using the selected provider namespace. Each value is entered at a hidden prompt:

```console
auth-guide --namespace dev secret create smtp-host
auth-guide --namespace dev secret create smtp-username
auth-guide --namespace dev secret create smtp-password
auth-guide --namespace dev secret set smtp-password
auth-guide --namespace dev secret delete smtp-password
```

Different namespaces select distinct keyring entries even when they use the same configuration file and keyring backend. Keyring changes take effect when the provider starts or reloads its configuration.

### Email templates

Verification, password recovery and password-change messages use packaged Mustache templates and a local stylesheet. To customise individual files, set `email_template_dir = "email-templates"` in the provider TOML before `[smtp]`. Relative paths resolve from the configuration file's directory. Missing files fall back individually to the packaged defaults. Assets load on first use and remain cached until the provider restarts or reloads.

The override filenames are `layout.mustache`, `email.css`, and `verification`, `recovery` or `password-changed` followed by `.html.mustache` or `.txt.mustache`. HTML templates can use the `layout` parent and its `body` block. Templates receive `name`, `email` and `url`; `url` is supplied for verification and recovery messages. Use `{{name}}` and `{{url}}` in HTML to escape values, and `{{{name}}}` and `{{{url}}}` in plain text to preserve literal characters. Treat template files as trusted configuration and keep the plain-text and HTML alternatives equivalent.

CSS is inlined locally without fetching remote resources. Default styling follows the management UI's colours and system fonts, with responsive and light/dark rules; individual email clients vary in their support.

### Email verification

Configure SMTP and both locations in the provider TOML file, before the `[smtp]` section:

```toml
verification_public_url = "https://auth.example.com/rest/v1/email-verification/confirm"
login_url = "https://auth.example.com:3000/login"
```

Both URLs must use HTTPS, including on localhost; the verification URL must use the specified endpoint path. The two URLs must share a hostname; ports may differ. The login URL may include query parameters. A trusted provider component can call the internal verification service to send a link. New links expire after 60 minutes and can be used once; issuing a new link invalidates the previous link even if delivery fails or its outcome is uncertain. Verification emails are handed off without waiting for SMTP. Creating accounts through the administrator API does not send mail; password login requests verification after checking the password of an unverified account.

Following a link redirects to the configured login page with a five-minute, host-only, browser-readable `verification_code` cookie containing the URL-encoded verification code. Retrieving the link does not verify the address or consume the code. The cookie contains a secret and must not be logged. The separate UI reads and clears it and supplies the code in a hidden field on the login form. Password login first verifies credentials, then consume a submitted code only when it belongs to that account and its current email; an invalid code prevents login. The UI displays the result beneath the login entry, with white text on green for success and white text on red for errors in light and dark modes. The UI is implemented separately.

## Password recovery

Configure `recovery_public_url` as an HTTPS URL on the provider at `/rest/v1/password-recovery/confirm` and `reset_url` as an HTTPS UI reset location on the same hostname. `POST /api/v1/password-recovery` accepts an email and always returns the same neutral accepted response, including for an unknown account or failed delivery.

A recovery link transfers its code in a short-lived secure `recovery_code` cookie and redirects to the configured UI without consuming the code. Submit `code` and a new `password` to `POST /api/v1/password-recovery/complete`. New codes are one-time, expire after 60 minutes, and share one per-account slot with email-verification codes; the most recent request invalidates the previous code. Successful recovery verifies the current email, changes the password and revokes sessions without creating a new session.

Self-service changes require the current password; authorised administrator resets do not. Authenticated password changes preserve the current session when it belongs to the affected account, and revoke the account's other sessions. Recovery revokes all sessions. Independently issued account tokens remain valid. Security emails are handed off without waiting for delivery and failures are logged without secrets; API responses do not report email delivery status. A preserved session receives a `password_changed` notification with an opaque `id` through `GET /rest/v1/session`; inspection does not consume it. Submit returned IDs as `{"ids": [...]}` to `POST /rest/v1/session/notifications/acknowledge` with the session CSRF header to remove only those notifications, then subsequent inspection omits them. Notifications do not carry into a future session.
