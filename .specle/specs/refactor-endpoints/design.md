# Endpoint reorganisation design

## Overview

Move every existing `/v1/...` operation into one of two distinct namespaces without changing its operation behaviour. Keep the current single HTTPS provider runtime and existing handler and service boundaries; this change reorganises routing and documentation rather than introducing a browser-session implementation.

## Architecture and route mapping

Classify the currently registered operations by their existing contract:

| Current operation | Destination |
| --- | --- |
| `GET /v1/email-verification/confirm` | `GET /rest/v1/email-verification/confirm` |
| `GET /v1/password-recovery/confirm` | `GET /rest/v1/password-recovery/confirm` |
| All remaining current `/v1/...` provider operations | `/api/v1/...` with the same suffix and HTTP method |

The two browser hand-offs retain their existing 303 redirects, browser-readable secure cookies, no-store/no-referrer protections and safe GET semantics. Existing login, inspection, refresh and logout operations return and accept provider session credentials as today; they are provider endpoints under `/api/v1/sessions/...`, not the new browser-session entry points. Signup and recovery request/completion remain public provider API operations. Account, token and Guide operations retain their existing authentication and permission checks.

Capture the route inventory from the application before the change and verify each method and suffix at its new destination. Retain `POST /v1/authenticate` as the sole fixed legacy Guide endpoint. Register it against the same authentication handler as the canonical provider route, with the same bearer validation, response and error behaviour and no redirect. No other legacy alias is permitted. Match dynamic routes and method distinctions, not only path strings. If additional endpoints have already been implemented when this change is built, inventory and classify them according to their actual contract rather than assuming a future feature.

Provide namespace prefix and version at route composition and derive endpoint paths, OpenAPI paths and path-sensitive validation from those inputs rather than embedding fixed prefixes or versions in endpoint handlers. Test non-default supplied values. Supply these values at the application composition boundary, with defaults of `/api`, `/rest` and `v1`; use the same supplied values for route registration, schema paths, provider-owned request construction and expected public hand-off paths. The legacy `POST /v1/authenticate` route is the sole fixed exception. Existing operator-facing configuration need not acquire a new setting merely to supply these values internally.

## OpenAPI and HTTP contracts

Configure the application to stop publishing the old root schema and expose `/api/openapi.json` and `/rest/openapi.json`. Generate each document from the actual registered operations for its namespace using FastAPI's OpenAPI machinery, with domain-specific metadata and only the relevant paths, methods and security definitions. Keep the existing interactive documentation disabled. A schema request returns an OpenAPI document, not a discovery index; no index is added in this change.

The provider schema also identifies `POST /v1/authenticate` as its fixed legacy Guide compatibility operation. It is the only route outside the composed provider namespace and shares the canonical handler; do not redirect or change the existing mcp-guide client.

Preserve request and response bodies, status codes, headers, errors, bearer challenges, authorisation decisions and secret redaction. Update path-sensitive validation-error handlers for the new provider routes so malformed login, refresh, account-password and recovery requests retain their existing safe behaviour. Do not introduce new business logic or echo credentials. Ensure no old `/v1/...` path other than `POST /v1/authenticate` and no `/openapi.json` alias remains.

## Callers, configuration and link hand-off

Update provider-owned CLI calls to `/api/v1/...` while preserving query selectors and request semantics. Update exact-path validation and configuration examples for `verification_public_url` and `recovery_public_url` to use their new `/rest/v1/...` hand-off paths. Keep existing HTTPS, hostname and URL validation rules; configured public URLs remain operator-provided rather than being silently rewritten. Generated emails use those configured new public URLs through the existing link construction. Update provider documentation and examples and clearly describe the intentionally breaking path changes. There is no migration or support for old configured paths.

## Capability impact (proposed)

- **Modified `management-api`:** provider operation paths and provider OpenAPI location change; existing operation semantics and security remain. Browser hand-off routes and their schema are described separately.
- **Modified `provider-email-verification` and `account-credentials`:** verification and password-recovery hand-off paths and configured public link locations change; verification, recovery, cookie and redirect semantics remain.
- **Modified `provider-administration-cli`:** provider-owned HTTP calls target `/api/v1/...` and accepted link configuration targets the new browser hand-off paths; CLI behaviour and security remain.
- **Modified `guide-token-authentication`:** the provider authentication endpoint location changes; Guide-facing bearer validation and decision semantics remain.

These are proposed capability changes; existing capability records are not changed during design or build.

## Verification

Use existing behavioural tests and focused additions to verify the complete old-to-new route/method inventory, both OpenAPI documents and their security declarations, and the presence of only `POST /v1/authenticate` as a legacy endpoint, the absence of old-schema aliases, plus behaviour under alternate supplied prefixes and versions. Exercise public signup, session login/refresh, authenticated account and token operations, allowed and forbidden permissions, Guide authentication, malformed secret-bearing requests and structural log redaction. Exercise verification and recovery confirmation cookies, redirects, configured paths and generated links; verify CLI requests reach the provider at their new paths. Test actual responses and side effects, not literal template, documentation or production-file contents. Run applicable foreground pytest, Ruff, ty, Bandit, build and configured pre-commit checks.
